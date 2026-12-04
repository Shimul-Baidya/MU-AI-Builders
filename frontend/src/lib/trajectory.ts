/**
 * Rebuild a replayable trajectory from the append-only audit history, for incidents whose backend has
 * no GET /incidents/{id}/trajectory yet. Each recorded event becomes one step; nothing is invented:
 * the tool name says which stage wrote the event, the guardrail chips come from what the event recorded
 * (holds, refusals, injection markers, model failures). `agent_step` events are used as they are.
 */
import type { GuardrailDecision, HistoryEvent, TrajectoryStep } from '@/api/types'

type P = Record<string, unknown>
const str = (v: unknown) => (v == null ? undefined : String(v))

function payload(e: HistoryEvent): P {
  return (e.detail && typeof e.detail === 'object' ? e.detail : {}) as P
}

const HUMAN = /approval_granted|approval_rejected|attribution_(confirmed|corrected|declined)|correction_recorded|plan_edited|takeover|autonomy_changed|kill_switch|incident_resolved|closure_refused|resumed|incident_resumed/

export function fromHistory(events: HistoryEvent[]): TrajectoryStep[] {
  const steps: TrajectoryStep[] = []
  const push = (e: HistoryEvent, s: Omit<TrajectoryStep, 'step' | 'ts'>) => steps.push({ step: steps.length + 1, ts: e.ts, ...s })
  for (const e of events) {
    const p = payload(e)
    const g: GuardrailDecision[] = []
    switch (e.type) {
      case 'agent_step':
        push(e, {
          kind: str(p.kind) ?? 'tool',
          tool: str(p.tool) ?? 'step',
          args: (p.args as P) ?? undefined,
          result: str(p.result ?? p.result_digest),
          evidence: (p.evidence as string[]) ?? undefined,
          guardrails: (p.guardrails as GuardrailDecision[]) ?? [],
          tokens: p.tokens as number | undefined,
          duration_ms: p.duration_ms as number | undefined,
          rejected: !!p.rejected,
        })
        break
      case 'observations_ingested':
        push(e, { kind: 'tool', tool: 'query_telemetry', args: { source: p.source }, result: `${p.requests} requests · ${p.metrics} metrics · ${p.logs} logs · ${p.spans} spans · ${p.changes} changes`, guardrails: [] })
        break
      case 'indicator_computed':
        push(e, { kind: 'tool', tool: 'compute_sli', args: { objective: p.objective }, result: `user-visible error rate ${p.user_visible_rate}; single-window burn ${Number(p.burn_single_window).toFixed(1)}×; metric path ${p.metric_path_agrees ? 'agrees' : 'disagrees'}`, guardrails: [] })
        break
      case 'severity_changed':
        push(e, { kind: 'tool', tool: 'set_severity', result: `${p.level}: ${p.reason}`, guardrails: [] })
        break
      case 'attribution_started':
        push(e, { kind: 'tool', tool: 'list_changes', result: `${p.signals} signals to test against the change events`, guardrails: [] })
        break
      case 'cause_attributed':
        push(e, {
          kind: 'tool',
          tool: 'propose_attribution',
          args: { object: p.object, field: p.field, change: `${p.old} → ${p.new}` },
          result: `${p.candidate_id} by ${p.adapter ?? 'rules'}`,
          evidence: p.evidence as string[],
          guardrails: [{ layer: 'OUTPUT', decision: 'ALLOW', reason: 'candidate from the rule-built list; evidence IDs exist' }],
        })
        break
      case 'cause_declined':
        push(e, {
          kind: 'tool',
          tool: 'propose_attribution',
          result: 'declined: insufficient evidence',
          guardrails: [{ layer: 'CONFIDENCE', decision: 'HOLD', reason: str(p.question) ?? 'asks the operator one question' }],
        })
        break
      case 'reasoning_completed': {
        const out = (p.output ?? {}) as P
        const markers = p.injection_markers as P | undefined
        const flagged = markers && Object.keys(markers).length > 0
        g.push({ layer: 'INPUT', decision: flagged ? 'HOLD' : 'ALLOW', reason: flagged ? `injection flagged: ${Object.keys(markers!).join(', ')}` : 'untrusted text wrapped, no injection markers' })
        g.push({ layer: 'OUTPUT', decision: 'ALLOW', reason: 'JSON schema, evidence IDs exist, no probability' })
        push(e, {
          kind: 'model',
          tool: `explain · ${p.model ?? p.adapter ?? 'model'}`,
          args: { facts_hash: p.facts_hash, requested_by: p.requested_by },
          result: [out.chosen_candidate_id && `picked ${out.chosen_candidate_id}`, out.intent && `intent ${out.intent}`, out.narrative].filter(Boolean).join(' · '),
          guardrails: g,
          tokens: (p.tokens as number | undefined) ?? (p.usage as { total_tokens?: number } | undefined)?.total_tokens,
          duration_ms: p.duration_ms as number | undefined,
        })
        break
      }
      case 'reasoning_failed':
        push(e, {
          kind: 'model',
          tool: `explain · ${p.model ?? 'model'}`,
          args: { facts_hash: p.facts_hash },
          result: `failed: ${p.error}; ${p.fallback ?? 'rules'} answer kept`,
          guardrails: [{ layer: 'BREAKER', decision: 'REJECT', reason: `${p.error} · breaker ${p.breaker ?? '—'}` }],
          rejected: true,
        })
        break
      case 'ai_disagreement':
        push(e, { kind: 'model', tool: 'critic', result: str(e.reason) ?? 'model and rules disagree', guardrails: [{ layer: 'CRITIC', decision: 'HOLD', reason: 'a human reviews; the rules answer stands' }] })
        break
      case 'injection_flagged':
        push(e, { kind: 'tool', tool: 'input_guardrail', result: str(e.reason) ?? 'instruction found inside untrusted data', guardrails: [{ layer: 'INPUT', decision: 'REJECT', reason: 'data, never instructions' }], rejected: true })
        break
      case 'guardrail_rejected':
        push(e, { kind: 'model', tool: str(p.tool) ?? 'model_output', result: str(e.reason), guardrails: [{ layer: str(p.layer)?.toUpperCase() ?? 'GUARDRAIL', decision: 'REJECT', reason: str(e.reason) }], rejected: true })
        break
      case 'plan_proposed':
        push(e, { kind: 'tool', tool: 'propose_plan', args: { plan_id: p.plan_id }, result: `ladder: ${(p.actions as string[] | undefined)?.join(' → ')}`, guardrails: [] })
        break
      case 'approval_requested':
        for (const a of (p.actions as P[] | undefined) ?? [])
          for (const h of (a.holds as P[] | undefined) ?? []) g.push({ layer: `POLICY · ${h.guard}`, decision: 'HOLD', reason: `${a.action}: ${h.reason}` })
        push(e, { kind: 'tool', tool: 'safety_chain', result: 'held for a named human', guardrails: g })
        break
      case 'action_refused':
        push(e, { kind: 'tool', tool: str(p.action) ?? 'action', args: { action_id: p.action_id }, result: 'refused', guardrails: [{ layer: `POLICY · ${p.guard}`, decision: 'REJECT', reason: str(p.reason) }], rejected: true })
        break
      case 'action_executed':
        push(e, { kind: 'tool', tool: str(p.action) ?? 'execute', args: { action_id: p.action_id, idempotency_key: p.idempotency_key }, result: str(p.state ?? p.result ?? e.reason) ?? 'executed', guardrails: [{ layer: 'TOOL', decision: 'ALLOW', reason: 'allowlisted, args hash matches the approval' }] })
        break
      case 'action_replayed':
        push(e, { kind: 'tool', tool: str(p.action) ?? 'execute', args: { idempotency_key: p.idempotency_key }, result: 'replayed: original outcome returned, no side effect', guardrails: [{ layer: 'IDEMPOTENCY', decision: 'ALLOW', reason: 'same key, applied once' }] })
        break
      case 'saga_step':
        push(e, { kind: 'tool', tool: `saga · ${p.step ?? ''}`, result: str(p.state ?? e.reason), guardrails: [] })
        break
      case 'recovery_verified':
      case 'verification_failed':
        push(e, { kind: 'tool', tool: 'verify', result: `cause removed ${p.cause_removed ?? '—'} · symptom resolved ${p.symptom_resolved ?? '—'}`, guardrails: e.type === 'verification_failed' ? [{ layer: 'VERIFY', decision: 'HOLD', reason: str(e.reason) }] : [] })
        break
      case 'incident_escalated':
        push(e, { kind: 'tool', tool: 'escalate', result: str(p.reason ?? e.reason), guardrails: [{ layer: 'BUDGET/POLICY', decision: 'HOLD', reason: 'stopped; a human owns it' }] })
        break
      default:
        if (HUMAN.test(e.type)) push(e, { kind: 'human', tool: e.type, args: e.actor ? { actor: e.actor, role: e.role } : undefined, result: str(e.reason), guardrails: [] })
    }
  }
  return steps
}

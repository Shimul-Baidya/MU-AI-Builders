import type { HistoryEvent, Incident, IncidentListItem, PipelineStage, PlanAction, Service } from '@/api/types'

const SEV_RANK: Record<string, number> = { 'SEV-1': 0, 'SEV-2': 1, UNATTRIBUTED: 2, 'SEV-3': 3 }

export const isOpen = (i: Pick<Incident, 'status'>) => i.status !== 'RESOLVED'

export function bySeverity<T extends Pick<Incident, 'severity'>>(a: T, b: T) {
  return (SEV_RANK[a.severity.level] ?? 9) - (SEV_RANK[b.severity.level] ?? 9)
}

/** The chosen candidate, if attribution picked one. */
export function chosenCandidate(inc: Incident) {
  return inc.candidates.find((c) => c.id === inc.attribution.candidate_id) ?? inc.candidates.find((c) => c.verdict === 'chosen')
}

/**
 * Resolve the owning service for an object ref like "DestinationRule/ledger-service".
 * Exact name match only (CLAUDE.md: never silently map unknown IDs; fx-rates-service ≠ fx-rates-cache).
 */
export function ownerOf(objectRef: string | undefined, services: Service[] | undefined): Service | undefined {
  if (!objectRef || !services) return undefined
  const name = objectRef.includes('/') ? objectRef.split('/').slice(1).join('/') : objectRef
  return services.find((s) => s.name === name)
}

/** The action the operator acts on next: approved (to execute), then held/proposed, then the last executed. */
/** An `escalate` step hands the incident to a human: it is not an automatic fix. Matched on the action label, not on an ID. */
export const isEscalation = (a: PlanAction | undefined) => a?.action === 'escalate'

/** Why nothing automatic is safe: the plan's first rejected alternative, if the backend gave one. */
export const noSafeFixReason = (inc: Incident) => inc.plan?.rejected?.[0]?.why

export function nextAction(inc: Incident) {
  const actions = inc.plan?.actions ?? []
  // Once a step has run, that step is the story (verify / close next), not the untouched alternatives.
  const ran = actions.find((a) => a.state === 'EXECUTED')
  if (ran && ['EXECUTING', 'VERIFYING', 'RESOLVED', 'CLOSED'].includes(inc.status)) return ran
  return (
    actions.find((a) => a.state === 'APPROVED') ??
    actions.find((a) => PENDING.has(a.state) && !a.safety.some((g) => g.result === 'REFUSE')) ??
    actions.find((a) => a.state === 'EXECUTED') ??
    actions[0]
  )
}

/** Action states that still wait for a decision (READY = every guard passed, PROPOSED/HELD = not yet). */
const PENDING = new Set(['HELD', 'PROPOSED', 'READY'])

export const isRecovered = (inc: Incident) => inc.verification.cause_removed === true && inc.verification.symptom_resolved === true

/** The single primary action on the incident screen (FRONTEND_DESIGN §2.3: one primary per screen). */
export type PrimaryStep = { kind: 'approve' | 'execute'; actionId: string } | { kind: 'verify' } | { kind: 'close' } | null

export function primaryStep(inc: Incident): PrimaryStep {
  if (inc.status === 'RESOLVED') return null
  if (isRecovered(inc)) return { kind: 'close' }
  if (inc.status === 'VERIFYING' && inc.verification.symptom_resolved == null) return { kind: 'verify' }
  const a = nextAction(inc)
  if (!a || isEscalation(a)) return null
  if (a.state === 'APPROVED') return { kind: 'execute', actionId: a.id }
  if (PENDING.has(a.state) && !a.safety.some((g) => g.result === 'REFUSE')) {
    // Every write needs a named human approval before Execute, even with no HOLD (Part II; G flow).
    return { kind: 'approve', actionId: a.id }
  }
  return null
}

export function tier1(i: IncidentListItem) {
  return i.indicator?.ladder.find((t) => t.tier === 1)
}

export const STAGES = ['Collect', 'Observe', 'Correlate', 'Attribute', 'Decide', 'Remediate', 'Verify', 'Learn'] as const

/**
 * The 8-stage chain (statement §6) for one incident. Uses the API's `pipeline` when it sends one;
 * otherwise derives each stage from the view's content (never from IDs or scenario letters).
 */
export function pipelineOf(inc: Incident): PipelineStage[] {
  if (inc.pipeline?.length) return inc.pipeline
  const ind = inc.indicator
  const att = inc.attribution
  const actions = inc.plan?.actions ?? []
  const firing = ind.ladder.some((t) => t.state === 'FIRING' || t.state === 'PROJECTED')
  const executed = actions.some((a) => a.state === 'EXECUTED')
  const refused = actions.find((a) => a.safety.some((g) => g.result === 'REFUSE'))
  const held = actions.find((a) => (a.state === 'APPROVED' || PENDING.has(a.state)) && !a.safety.some((g) => g.result === 'REFUSE'))
  const v = inc.verification
  const out: PipelineStage[] = []
  const push = (stage: string, state: PipelineStage['state'], reason?: string) => out.push({ stage, state, reason })

  push('Collect', 'done', `${ind.raw.total.toLocaleString('en-US')} requests`)
  push('Observe', 'done', firing ? `${inc.severity.level} · burn ${Math.round(ind.single_window.burn * 10) / 10}×` : `no page · ${inc.severity.level}`)
  const correlated = inc.candidates.length + inc.ruled_out.length
  push('Correlate', correlated ? 'done' : 'stopped', correlated ? `${correlated} ${correlated === 1 ? 'hypothesis' : 'hypotheses'}` : 'no candidate change found')
  if (att.state === 'NEEDS_REVIEW' || !att.candidate_id) {
    push('Attribute', 'stopped', att.human.decision === 'decline' ? 'declined by the Owner' : att.missing_evidence?.length ? `insufficient evidence (${att.missing_evidence.length} missing)` : 'needs review')
  } else push('Attribute', 'done', att.human.decision === 'confirm' ? 'confirmed by the Owner' : att.human.decision === 'correct' ? 'corrected by the Owner' : 'cause named')
  const stoppedEarly = out.some((s) => s.state === 'stopped')
  if (stoppedEarly) {
    for (const s of STAGES.slice(out.length)) push(s, 'pending')
    return out
  }
  push('Decide', inc.plan ? 'done' : 'current', inc.plan ? `${actions.length} step plan` : 'building plan')
  const fixes = actions.filter((a) => !isEscalation(a))
  if (actions.length && !fixes.some((a) => a.state === 'EXECUTED' || a.state === 'APPROVED' || PENDING.has(a.state)) && actions.some(isEscalation)) {
    const why = noSafeFixReason(inc)
    push('Remediate', 'stopped', `no safe automatic fix · escalated to a human${why ? ` (${why})` : ''}`)
  } else if (executed) push('Remediate', 'done', actions.find((a) => a.state === 'EXECUTED')!.action)
  else if (refused && !held) push('Remediate', 'stopped', `refused by ${refused.safety.find((g) => g.result === 'REFUSE')!.guard}`)
  else if (held?.state === 'APPROVED') push('Remediate', 'current', `${held.action} approved, ready to execute`)
  else if (held && !held.safety.some((g) => g.result === 'HOLD'))
    push('Remediate', 'current', `${refused ? `${refused.action} refused by ${refused.safety.find((g) => g.result === 'REFUSE')!.guard}; ` : ''}${held.action} passes every guard`)
  else if (held) {
    const holds = held.safety.filter((g) => g.result === 'HOLD' && g.guard !== 'ApprovalGuard').map((g) => g.guard).join(', ') || 'approval'
    const refusedBy = refused && refused !== held ? `${refused.action} refused by ${refused.safety.find((g) => g.result === 'REFUSE')!.guard}; ` : ''
    push('Remediate', 'current', `${refusedBy}${held.action} held for Owner: ${holds}`)
  }
  else push('Remediate', inc.status === 'ESCALATED' ? 'stopped' : 'pending', inc.status === 'ESCALATED' ? 'escalated to a human' : undefined)
  if (v.symptom_resolved === true && v.cause_removed === true) push('Verify', 'done', 'cause removed · symptom resolved')
  else if (v.symptom_resolved === false || v.cause_removed === false) push('Verify', 'stopped', `cause ${v.cause_removed ? 'removed' : 'not removed'} · symptom ${v.symptom_resolved ? 'resolved' : 'persists'}`)
  else push('Verify', inc.status === 'VERIFYING' ? 'current' : 'pending', inc.status === 'VERIFYING' ? 'run verification' : undefined)
  push('Learn', inc.status === 'RESOLVED' ? 'done' : 'pending', inc.status === 'RESOLVED' ? 'closed by a human' : undefined)
  return out
}

/**
 * #64: a human rejection is an `approval_rejected` event for this action (and these args, when the event
 * carries a hash). The latest approval decision for the action wins; a new plan with new args clears it.
 */
export function rejectionOf(history: HistoryEvent[] | undefined, action: PlanAction): HistoryEvent | undefined {
  if (action.state === 'EXECUTED') return undefined
  let last: HistoryEvent | undefined
  for (const e of history ?? []) {
    if (e.type !== 'approval_rejected' && e.type !== 'approval_granted') continue
    const d = (e.detail ?? {}) as { action_id?: string; args_hash?: string }
    if (d.action_id !== action.id) continue
    if (d.args_hash && action.args_hash && d.args_hash !== action.args_hash) continue
    last = e
  }
  return last?.type === 'approval_rejected' ? last : undefined
}

// In-browser mock backend. Used only when the real API is unreachable or VITE_USE_MOCKS=true.
// It answers the same paths and error shapes as MASTER_PLAN §4.5 so pages behave identically.
// Recompute on config change follows MASTER_PLAN §5.1 from the stored raw counts (no re-ingest).
// Commands follow §5.6-§5.9: validation order presence → identifiers → idempotency → approval →
// state; lifecycle transitions only through `transition()`; history is append-only.
import type {
  ActionRequest,
  ActionResult,
  ApiErrorBody,
  ApprovalRequest,
  AttributionDecisionRequest,
  ClosureRequest,
  HistoryEvent,
  Incident,
  LadderTier,
  LifecycleStatus,
  PlanAction,
  ReplayRequest,
  Service,
  SloConfig,
  PlanEditRequest,
  TakeoverRequest,
  TrajectoryStep,
} from '@/api/types'
import { argsHash } from '@/lib/hash'
import { mockIncidents } from './incidents'

interface MockResult {
  status: number
  json: unknown
}

const SERVICES: Service[] = [
  { name: 'gateway-edge', owner: 'TEAM-PLATFORM', edge_path: true },
  { name: 'payments-api', owner: 'TEAM-PAYMENTS', edge_path: true },
  { name: 'ledger-service', owner: 'TEAM-LEDGER', edge_path: true },
  { name: 'kyc-service', owner: 'TEAM-RISK', edge_path: true },
  { name: 'fx-rates-service', owner: 'TEAM-PLATFORM', edge_path: true },
  { name: 'fx-rates-cache', owner: 'TEAM-PLATFORM', edge_path: false },
  { name: 'settlement-service', owner: 'TEAM-SETTLEMENT', edge_path: false },
  { name: 'notification-service', owner: 'TEAM-PLATFORM', edge_path: false },
]

// Mirrors config/slo.yaml (T0-1) so the mock and the real PUT /config/slo take the same body.
const DEFAULT_CONFIG: SloConfig = {
  reading: 'part1',
  defaults: { objective: 0.999, window_days: 30, budgeting_method: 'occurrences', measured_at: 'gateway-edge' },
  services: {},
  exclusions: [
    { id: 'canary-route', enabled: true, match: { is_canary: true } },
    { id: 'mesh-local-rate-limit', enabled: true, match: { mesh_rejected: true } },
    { id: 'retried-attempt', enabled: true, match: { attempt_number_gt: 1 } },
  ],
  burn_rate_ladder: [
    { tier: 1, long: '1h', short: '5m', factor: 14.4, action: 'page' },
    { tier: 2, long: '6h', short: '30m', factor: 6, action: 'page' },
    { tier: 3, long: '1d', short: '2h', factor: 3, action: 'page' },
    { tier: 4, long: '3d', short: '6h', factor: 1, action: 'page' },
  ],
  safety: { human_change_hold_minutes: 30, emergency_pattern: '^EMERGENCY-' },
  verification: { hold_minutes: 5, max_remediation_attempts: 1 },
}

/** Request rate comes from the fixture context (statement: steady 100 rps), not from slo.yaml. */
const FIXTURE_RPS = 100
/** Healthy edge SLI after a fix: the fixture baseline 18/25,758 ≈ 0.07% errors (§5.9). */
const BASELINE_SLI = 1 - 18 / 25758
// Role names as the API uses them (core/safety.py: approver_role "sre-oncall").
const APPROVER_ROLES = ['sre-oncall', 'platform-engineer']
const REVIEWER_ROLES = ['service-owner']

// ---- persisted state ------------------------------------------------------------------------
const STORE_KEY = 'chabagan.mock.v3'
interface IdemRecord {
  incident_id: string
  action_id: string
  result: ActionResult
}
interface Persisted {
  config: SloConfig
  seq: number
  replaySeq: number
  incidents: [string, Incident][]
  history: Record<string, HistoryEvent[]>
  idem: Record<string, IdemRecord>
  attempts: Record<string, number>
  autonomy?: string
  killSwitch?: boolean
}
function load(): Persisted | null {
  try {
    const raw = sessionStorage.getItem(STORE_KEY)
    return raw ? (JSON.parse(raw) as Persisted) : null
  } catch {
    return null
  }
}
const persisted = load()

const state = {
  config: structuredClone(persisted?.config ?? DEFAULT_CONFIG),
  seq: persisted?.seq ?? 0,
  replaySeq: persisted?.replaySeq ?? 0,
  /** stored incidents keep the original fixture view; the served view is recomputed. */
  incidents: new Map<string, Incident>(persisted?.incidents ?? []),
  history: (persisted?.history ?? {}) as Record<string, HistoryEvent[]>,
  idem: (persisted?.idem ?? {}) as Record<string, IdemRecord>,
  attempts: (persisted?.attempts ?? {}) as Record<string, number>,
  autonomy: persisted?.autonomy ?? 'L1',
  killSwitch: persisted?.killSwitch ?? false,
}

function save() {
  try {
    sessionStorage.setItem(
      STORE_KEY,
      JSON.stringify({
        config: state.config,
        seq: state.seq,
        replaySeq: state.replaySeq,
        incidents: [...state.incidents.entries()],
        history: state.history,
        idem: state.idem,
        attempts: state.attempts,
        autonomy: state.autonomy,
        killSwitch: state.killSwitch,
      } satisfies Persisted),
    )
  } catch {
    /* storage unavailable: state stays in memory */
  }
}

// ---- history (append-only) ------------------------------------------------------------------
const nowIso = () => new Date().toISOString()
const at = (base: string, seconds: number) => new Date(new Date(base).getTime() + seconds * 1000).toISOString()

function append(incId: string, ev: Omit<HistoryEvent, 'seq' | 'entity_id' | 'id'>): HistoryEvent {
  const list = (state.history[incId] ??= [])
  const full: HistoryEvent = { id: `EVT-${incId}-${list.length + 1}`, seq: list.length + 1, entity_id: incId, ...ev }
  list.push(full)
  const inc = state.incidents.get(incId)
  if (inc) inc.history_count = list.length
  return full
}

/** Events the pipeline would have written before a human opened the incident. */
function seedHistory(inc: Incident) {
  const t = inc.decision_time
  const chosen = inc.candidates.find((c) => c.verdict === 'chosen')
  append(inc.id, { ts: t, type: 'incident_detected', actor: 'sardar', role: 'agent', reason: inc.title })
  append(inc.id, { ts: at(t, 1), type: 'severity_changed', actor: 'sardar', role: 'agent', reason: inc.severity.reason, after: inc.severity.level })
  if (chosen)
    append(inc.id, {
      ts: at(t, 3),
      type: 'cause_attributed',
      actor: 'sardar',
      role: 'agent',
      reason: `${chosen.object} · ${chosen.field} ${chosen.old} → ${chosen.new}${chosen.change.sha ? ` · ${chosen.change.sha}` : ''}`,
      detail: { evidence: chosen.evidence, adapter: inc.attribution.ai?.adapter },
    })
  for (const r of inc.ruled_out) append(inc.id, { ts: at(t, 3), type: 'hypothesis_ruled_out', actor: 'sardar', role: 'agent', reason: `${r.what}: ${r.why}` })
  if (inc.plan) {
    append(inc.id, { ts: at(t, 5), type: 'plan_proposed', actor: 'sardar', role: 'agent', reason: `${inc.plan.id}: ${inc.plan.actions.map((a) => a.action).join(', ')}` })
    for (const a of inc.plan.actions) {
      const stop = a.safety.find((g) => g.result === 'REFUSE') ?? a.safety.find((g) => g.result === 'HOLD')
      if (a.state === 'REFUSED') append(inc.id, { ts: at(t, 6), type: 'action_refused', actor: stop?.guard, role: 'guard', reason: `${a.action}: ${stop?.reason}` })
      else if (a.state === 'HELD') append(inc.id, { ts: at(t, 6), type: 'action_held', actor: stop?.guard, role: 'guard', reason: `${a.action}: ${stop?.reason}` })
      else if (a.state === 'EXECUTED') append(inc.id, { ts: at(t, 6), type: 'action_executed', actor: 'sardar', role: 'agent', reason: a.action })
    }
  }
  for (const s of inc.saga.filter((x) => x.ts)) append(inc.id, { ts: s.ts!, type: `saga_${s.step.replace(/\W+/g, '_')}`, actor: 'sardar', role: 'agent', reason: s.state })
  if (inc.status === 'ESCALATED') append(inc.id, { ts: at(t, 8), type: 'incident_escalated', actor: 'sardar', role: 'agent', reason: inc.severity.reason })
  if (inc.status !== 'DETECTED') append(inc.id, { ts: at(t, 8), type: 'status_changed', actor: 'sardar', role: 'agent', before: 'DETECTED', after: inc.status })
}

function addIncident(template: Incident): Incident {
  state.seq += 1
  const inc = structuredClone(template)
  inc.id = `INC-${String(state.seq).padStart(4, '0')}`
  state.incidents.set(inc.id, inc)
  seedHistory(inc)
  return inc
}

// Pre-load the mock scenarios on first visit so every page has data in mock mode.
if (!persisted) for (const key of ['A', 'B', 'E', 'F', 'G', 'H']) addIncident(mockIncidents[key])

// ---- helpers --------------------------------------------------------------------------------
const err = (status: number, error: string, message: string, detail?: unknown): MockResult => ({
  status,
  json: { error, message, detail } satisfies ApiErrorBody,
})
const ok = (json: unknown, status = 200): MockResult => ({ status, json })

class Refusal extends Error {
  result: MockResult
  constructor(result: MockResult) {
    super('refused')
    this.result = result
  }
}

/** §5.7 allowed transitions. Anything else raises INVALID_TRANSITION (named current status). */
const TRANSITIONS: Record<LifecycleStatus, LifecycleStatus[]> = {
  DETECTED: ['ATTRIBUTING'],
  ATTRIBUTING: ['ATTRIBUTED', 'NEEDS_REVIEW'],
  NEEDS_REVIEW: ['ATTRIBUTING'],
  ATTRIBUTED: ['PLANNING'],
  PLANNING: ['AWAITING_APPROVAL', 'EXECUTING', 'ESCALATED'],
  AWAITING_APPROVAL: ['EXECUTING', 'NEEDS_REVIEW'],
  EXECUTING: ['VERIFYING', 'ESCALATED'],
  VERIFYING: ['RESOLVED', 'PLANNING', 'ESCALATED'],
  ESCALATED: ['PLANNING'],
  RESOLVED: ['ATTRIBUTING'],
}

function transition(inc: Incident, to: LifecycleStatus, actor: string, reason: string) {
  const from = inc.status
  if (!TRANSITIONS[from]?.includes(to)) {
    append(inc.id, { ts: nowIso(), type: 'transition_refused', actor, reason: `${from} → ${to} not allowed` })
    save()
    throw new Refusal(
      err(409, 'INVALID_TRANSITION', `incident is ${from}; cannot move to ${to}`, { current_status: from, requested: to, incident_id: inc.id }),
    )
  }
  inc.status = to
  append(inc.id, { ts: nowIso(), type: 'status_changed', actor, before: from, after: to, reason })
}

const principal = (email?: string) => (email ?? 'unknown').split('@')[0]
const minutesBetween = (a: string, b: string) => Math.round((new Date(b).getTime() - new Date(a).getTime()) / 60000)

function findAction(inc: Incident, planId: string, actionId: string): PlanAction | MockResult {
  if (!inc.plan || inc.plan.id !== planId) return err(404, 'UNKNOWN_REFERENCE', `plan ${planId} not found on ${inc.id}`, { plan_id: planId })
  const a = inc.plan.actions.find((x) => x.id === actionId)
  return a ?? err(404, 'UNKNOWN_REFERENCE', `action ${actionId} not found in ${planId}`, { action_id: actionId })
}

function seconds(w: string): number {
  const m = /^(\d+)([smhd])$/.exec(w)
  if (!m) return NaN
  return Number(m[1]) * { s: 1, m: 60, h: 3600, d: 86400 }[m[2] as 's' | 'm' | 'h' | 'd']
}

// ---- §5.1 recompute -------------------------------------------------------------------------
/** burn = rate / (1 - objective); ladder by reading; budget from window. */
function recompute(stored: Incident): Incident {
  const cfg = state.config
  const objective = cfg.defaults?.objective ?? 0.999
  const reading = cfg.reading ?? 'part1'
  const rps = FIXTURE_RPS
  const windowDays = cfg.defaults?.window_days ?? 30
  const inc = structuredClone(stored)
  const ind = inc.indicator
  const uv = ind.user_visible
  const allowedRate = 1 - objective
  const fixtureSeconds = seconds(ind.single_window.window) || 300
  const errorsPerSec = uv.errors / fixtureSeconds
  const singleBurn = uv.rate / allowedRate
  const onset = new Date(new Date(inc.decision_time).getTime() - fixtureSeconds * 1000)

  const ladder: LadderTier[] = (cfg.burn_rate_ladder ?? []).map((t, i) => {
    const tier = t.tier ?? i + 1
    const base = { tier, long: t.long, short: t.short, factor: t.factor, projected_fire_at: null }
    if (reading === 'part1') {
      if (tier === 1) {
        const state = singleBurn >= t.factor ? 'FIRING' : 'NOT_FIRING'
        return { ...base, burn_long: singleBurn, burn_short: singleBurn, state }
      }
      return { ...base, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA' }
    }
    // corrected: assume a clean prior; windows longer than the fixture dilute the rate.
    const windowBurn = (w: string) => {
      const s = seconds(w)
      return s <= fixtureSeconds ? singleBurn : uv.errors / (rps * s) / allowedRate
    }
    const bl = windowBurn(t.long)
    const bs = windowBurn(t.short)
    if (bl >= t.factor && bs >= t.factor) return { ...base, burn_long: bl, burn_short: bs, state: 'FIRING' }
    if (bs >= t.factor && errorsPerSec > 0) {
      const needed = t.factor * allowedRate * rps * seconds(t.long)
      const fireAt = new Date(onset.getTime() + (needed / errorsPerSec) * 1000)
      return { ...base, burn_long: bl, burn_short: bs, state: 'PROJECTED', projected_fire_at: fireAt.toISOString() }
    }
    return { ...base, burn_long: bl, burn_short: bs, state: 'NOT_FIRING' }
  })

  const allowed = Math.round(allowedRate * rps * 86400 * windowDays)
  ind.objective = objective
  ind.ladder = ladder
  ind.single_window = { ...ind.single_window, burn: singleBurn }
  ind.budget = {
    allowed_failures: allowed,
    consumed_failures: uv.errors,
    consumed_pct: (uv.errors / allowed) * 100,
    remaining_pct: 100 - (uv.errors / allowed) * 100,
  }
  inc.reading = reading
  applyAutonomy(inc)

  const firing = ladder.find((t) => t.state === 'FIRING')
  if (inc.severity.level !== 'UNATTRIBUTED') {
    if (firing) {
      inc.severity = {
        level: 'SEV-1',
        reason: `tier ${firing.tier} firing: long ${fmtBurn(firing.burn_long)} / short ${fmtBurn(firing.burn_short)} >= ${firing.factor} (reading: ${reading})`,
      }
    } else if (stored.severity.level === 'SEV-1') {
      inc.severity = {
        level: 'SEV-2',
        reason: `no tier firing: edge burn ${fmtBurn(singleBurn)} below page threshold (reading: ${reading})`,
      }
    }
  }
  return inc
}


// ---- autonomy (L0 observe · L1 suggest · L2 act with approval · L3 act within guardrails) -----
const RANK: Record<string, number> = { L0: 0, L1: 1, L2: 2, L3: 3 }
const effectiveLevel = (inc: Incident) => (state.killSwitch || inc.agent.takeover ? 'L0' : state.autonomy)

/** AutonomyGuard and ApprovalGuard follow the effective level; every other guard is untouched. */
function applyAutonomy(inc: Incident) {
  const eff = effectiveLevel(inc)
  inc.agent = { ...inc.agent, autonomy: eff, kill_switch: state.killSwitch }
  for (const a of inc.plan?.actions ?? []) {
    if (!['HELD', 'PROPOSED', 'READY'].includes(a.state)) continue
    const need = String(a.autonomy_required)
    const enough = (RANK[eff] ?? 0) >= (RANK[need] ?? 9)
    a.safety = a.safety.map((g) => {
      if (g.guard === 'AutonomyGuard') return { ...g, result: enough ? 'PASS' : 'HOLD', reason: `${need} required, ${eff} effective` }
      if (g.guard === 'ApprovalGuard' && g.result === 'HOLD' && eff === 'L3' && enough)
        return { ...g, result: 'PASS', reason: 'L3: the agent may act within guardrails without approval' }
      return g
    })
  }
}

/**
 * The agent's pass after an autonomy change: at L3, an action whose every guard now passes is executed
 * by the agent (same command path, idempotency key included). Anything still held stays held.
 */
function agentPass(reason: string) {
  for (const stored of state.incidents.values()) {
    if (!['AWAITING_APPROVAL', 'PLANNING'].includes(stored.status) || !stored.plan) continue
    const view = structuredClone(stored)
    applyAutonomy(view)
    const ready = view.plan!.actions.find((a) => ['HELD', 'PROPOSED', 'READY'].includes(a.state) && a.safety.every((g) => g.result === 'PASS'))
    if (!ready) continue
    const target = stored.plan.actions.find((a) => a.id === ready.id)!
    target.state = 'APPROVED'
    target.safety = ready.safety
    append(stored.id, { ts: nowIso(), type: 'agent_step', actor: 'sardar', role: 'agent', reason: `${reason}: ${target.action} passes every guard at ${effectiveLevel(stored)}; executing` })
    execute(stored, { plan_id: stored.plan.id, action_id: target.id, idempotency_key: `${stored.id}:${stored.plan.id}:${target.id}:agent`, actor: 'sardar' })
  }
}

const fmtBurn = (v: number | null) => (v == null ? '—' : `${Number(v.toFixed(1))}x`)

// ---- commands -------------------------------------------------------------------------------
function attributionDecision(inc: Incident, body: AttributionDecisionRequest): MockResult {
  if (!body?.decision || !body.actor || !body.role) return err(422, 'VALIDATION_ERROR', 'decision, actor and role are required')
  if (!REVIEWER_ROLES.includes(body.role))
    return err(403, 'FORBIDDEN_ROLE', `role ${body.role} cannot review attribution`, { allowed_roles: REVIEWER_ROLES })
  const ts = nowIso()
  const stamp = { actor: body.actor, role: body.role, ts, rationale: body.rationale }
  const chosen = inc.candidates.find((c) => c.verdict === 'chosen')
  if (body.decision === 'confirm') {
    inc.attribution.human = { decision: 'confirm', ...stamp }
    append(inc.id, { ts, type: 'attribution_confirmed', actor: body.actor, role: body.role, reason: body.rationale, after: chosen?.object })
  } else if (body.decision === 'correct') {
    const need = ['object_kind', 'object_name', 'field', 'previous_value', 'current_value'] as const
    const missing = need.filter((k) => !body[k])
    if (missing.length) return err(422, 'VALIDATION_ERROR', 'correction is missing fields', { missing })
    const correction = {
      object_kind: body.object_kind!,
      object_name: body.object_name!,
      field: body.field!,
      previous_value: body.previous_value!,
      current_value: body.current_value!,
      change_event: body.change_event ?? '',
    }
    inc.attribution.human = { decision: 'correct', ...stamp, correction }
    append(inc.id, {
      ts,
      type: 'correction_recorded',
      actor: body.actor,
      role: body.role,
      reason: body.rationale,
      before: chosen ? { object: chosen.object, field: chosen.field, old: chosen.old, new: chosen.new, change: chosen.change.sha } : null,
      after: correction,
      detail: { ruled_out: body.ruled_out },
    })
  } else if (body.decision === 'decline') {
    transition(inc, 'NEEDS_REVIEW', body.actor, 'attribution declined')
    inc.attribution = { ...inc.attribution, state: 'NEEDS_REVIEW', human: { decision: 'decline', ...stamp } }
    const before = inc.severity.level
    inc.severity = { level: 'UNATTRIBUTED', reason: `attribution declined by ${body.actor}` }
    append(inc.id, { ts, type: 'cause_declined', actor: body.actor, role: body.role, reason: body.rationale, before, after: 'UNATTRIBUTED' })
  } else return err(422, 'VALIDATION_ERROR', `unknown decision ${body.decision}`)
  save()
  return ok(recompute(inc))
}

async function approval(inc: Incident, body: ApprovalRequest): Promise<MockResult> {
  if (!body?.plan_id || !body.action_id || !body.decision || !body.actor || !body.role)
    return err(422, 'VALIDATION_ERROR', 'plan_id, action_id, decision, actor and role are required')
  const a = findAction(inc, body.plan_id, body.action_id)
  if ('status' in a && 'json' in a) return a
  const action = a as PlanAction
  if (!APPROVER_ROLES.includes(body.role))
    return err(409, 'APPROVAL_REQUIRED', `role ${body.role} cannot approve ${action.action}`, { approver_roles: APPROVER_ROLES, action_id: action.id })
  if (!body.rationale?.trim()) return err(422, 'VALIDATION_ERROR', 'rationale is required')
  const expected = action.args_hash ?? (await argsHash(action.args))
  if (body.args_hash !== expected)
    return err(409, 'APPROVAL_REQUIRED', 'approval does not match the current action arguments', { expected_args_hash: expected, got: body.args_hash })
  const refuse = action.safety.find((g) => g.result === 'REFUSE')
  if (refuse && body.decision === 'approve')
    return err(409, refuse.guard === 'SelfHealOwnershipGuard' ? 'SELF_HEAL_CONFLICT' : 'ACTION_REFUSED', `${action.action} was refused by ${refuse.guard}; approval cannot clear a REFUSE`, {
      guard: refuse.guard,
      reason: refuse.reason,
    })
  if (!['HELD', 'PROPOSED'].includes(action.state))
    return err(409, 'INVALID_TRANSITION', `${action.action} is ${action.state}; nothing to ${body.decision}`, { action_state: action.state, current_status: inc.status })
  if (!['AWAITING_APPROVAL', 'PLANNING'].includes(inc.status))
    return err(409, 'INVALID_TRANSITION', `incident is ${inc.status}; ${inc.status === 'ESCALATED' ? 'resume it (POST /resume) before approving an alternative' : 'approvals are taken in AWAITING_APPROVAL'}`, { current_status: inc.status })

  const ts = nowIso()
  if (body.decision === 'approve') {
    action.state = 'APPROVED'
    action.safety = action.safety.map((g) =>
      g.guard === 'ApprovalGuard' ? { ...g, result: 'PASS', reason: `approved by ${body.actor} (${body.role}) for args ${expected.slice(0, 12)}` } : g,
    )
    append(inc.id, { ts, type: 'approval_granted', actor: body.actor, role: body.role, reason: body.rationale, detail: { action_id: action.id, args_hash: expected } })
  } else if (body.decision === 'reject') {
    action.state = 'REJECTED'
    append(inc.id, { ts, type: 'approval_rejected', actor: body.actor, role: body.role, reason: body.rationale, detail: { action_id: action.id } })
    const pending = inc.plan!.actions.some((x) => ['HELD', 'PROPOSED', 'APPROVED'].includes(x.state))
    if (!pending && inc.status === 'AWAITING_APPROVAL') transition(inc, 'NEEDS_REVIEW', body.actor, 'all actions rejected')
  } else {
    append(inc.id, { ts, type: 'approval_escalated', actor: body.actor, role: body.role, reason: body.rationale, detail: { action_id: action.id } })
  }
  save()
  return ok(recompute(inc))
}

function execute(inc: Incident, body: ActionRequest): MockResult {
  // 1. presence
  if (!body?.plan_id || !body.action_id || !body.idempotency_key || !body.actor)
    return err(422, 'VALIDATION_ERROR', 'plan_id, action_id, idempotency_key and actor are required')
  // 2. identifiers
  const a = findAction(inc, body.plan_id, body.action_id)
  if ('status' in a && 'json' in a) return a
  const action = a as PlanAction
  const ts = nowIso()
  // 3. idempotency: a seen key returns the stored result and applies nothing.
  const seen = state.idem[body.idempotency_key]
  if (seen) {
    append(inc.id, {
      ts,
      type: 'action_replayed',
      actor: body.actor,
      reason: `idempotency key ${body.idempotency_key} already used; original outcome returned, no side effect`,
      detail: { action_id: seen.action_id, original_state: seen.result.state },
    })
    save()
    return ok({ ...seen.result, replayed: true, original: seen.result } satisfies ActionResult)
  }
  // 4. approval / safety chain
  const refusedBy = (code: string, message: string, detail: Record<string, unknown>) => {
    append(inc.id, { ts, type: 'action_refused', actor: body.actor, reason: `${code}: ${message}`, detail: { action_id: action.id, ...detail } })
    save()
    return err(409, code, message, { ...detail, incident_status: inc.status })
  }
  const refuse = action.safety.find((g) => g.result === 'REFUSE')
  if (refuse)
    return refusedBy(refuse.guard === 'SelfHealOwnershipGuard' ? 'SELF_HEAL_CONFLICT' : 'ACTION_REFUSED', `${action.action} refused by ${refuse.guard}`, {
      guard: refuse.guard,
      reason: refuse.reason,
    })
  if (action.state === 'REJECTED') return refusedBy('INVALID_TRANSITION', `${action.action} was rejected`, { action_state: 'REJECTED' })
  if (action.state !== 'APPROVED') {
    const holds = action.safety.filter((g) => g.result === 'HOLD')
    const human = holds.find((g) => g.guard === 'HumanRecencyGuard')
    const chosen = inc.candidates.find((c) => c.verdict === 'chosen')
    if (human && chosen?.change.committed_at) {
      const who = principal(chosen.change.author)
      const age = minutesBetween(chosen.change.committed_at, inc.decision_time)
      const holdMin = Number((state.config.safety as { human_change_hold_minutes?: number } | undefined)?.human_change_hold_minutes ?? 30)
      return refusedBy('RECENT_HUMAN_CHANGE', `${who} changed ${action.target} ${age} min ago (< ${holdMin} min); approval not granted`, {
        principal: who,
        changed_at: chosen.change.committed_at,
        age_minutes: age,
      })
    }
    if (holds.length)
      return refusedBy('APPROVAL_REQUIRED', `${action.action} is held by ${holds.map((h) => h.guard).join(' + ')}; approval required`, {
        approver_roles: APPROVER_ROLES,
        holds: holds.map((h) => `${h.guard}: ${h.reason}`),
      })
  }
  // 5. state preconditions
  transition(inc, 'EXECUTING', body.actor, `execute ${action.action}`) // raises INVALID_TRANSITION unless PLANNING / AWAITING_APPROVAL
  const chosen = inc.candidates.find((c) => c.verdict === 'chosen')
  const field = typeof action.args.field === 'string' ? action.args.field : undefined
  const before = field ? { [field]: chosen?.new ?? null } : { target: action.target, state: 'current' }
  const after = field ? { [field]: action.args.to } : action.args
  action.state = 'EXECUTED'
  append(inc.id, { ts, type: 'action_requested', actor: body.actor, detail: { action_id: action.id, idempotency_key: body.idempotency_key } })
  append(inc.id, { ts: at(ts, 1), type: 'action_executed', actor: 'worker', role: 'system', reason: `${action.action} ${action.target}`, before, after })
  if (action.action === 'open_revert_pr') {
    const pr = `PR-${100 + state.seq}`
    const steps: [string, string][] = [
      ['open_pr', pr],
      ['ci', 'checks passed'],
      ['approval', body.actor],
      ['merge', pr],
      ['sync_confirmed', 'argocd infra-mesh'],
    ]
    inc.saga = steps.map(([step, ref], i) => ({ step, state: 'done', ts: at(ts, 2 + i * 20), ref }))
    inc.saga.push({ step: 'verify', state: 'pending' })
    for (const s of inc.saga.filter((x) => x.ts)) append(inc.id, { ts: s.ts!, type: `saga_${s.step}`, actor: 'worker', role: 'system', reason: s.ref })
  }
  transition(inc, 'VERIFYING', 'worker', `${action.action} applied`)
  const result: ActionResult = {
    action_id: action.id,
    idempotency_key: body.idempotency_key,
    state: 'EXECUTED',
    replayed: false,
    executed_at: ts,
    actor: body.actor,
    before,
    after,
  }
  state.idem[body.idempotency_key] = { incident_id: inc.id, action_id: action.id, result }
  save()
  return ok(result)
}

function verify(inc: Incident, body: { actor?: string }): MockResult {
  const actor = body?.actor ?? 'operator'
  if (inc.status !== 'VERIFYING')
    return err(409, 'INVALID_TRANSITION', `incident is ${inc.status}; verification runs after an action is executed`, { current_status: inc.status })
  const hold = Number((state.config.verification as { hold_minutes?: number } | undefined)?.hold_minutes ?? 5)
  const objective = state.config.defaults?.objective ?? 0.999
  const t0 = inc.decision_time
  // Two minutes before the fix at the incident SLI, then the simulator's healthy baseline for the hold period.
  const series = [
    { ts: at(t0, 0), sli: inc.indicator.user_visible.sli },
    { ts: at(t0, 60), sli: inc.indicator.user_visible.sli },
    ...Array.from({ length: hold + 1 }, (_, i) => ({ ts: at(t0, 120 + i * 60), sli: BASELINE_SLI })),
  ]
  const recovered = series.slice(-hold).every((p) => p.sli >= objective)
  inc.verification = { cause_removed: true, symptom_resolved: recovered, series }
  inc.saga = inc.saga.map((s) => (s.step === 'verify' ? { ...s, state: recovered ? 'done' : 'failed', ts: nowIso() } : s))
  state.attempts[inc.id] = (state.attempts[inc.id] ?? 0) + 1
  if (recovered) {
    append(inc.id, { ts: nowIso(), type: 'recovery_verified', actor, reason: `SLI ≥ ${objective} for ${hold} min hold; cause removed`, after: { cause_removed: true, symptom_resolved: true } })
  } else {
    const max = Number((state.config.verification as { max_remediation_attempts?: number } | undefined)?.max_remediation_attempts ?? 1)
    append(inc.id, { ts: nowIso(), type: 'verification_failed', actor, after: { cause_removed: true, symptom_resolved: false } })
    transition(inc, state.attempts[inc.id] > max ? 'ESCALATED' : 'PLANNING', actor, 'symptom persists')
  }
  save()
  return ok(recompute(inc))
}

function closure(inc: Incident, body: ClosureRequest): MockResult {
  if (!body?.actor || !body.role) return err(422, 'VALIDATION_ERROR', 'actor and role are required')
  if (!APPROVER_ROLES.includes(body.role)) return err(403, 'FORBIDDEN_ROLE', `role '${body.role}' cannot close incidents`, { allowed_roles: APPROVER_ROLES })
  const v = inc.verification
  if (!(v.cause_removed && v.symptom_resolved)) {
    append(inc.id, { ts: nowIso(), type: 'closure_refused', actor: body.actor, role: body.role, reason: 'no recovery_verified event' })
    save()
    return err(409, 'VERIFICATION_REQUIRED', 'cannot close: recovery has not been verified', {
      cause_removed: v.cause_removed,
      symptom_resolved: v.symptom_resolved,
      current_status: inc.status,
    })
  }
  try {
    transition(inc, 'RESOLVED', body.actor, 'closed by human after verification')
  } catch (e) {
    if (e instanceof Refusal) return e.result
    throw e
  }
  const served = recompute(inc)
  append(inc.id, {
    ts: nowIso(),
    type: 'incident_resolved',
    actor: body.actor,
    role: body.role,
    reason: body.rationale,
    detail: { budget_consumed_failures: served.indicator.budget.consumed_failures, budget_consumed_pct: served.indicator.budget.consumed_pct },
  })
  save()
  return ok(recompute(inc))
}

// ---- router ---------------------------------------------------------------------------------


// ---- resume: ESCALATED -> PLANNING so a human can try an allowed alternative (G) -----------
function resume(inc: Incident, body: { actor?: string; role?: string; rationale?: string }): MockResult {
  if (!body?.actor || !body.role) return err(422, 'VALIDATION_ERROR', 'actor and role are required')
  if (!APPROVER_ROLES.includes(body.role)) return err(403, 'FORBIDDEN_ROLE', `role ${body.role} cannot resume an incident`, { allowed_roles: APPROVER_ROLES })
  if (inc.status !== 'ESCALATED') return err(409, 'INVALID_TRANSITION', `incident is ${inc.status}; only ESCALATED can be resumed`, { current_status: inc.status })
  transition(inc, 'PLANNING', body.actor, body.rationale || 'resumed by a human')
  append(inc.id, { ts: nowIso(), type: 'incident_resumed', actor: body.actor, role: body.role, reason: body.rationale })
  save()
  return ok(recompute(inc))
}

// ---- plan edit (stored as a correction) ------------------------------------------------------
async function planEdit(inc: Incident, planId: string, body: PlanEditRequest): Promise<MockResult> {
  if (!body?.action_id || !body.args || !body.actor || !body.role) return err(422, 'VALIDATION_ERROR', 'action_id, args, actor and role are required')
  if (typeof body.args !== 'object' || Array.isArray(body.args)) return err(422, 'VALIDATION_ERROR', 'args must be a JSON object', { field: 'args' })
  const a = findAction(inc, planId, body.action_id)
  if ('status' in a && 'json' in a) return a
  const action = a as PlanAction
  if (!APPROVER_ROLES.includes(body.role))
    return err(403, 'FORBIDDEN_ROLE', `role ${body.role} cannot edit a plan`, { editor_roles: APPROVER_ROLES })
  if (!body.rationale?.trim()) return err(422, 'VALIDATION_ERROR', 'rationale is required')
  if (!['HELD', 'PROPOSED', 'APPROVED', 'READY'].includes(action.state) || action.safety.some((g) => g.result === 'REFUSE'))
    return err(409, 'INVALID_TRANSITION', `${action.action} is ${action.state}; only an undecided action can be edited`, { action_state: action.state })
  const beforeHash = action.args_hash ?? (await argsHash(action.args))
  const afterHash = await argsHash(body.args)
  if (beforeHash === afterHash) return err(422, 'VALIDATION_ERROR', 'args are unchanged', { args_hash: afterHash })
  const before = action.args
  const ts = nowIso()
  action.args = structuredClone(body.args)
  delete action.args_hash
  if (action.state === 'APPROVED') action.state = 'HELD'
  action.safety = action.safety.map((g) =>
    g.guard === 'ApprovalGuard' ? { ...g, result: 'HOLD', reason: `args changed by ${body.actor}; approval required for args ${afterHash.slice(0, 12)}` } : g,
  )
  append(inc.id, { ts, type: 'plan_edited', actor: body.actor, role: body.role, reason: body.rationale, before, after: body.args, detail: { plan_id: planId, action_id: action.id, args_hash_before: beforeHash, args_hash_after: afterHash } })
  append(inc.id, { ts, type: 'correction_recorded', actor: body.actor, role: body.role, reason: `plan edit kept for reuse: ${action.action}`, detail: { scope_key: `${action.action}/${action.target}`, action_id: action.id } })
  save()
  return ok(recompute(inc))
}

// ---- take over -------------------------------------------------------------------------------
function takeover(inc: Incident, body: TakeoverRequest): MockResult {
  if (!body?.actor || !body.role) return err(422, 'VALIDATION_ERROR', 'actor and role are required')
  if (body.role === 'eng-manager') return err(403, 'FORBIDDEN_ROLE', 'eng-manager is read-only', { role: body.role })
  if (!body.rationale?.trim()) return err(422, 'VALIDATION_ERROR', 'rationale is required')
  if (inc.agent.takeover)
    return err(409, 'INVALID_TRANSITION', `already taken over by ${inc.agent.takeover.actor}`, { takeover: inc.agent.takeover })
  if (['RESOLVED', 'CLOSED'].includes(inc.status)) return err(409, 'INVALID_TRANSITION', `incident is ${inc.status}`, { current_status: inc.status })
  const ts = nowIso()
  inc.agent.takeover = { actor: body.actor, role: body.role, ts, rationale: body.rationale }
  append(inc.id, { ts, type: 'takeover', actor: body.actor, role: body.role, reason: body.rationale, before: inc.agent.autonomy, after: 'L0 (human in control)' })
  save()
  return ok(recompute(inc))
}

// ---- trajectory: the agent's steps, derived from the incident content ------------------------
function trajectory(inc: Incident): TrajectoryStep[] {
  const t0 = inc.decision_time
  const ind = inc.indicator
  const ev = Object.entries(inc.evidence)
  const ids = (prefix: string) => ev.filter(([k]) => k.startsWith(prefix)).map(([k]) => k)
  const chosen = inc.candidates.find((c) => c.verdict === 'chosen')
  const allow = (layer: string, reason: string) => ({ layer, decision: 'ALLOW', reason })
  const steps: Omit<TrajectoryStep, 'step'>[] = [
    { ts: at(t0, 0), kind: 'tool', tool: 'query_metrics', args: { service: ind.service, window: '1h' }, result: `${ind.user_visible.errors.toLocaleString()} / ${ind.user_visible.total.toLocaleString()} user-visible errors`, evidence: ids('MET'), guardrails: [allow('ToolGuard', 'read tool on allowlist')], duration_ms: 42 },
    { ts: at(t0, 1), kind: 'tool', tool: 'query_logs', args: { service: ind.service }, result: `${ids('LOG').length} log records (wrapped as untrusted)`, evidence: ids('LOG'), guardrails: [allow('ToolGuard', 'read tool on allowlist'), allow('InjectionGuard', 'no instructions found in log text')], duration_ms: 61 },
    { ts: at(t0, 1), kind: 'tool', tool: 'get_trace', args: { service: ind.service }, result: `${ids('SPN').length} spans`, evidence: ids('SPN'), guardrails: [allow('ToolGuard', 'read tool on allowlist')], duration_ms: 38 },
    { ts: at(t0, 2), kind: 'tool', tool: 'list_changes', args: { since: at(t0, -3600) }, result: `${inc.candidates.length} candidate change(s)`, evidence: ids('CFG'), guardrails: [allow('ToolGuard', 'read tool on allowlist')], duration_ms: 27 },
    {
      ts: at(t0, 3), kind: 'model', tool: 'propose_attribution',
      args: { candidates: inc.candidates.map((c) => c.id) },
      result: chosen ? `${chosen.object} · ${chosen.field} ${chosen.old} → ${chosen.new}` : 'insufficient evidence · NEEDS_REVIEW',
      evidence: chosen?.evidence,
      guardrails: [allow('OutputGuard', 'JSON schema valid'), allow('EvidenceGuard', `${chosen?.evidence.length ?? 0}/${chosen?.evidence.length ?? 0} cited IDs exist`), allow('ScopeGuard', 'object is in the candidate list')],
      tokens: 1840, duration_ms: 940,
    },
  ]
  if (inc.plan) {
    steps.push({
      ts: at(t0, 5), kind: 'model', tool: 'propose_plan', args: { plan_id: inc.plan.id },
      result: inc.plan.actions.map((a) => `${a.action}:${a.state}`).join(', '),
      guardrails: [allow('OutputGuard', 'JSON schema valid'), ...inc.plan.actions.map((a) => {
        const stop = a.safety.find((g) => g.result === 'REFUSE') ?? a.safety.find((g) => g.result === 'HOLD')
        return { layer: stop?.guard ?? 'PolicyGuard', decision: stop?.result === 'REFUSE' ? 'REJECT' : stop?.result === 'HOLD' ? 'HOLD' : 'ALLOW', reason: `${a.action}: ${stop ? `${stop.result} · ${stop.reason}` : 'all guards pass'}` }
      })],
      tokens: 1210, duration_ms: 780,
    })
  }
  if (inc.status === 'ESCALATED' || inc.status === 'NEEDS_REVIEW')
    steps.push({ ts: at(t0, 8), kind: 'tool', tool: 'ask_operator', args: { reason: inc.status }, result: inc.severity.reason, guardrails: [allow('ToolGuard', 'propose tool on allowlist')], duration_ms: 5 })
  for (const e of state.history[inc.id] ?? []) {
    if (e.type === 'takeover') steps.push({ ts: e.ts, kind: 'human', tool: 'takeover', args: { actor: e.actor }, result: 'agent stopped · human in control', guardrails: [{ layer: 'AutonomyGuard', decision: 'REJECT', reason: 'no further agent steps after takeover' }] })
    if (e.type === 'action_executed') steps.push({ ts: e.ts, kind: 'tool', tool: 'apply_simulated_action', args: (e.detail as Record<string, unknown>) ?? {}, result: e.reason ?? 'executed', guardrails: [allow('ToolGuard', 'write tool with dry_run + idempotency key'), allow('ApprovalGuard', 'approved args hash matches')] })
  }
  return steps.sort((a, b) => a.ts.localeCompare(b.ts)).map((s, i) => ({ step: i + 1, ...s }))
}

const delay = () => new Promise((r) => setTimeout(r, 120))

export async function mockFetch(method: string, rawPath: string, body?: unknown): Promise<MockResult> {
  await delay()
  const path = rawPath.split('?')[0]
  const seg = path.split('/').filter(Boolean).map(decodeURIComponent)

  if (method === 'GET' && path === '/healthz') return ok({ status: 'ok', mode: 'mock' })
  if (method === 'GET' && path === '/readyz') return ok({ status: 'ready', mode: 'mock' })
  if (method === 'GET' && path === '/platform/status')
    return ok({
      instance: 'browser-mock',
      version: 'mock',
      api: 'ok',
      store: { adapter: 'sessionStorage', ok: true },
      reasoning: { configured: 'rules', active: 'rules', breaker: 'closed' },
      reading: state.config.reading,
      incidents: state.incidents.size,
    })
  if (method === 'GET' && path === '/services') return ok(SERVICES)
  if (method === 'GET' && path === '/alerts') return ok([])
  if (method === 'GET' && path === '/revisions') {
    const object = new URLSearchParams(rawPath.split('?')[1] ?? '').get('object')
    const seen = new Map<string, unknown>()
    for (const inc of state.incidents.values())
      for (const c of inc.candidates)
        if (c.change.source !== 'k8s_status' && (!object || c.object === object))
          seen.set(`${c.object}|${c.change.sha ?? c.id}|${c.new}`, {
            id: c.evidence.find((e) => e.startsWith('CFG-')) ?? c.id,
            object: c.object,
            field: c.field,
            old: c.old,
            new: c.new,
            sha: c.change.sha,
            author: c.change.author,
            source: c.change.source,
            committed_at: c.change.committed_at,
          })
    return ok([...seen.values()])
  }
  if (method === 'GET' && path === '/config/agent')
    return ok({
      reasoning: { adapter: 'rules', breaker: { failure_threshold: 3, reset_after_seconds: 60 } },
      autonomy: { default: state.autonomy, per_action: { retry_with_backoff: 'L3', open_revert_pr: 'L1', roll_back: 'L2', quarantine: 'L2', abort_canary: 'L2' }, kill_switch: state.killSwitch },
      tools: { read: ['query_metrics', 'query_logs', 'get_trace', 'list_changes'], propose: ['propose_attribution', 'propose_plan'], write: ['open_revert_pr'] },
      budgets: { max_agent_steps: 12, max_tool_calls: 30 },
      approvals: { timeout_minutes: 10, on_timeout: 'escalate' },
    })

  if (path === '/config/slo') {
    if (method === 'GET') return ok(state.config)
    if (method === 'PUT') {
      const next = body as SloConfig
      const o = next?.defaults?.objective
      if (typeof o !== 'number' || o <= 0 || o >= 1)
        return err(422, 'VALIDATION_ERROR', 'defaults.objective must be a number between 0 and 1', { field: 'defaults.objective' })
      state.config = structuredClone(next)
      save()
      return ok(state.config)
    }
  }

  if (method === 'GET' && path === '/incidents') return ok([...state.incidents.values()].map(recompute).reverse())

  if (seg[0] === 'history' && seg.length === 2 && method === 'GET') {
    if (!state.incidents.has(seg[1])) return err(404, 'UNKNOWN_REFERENCE', `entity ${seg[1]} not found`, { entity_id: seg[1] })
    return ok(state.history[seg[1]] ?? [])
  }

  if (seg[0] === 'incidents' && seg.length >= 2) {
    const inc = state.incidents.get(seg[1])
    if (!inc) return err(404, 'UNKNOWN_REFERENCE', `incident ${seg[1]} not found`, { incident_id: seg[1] })
    if (seg.length === 2 && method === 'GET') return ok(recompute(inc))
    if (seg.length === 3 && seg[2] === 'trajectory' && method === 'GET') return ok(trajectory(inc))
    if (method === 'POST' && seg[2] === 'plans' && seg[4] === 'edit') return await planEdit(inc, seg[3], body as PlanEditRequest)
    if (method === 'POST' && seg[2] === 'agent' && seg[3] === 'takeover') return takeover(inc, body as TakeoverRequest)
    if (method === 'POST') {
      try {
        switch (seg[2]) {
          case 'attribution':
            return attributionDecision(inc, body as AttributionDecisionRequest)
          case 'approvals':
            return await approval(inc, body as ApprovalRequest)
          case 'actions':
            return execute(inc, body as ActionRequest)
          case 'verification':
            return verify(inc, body as { actor?: string })
          case 'closure':
            return closure(inc, body as ClosureRequest)
          case 'explain': {
            const ai = inc.attribution.ai
            if (!ai) return err(409, 'INVALID_TRANSITION', 'no attribution to explain', { current_status: inc.status })
            append(inc.id, { ts: nowIso(), type: 'agent_step', actor: 'sardar', role: 'agent', reason: `explain: ${ai.adapter} (simulated, no model called)` })
            save()
            return ok(ai)
          }
          case 'resume':
            return resume(inc, body as { actor?: string; role?: string; rationale?: string })
        }
      } catch (e) {
        if (e instanceof Refusal) return e.result
        throw e
      }
    }
  }

  if (method === 'POST' && path === '/replays') {
    const req = body as ReplayRequest
    const template = mockIncidents[req?.scenario]
    if (!template)
      return err(404, 'UNKNOWN_REFERENCE', `scenario ${req?.scenario} has no mock fixture`, {
        scenario: req?.scenario,
        mock_scenarios: Object.keys(mockIncidents),
      })
    const inc = addIncident(template)
    state.replaySeq += 1
    save()
    return ok({ replay_id: `RPL-${String(state.replaySeq).padStart(4, '0')}`, incident_ids: [inc.id] }, 201)
  }

  if (method === 'POST' && path === '/autonomy') {
    const level = (body as { level?: string })?.level
    if (!level || !(level in RANK)) return err(422, 'VALIDATION_ERROR', 'level must be one of L0, L1, L2, L3', { level })
    const before = state.autonomy
    state.autonomy = level
    for (const inc of state.incidents.values())
      if (!['RESOLVED', 'CLOSED'].includes(inc.status)) append(inc.id, { ts: nowIso(), type: 'autonomy_changed', actor: 'operator', before, after: level })
    try {
      agentPass(`autonomy ${before} → ${level}`)
    } catch (e) {
      if (!(e instanceof Refusal)) throw e
    }
    save()
    return ok({ level: state.autonomy })
  }
  if (method === 'POST' && path === '/kill-switch') {
    state.killSwitch = (body as { on: boolean }).on
    for (const inc of state.incidents.values())
      if (!['RESOLVED', 'CLOSED'].includes(inc.status)) append(inc.id, { ts: nowIso(), type: 'kill_switch', actor: 'operator', after: state.killSwitch ? 'on (L0)' : 'off' })
    save()
    return ok({ on: state.killSwitch })
  }
  if (method === 'POST' && path === '/admin/reset') {
    sessionStorage.removeItem(STORE_KEY)
    return ok({ reset: true, note: 'reload the page to re-seed the mock' })
  }

  return err(404, 'UNKNOWN_REFERENCE', `no mock for ${method} ${path}`)
}

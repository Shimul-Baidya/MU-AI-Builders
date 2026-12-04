// Types mirror MASTER_PLAN §4.5 and §6.1 exactly. Do not rename fields.
// Optional fields are ones the contract shows as nullable or the list endpoints may omit.

export type LifecycleStatus =
  | 'DETECTED'
  | 'ATTRIBUTING'
  | 'ATTRIBUTED'
  | 'NEEDS_REVIEW'
  | 'PLANNING'
  | 'AWAITING_APPROVAL'
  | 'EXECUTING'
  | 'VERIFYING'
  | 'RESOLVED'
  | 'ESCALATED'

export type SeverityLevel = 'SEV-1' | 'SEV-2' | 'SEV-3' | 'UNATTRIBUTED'
export type Reading = 'part1' | 'corrected'
export type TierState = 'FIRING' | 'NOT_FIRING' | 'INSUFFICIENT_DATA' | 'PROJECTED' | string
export type GuardResult = 'PASS' | 'HOLD' | 'REFUSE' | string
export type AutonomyLevel = 'L0' | 'L1' | 'L2' | 'L3'

export interface Severity {
  level: SeverityLevel
  reason: string
}

export interface RateBlock {
  total: number
  errors: number
  rate: number
}

export interface Exclusion {
  id: string
  removed: number
  sli_without: number
  explain: string
}

export interface LadderTier {
  tier: number
  long: string
  short: string
  factor: number
  burn_long: number | null
  burn_short: number | null
  state: TierState
  projected_fire_at: string | null
  /** How the reading filled a missing window (e.g. "long window extrapolated…"). */
  assumption?: string
}

export interface Budget {
  allowed_failures: number
  consumed_failures: number
  consumed_pct: number
  remaining_pct: number
}

export interface Indicator {
  service: string
  measured_at: string
  objective: number
  raw: RateBlock
  exclusions: Exclusion[]
  user_visible: RateBlock & { sli: number }
  metric_path_agrees: boolean
  budget: Budget
  ladder: LadderTier[]
  single_window: { window: string; burn: number }
}

export interface ChangeRef {
  source: string
  sha?: string
  author?: string
  merged_by?: string
  committed_at?: string
  merged_at?: string
  synced_at?: string
  message?: string
}

export interface CandidateChecks {
  mechanism: boolean
  direction: boolean
  before_onset: boolean
  binding: boolean
}

export interface Candidate {
  id: string
  object: string
  field: string
  old: string
  new: string
  change: ChangeRef
  mechanism: string
  checks: CandidateChecks
  evidence: string[]
  verdict: 'chosen' | 'ruled_out' | 'candidate' | string
  /** Reason when ruled out (API). */
  why?: string
}

export interface RuledOut {
  what: string
  why: string
  candidate_id?: string
}

/** attribution.ai, also returned by POST /incidents/{id}/explain. */
export interface AiBlock {
  /** "llm (gemini-3.5-flash)" | "rules (AI analysis pending)" | "rules (fallback: <reason>)" */
  adapter: string
  intent: string
  intent_quote?: string
  narrative: string
  unknowns: string[]
  /** The model and the rules disagree (or the critic objected): a human must review. */
  review_requested?: boolean
  disagreements?: unknown[]
  model?: string
  [k: string]: unknown
}

export interface Attribution {
  state: string
  candidate_id: string | null
  distinguishing_metric?: string
  ai?: AiBlock
  human: {
    decision: string | null
    actor?: string
    role?: string
    ts?: string
    rationale?: string
    /** Present after decision "correct": the Owner's corrected cause (stored as a correction for Learn). */
    correction?: AttributionCorrection
  }
  missing_evidence?: string[]
  question?: string
}

export interface EvidenceItem {
  kind: string
  query: string
  value?: unknown
  adapter?: string
  raw?: unknown
  /** Log text, commit messages, span attributes: data, never instructions. */
  untrusted?: boolean
}

export interface Blast {
  services: string[]
  routes: string[]
  pods: string[]
  internal_rate: number | null
  user_visible_rate: number | null
  amplification: number | null
  /** Corrected reading: total attempts ÷ first attempts. */
  load_amplification?: number | null
  /** Source counters behind the rates (e.g. upstream_rq_total, upstream_rq_retry). */
  counters?: Record<string, unknown>
}

export interface SafetyResult {
  guard: string
  result: GuardResult
  reason: string
  approver_role?: string | null
}

export interface PlanAction {
  id: string
  ladder_level: number
  action: string
  target: string
  args: Record<string, unknown>
  idempotency: string
  reversible: { value: boolean; undo: string }
  blast_radius: string
  autonomy_required: AutonomyLevel | string
  safety: SafetyResult[]
  state: string
  /** out_of_band | git: how the change reaches the target (SelfHealOwnershipGuard depends on it). */
  channel?: string
  /** Server-computed hash of `args`; when present the UI sends it back verbatim in approvals. */
  args_hash?: string
}

export interface Plan {
  id: string
  actions: PlanAction[]
  rejected: { action: string; why: string }[]
}

export interface SagaStep {
  step: string
  state: string
  ts?: string
  ref?: string
}

export interface Verification {
  cause_removed: boolean | null
  symptom_resolved: boolean | null
  series: { ts: string; sli: number }[]
}

export interface AgentSummary {
  autonomy: AutonomyLevel | string
  kill_switch: boolean
  steps: number
  last_guardrail: string
  /** Set once a human takes over: the agent stops at its next step. */
  takeover?: { actor: string; role?: string; ts: string; rationale?: string } | null
}

export interface Incident {
  id: string
  title: string
  /** Scenario the replay came from (API field; absent for live incidents). */
  scenario?: string
  status: LifecycleStatus
  severity: Severity
  reading: Reading
  decision_time: string
  indicator: Indicator
  candidates: Candidate[]
  ruled_out: RuledOut[]
  attribution: Attribution
  evidence: Record<string, EvidenceItem>
  blast: Blast
  plan: Plan | null
  saga: SagaStep[]
  verification: Verification
  agent: AgentSummary
  history_count: number
  /** Optional per-stage result from the pipeline; the UI derives it from the view when absent. */
  pipeline?: PipelineStage[]
}

export interface PipelineStage {
  stage: string
  state: 'done' | 'current' | 'stopped' | 'pending' | string
  reason?: string
}

/** GET /revisions: one config change (git, gitops, k8s audit, flags). */
export interface Revision {
  id: string
  object: string
  field: string
  old: string
  new: string
  sha?: string
  author?: string
  source: string
  committed_at?: string
  message?: string
  [k: string]: unknown
}

/** GET /config/agent (config/agent.yaml). */
export interface AgentConfig {
  reasoning?: { adapter?: string; llm?: Record<string, unknown>; breaker?: { failure_threshold?: number; reset_after_seconds?: number } }
  autonomy?: { default?: string; per_action?: Record<string, string>; kill_switch?: boolean }
  tools?: Record<string, string[]>
  budgets?: Record<string, number>
  approvals?: { timeout_minutes?: number; on_timeout?: string }
  [k: string]: unknown
}

/** GET /readyz */
export interface Readiness {
  status: string
  [k: string]: unknown
}

/** GET /platform/status (subset the UI reads). */
export interface PlatformStatus {
  instance?: string
  version?: string
  api?: string
  store?: { adapter?: string; ok?: boolean }
  reasoning?: { configured?: string; active?: string; /** closed | open | half_open */ breaker?: string }
  reading?: string
  incidents?: number
  [k: string]: unknown
}

/** GET /incidents may return full views or summaries; the UI only relies on these fields. */
export type IncidentListItem = Pick<Incident, 'id' | 'title' | 'status' | 'severity' | 'decision_time'> &
  Partial<Pick<Incident, 'indicator' | 'reading' | 'plan' | 'agent'>>

export interface Service {
  name: string
  owner?: string
  edge_path?: boolean
}

export interface ReplayRequest {
  scenario: string
  reading: Reading
  fixtures_dir?: string
  overrides?: { commit_messages?: Record<string, string>; log_texts?: Record<string, string> }
}

export interface ReplayResponse {
  replay_id: string
  incident_ids: string[]
  /** Same bytes + reading as an earlier replay: the existing incident is returned (R5). */
  deduplicated?: boolean
}

export interface ApiErrorBody {
  error: string
  message: string
  detail?: unknown
}

/** /config/slo mirrors config/slo.yaml (owned by backend). The UI edits known keys and preserves the rest. */
export interface SloConfig {
  reading?: Reading
  defaults?: {
    objective?: number
    window_days?: number
    budgeting_method?: string
    measured_at?: string
    [k: string]: unknown
  }
  services?: Record<string, { objective?: number; [k: string]: unknown }>
  exclusions?: { id: string; enabled?: boolean; match?: Record<string, unknown>; [k: string]: unknown }[]
  burn_rate_ladder?: { tier?: number; long: string; short: string; factor: number; action?: string; [k: string]: unknown }[]
  [k: string]: unknown
}

// ---- Commands (MASTER_PLAN §4.5). Validation order on the server: presence → identifiers →
// idempotency → authorisation/approval → state preconditions. The UI never decides policy.

/** Fields of a corrected attribution (docs/examples/api/attribution-success.json). */
export interface AttributionCorrection {
  object_kind: string
  object_name: string
  field: string
  previous_value: string
  current_value: string
  change_event: string
}

export type AttributionDecisionRequest = {
  decision: 'confirm' | 'decline' | 'correct'
  ruled_out: string[]
  actor: string
  role: string
  rationale?: string
} & Partial<AttributionCorrection>

export interface ApprovalRequest {
  plan_id: string
  action_id: string
  decision: 'approve' | 'reject' | 'escalate'
  args_hash: string
  actor: string
  role: string
  rationale: string
}

export interface ActionRequest {
  plan_id: string
  action_id: string
  idempotency_key: string
  actor: string
}

/** POST /incidents/{id}/actions result. A replay returns 200 with the original outcome. */
export interface ActionResult {
  action_id?: string
  idempotency_key?: string
  state?: string
  replayed?: boolean
  executed_at?: string
  actor?: string
  before?: unknown
  after?: unknown
  original?: ActionResult
  [k: string]: unknown
}

export interface ClosureRequest {
  actor: string
  role: string
  rationale: string
}

/** Append-only audit event (GET /history/{entity_id}). */
export interface HistoryEvent {
  id?: string
  seq?: number
  ts: string
  type: string
  entity_id?: string
  actor?: string
  role?: string
  /** human | agent | system. Derived in the UI when the API omits it. */
  actor_type?: string
  reason?: string
  before?: unknown
  after?: unknown
  detail?: unknown
}

/** POST /incidents/{id}/plans/{pid}/edit: operator edit, stored as a correction. */
export interface PlanEditRequest {
  action_id: string
  args: Record<string, unknown>
  actor: string
  role: string
  rationale: string
}

/** POST /incidents/{id}/agent/takeover */
export interface TakeoverRequest {
  actor: string
  role: string
  rationale: string
}

export interface GuardrailDecision {
  layer: string
  decision: 'ALLOW' | 'HOLD' | 'REJECT' | string
  reason?: string
}

/** GET /incidents/{id}/trajectory: one bounded-agent step (recorded as an agent_step event). */
export interface TrajectoryStep {
  step: number
  ts: string
  kind: 'tool' | 'model' | 'human' | string
  tool: string
  /** Agent crew role (planner, investigator, critic…), runbook skill and adapter that produced the step. */
  role?: string | null
  skill?: string | null
  adapter?: string | null
  model?: string | null
  summary?: string | null
  args?: Record<string, unknown>
  result?: string
  evidence?: string[]
  guardrails: GuardrailDecision[]
  tokens?: number
  duration_ms?: number
  rejected?: boolean
}

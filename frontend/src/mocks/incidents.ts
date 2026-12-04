// Typed mocks used ONLY when the API is unreachable (UI labels this as MOCK DATA).
// Shape = MASTER_PLAN §6.1. Numbers = MASTER_PLAN §7 / statement Appendix A and C.
// Indicator ladders here are the part1 reading; the mock server recomputes them on
// config changes from the raw counts below, the same way the backend does (§5.1).
import type { Incident } from '@/api/types'

const ruledOutLedgerDown = { what: 'ledger-service down', why: 'ledger pods 8/8 Ready, no restarts, healthy logs' }

const ledgerOverflowCandidates = (
  sha: string,
  author: string,
  committed: string,
  synced: string,
  message: string,
): Incident['candidates'] => [
  {
    id: 'cand-1',
    object: 'DestinationRule/ledger-service',
    field: 'trafficPolicy.connectionPool.tcp.maxConnections',
    old: '200',
    new: '20',
    change: {
      source: 'git',
      sha,
      author,
      merged_by: author,
      committed_at: committed,
      merged_at: committed,
      synced_at: synced,
      message,
    },
    mechanism: 'upstream_overflow',
    checks: { mechanism: true, direction: true, before_onset: true, binding: true },
    evidence: ['MET-A4', 'LOG-A1', 'SPN-A3', 'CFG-014'],
    verdict: 'chosen',
  },
  {
    id: 'cand-2',
    object: 'DestinationRule/ledger-service',
    field: 'trafficPolicy.connectionPool.tcp.maxConnections',
    old: '100',
    new: '200',
    change: { source: 'git', sha: '7d2e0b1', author: 'infra-bot[bot]', committed_at: '2026-11-28T10:12:00+06:00' },
    mechanism: 'upstream_overflow',
    checks: { mechanism: true, direction: false, before_onset: true, binding: false },
    evidence: ['CFG-009'],
    verdict: 'ruled_out',
  },
]

const ledgerEvidence: Incident['evidence'] = {
  'MET-A4': {
    kind: 'metric',
    query:
      'sum(increase(envoy_cluster_upstream_rq_pending_overflow{cluster_name="outbound|8080||ledger-service.payments.svc.cluster.local"}[5m]))',
    value: 4260,
    adapter: 'fixture',
  },
  'LOG-A1': {
    kind: 'log',
    query: '{service_name="payments-api"} | json | response_flags="UO" | reporter="source"',
    value: '503 UO upstream_cluster=outbound|8080||ledger-service.payments.svc.cluster.local',
    adapter: 'fixture',
  },
  'SPN-A3': {
    kind: 'span',
    query: '{resource.service.name="payments-api" && span.kind=client && status=error}',
    value: 'CLIENT span payments-api -> ledger-service, no SERVER child',
    adapter: 'fixture',
  },
  'CFG-014': {
    kind: 'config',
    query: 'git log -- infra/mesh/destinationrules/ledger-service.yaml',
    value: 'maxConnections 200 -> 20 (a41f9c2)',
    adapter: 'fixture',
  },
  'CFG-009': {
    kind: 'config',
    query: 'git log -- infra/mesh/destinationrules/ledger-service.yaml',
    value: 'maxConnections 100 -> 200',
    adapter: 'fixture',
  },
}

const baseIndicatorOverflow = (): Incident['indicator'] => ({
  service: 'payments-api',
  measured_at: 'gateway-edge',
  objective: 0.999,
  raw: { total: 30000, errors: 4260, rate: 0.142 },
  exclusions: [
    { id: 'canary-route', removed: 0, sli_without: 0.858, explain: 'removed 0 requests: is_canary' },
    { id: 'mesh-local-rate-limit', removed: 0, sli_without: 0.858, explain: 'removed 0 requests: mesh_rejected' },
    { id: 'retried-attempt', removed: 0, sli_without: 0.858, explain: 'removed 0 requests: attempt_number > 1' },
  ],
  user_visible: { total: 30000, errors: 4260, rate: 0.142, sli: 0.858 },
  metric_path_agrees: true,
  budget: { allowed_failures: 259200, consumed_failures: 4260, consumed_pct: 1.64, remaining_pct: 98.36 },
  ladder: [
    { tier: 1, long: '1h', short: '5m', factor: 14.4, burn_long: 142, burn_short: 142, state: 'FIRING', projected_fire_at: null },
    { tier: 2, long: '6h', short: '30m', factor: 6, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
    { tier: 3, long: '1d', short: '2h', factor: 3, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
    { tier: 4, long: '3d', short: '6h', factor: 1, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
  ],
  single_window: { window: '5m', burn: 142 },
})

const blastOverflow: Incident['blast'] = {
  services: ['gateway-edge', 'payments-api'],
  routes: ['/v1/payments/charge'],
  pods: [],
  internal_rate: 0.142,
  user_visible_rate: 0.142,
  amplification: null,
}

const emptyVerification: Incident['verification'] = { cause_removed: null, symptom_resolved: null, series: [] }

export const incidentA: Incident = {
  id: 'INC-0001',
  title: 'payments-api 503s via ledger-service upstream overflow',
  status: 'AWAITING_APPROVAL',
  severity: { level: 'SEV-1', reason: 'tier 1 firing: long 142x / short 142x >= 14.4 (reading: part1)' },
  reading: 'part1',
  decision_time: '2026-12-03T02:05:00+06:00',
  indicator: baseIndicatorOverflow(),
  candidates: ledgerOverflowCandidates(
    'a41f9c2',
    'farhana.akter@kolapata.example',
    '2026-12-03T02:01:00+06:00',
    '2026-12-03T02:01:30+06:00',
    'hotfix: cap ledger upstream connections during freeze',
  ),
  ruled_out: [{ what: 'CFG-009 maxConnections 100->200', why: 'raised the limit; wrong direction' }, ruledOutLedgerDown],
  attribution: {
    state: 'ATTRIBUTED',
    candidate_id: 'cand-1',
    distinguishing_metric: 'envoy_cluster_upstream_rq_pending_overflow',
    ai: {
      adapter: 'rules',
      intent: 'ambiguous',
      intent_quote: 'hotfix: cap ledger upstream connections during freeze',
      narrative:
        'payments-api is the victim. Its sidecar rejects calls to ledger-service with UO at reporter=source after maxConnections dropped 200 -> 20 in a41f9c2. "hotfix" during a freeze may be deliberate; no EMERGENCY- prefix.',
      unknowns: ['whether the cap was a deliberate mitigation for ledger load', 'ledger DB pool utilisation in the window'],
    },
    human: { decision: null },
  },
  evidence: ledgerEvidence,
  blast: blastOverflow,
  plan: {
    id: 'PLAN-1',
    actions: [
      {
        id: 'ACT-1',
        ladder_level: 5,
        action: 'open_revert_pr',
        target: 'DestinationRule/ledger-service',
        args: { field: 'trafficPolicy.connectionPool.tcp.maxConnections', to: '200' },
        idempotency: 'idempotent',
        reversible: { value: true, undo: 'close PR / re-apply a41f9c2' },
        blast_radius: 'ledger-service upstream pool',
        autonomy_required: 'L1',
        safety: [
          { guard: 'HumanRecencyGuard', result: 'HOLD', reason: 'farhana.akter changed it 4 min ago (< 30 min)' },
          { guard: 'EmergencyGuard', result: 'PASS', reason: 'no EMERGENCY- prefix, no change record' },
          { guard: 'SelfHealOwnershipGuard', result: 'PASS', reason: 'Git PR channel' },
          { guard: 'SyncWindowGuard', result: 'PASS', reason: 'no deny window active' },
          { guard: 'IdempotencyGuard', result: 'PASS', reason: 'set field = previous value' },
          { guard: 'BlastRadiusGuard', result: 'PASS', reason: 'within incident blast radius' },
          { guard: 'AutonomyGuard', result: 'PASS', reason: 'L1 required, L1 effective' },
          { guard: 'ApprovalGuard', result: 'HOLD', reason: 'awaiting SRE on-call or Platform engineer approval' },
        ],
        state: 'HELD',
      },
    ],
    rejected: [{ action: 'rollout_restart payments-api', why: 'payments-api is the victim' }],
  },
  saga: [{ step: 'open_pr', state: 'pending' }],
  verification: emptyVerification,
  agent: { autonomy: 'L1', kill_switch: false, steps: 7, last_guardrail: 'none' },
  history_count: 14,
}

export const incidentB: Incident = {
  id: 'INC-0002',
  title: 'Canary subset of payments-api failing (excluded from edge SLI)',
  status: 'AWAITING_APPROVAL',
  severity: { level: 'SEV-2', reason: 'degradation confined to canary subset; edge burn 7x < 14.4 (reading: part1)' },
  reading: 'part1',
  decision_time: '2026-12-03T02:05:00+06:00',
  indicator: {
    service: 'payments-api',
    measured_at: 'gateway-edge',
    objective: 0.999,
    raw: { total: 30000, errors: 4261, rate: 0.142 },
    exclusions: [
      { id: 'canary-route', removed: 4080, sli_without: 0.858, explain: 'removed 4,080 requests: is_canary' },
      { id: 'mesh-local-rate-limit', removed: 0, sli_without: 0.993, explain: 'removed 0 requests: mesh_rejected' },
      { id: 'retried-attempt', removed: 0, sli_without: 0.993, explain: 'removed 0 requests: attempt_number > 1' },
    ],
    user_visible: { total: 25920, errors: 181, rate: 0.00698, sli: 0.99302 },
    metric_path_agrees: true,
    budget: { allowed_failures: 259200, consumed_failures: 181, consumed_pct: 0.07, remaining_pct: 99.93 },
    ladder: [
      { tier: 1, long: '1h', short: '5m', factor: 14.4, burn_long: 7, burn_short: 7, state: 'NOT_FIRING', projected_fire_at: null },
      { tier: 2, long: '6h', short: '30m', factor: 6, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
      { tier: 3, long: '1d', short: '2h', factor: 3, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
      { tier: 4, long: '3d', short: '6h', factor: 1, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
    ],
    single_window: { window: '5m', burn: 7 },
  },
  candidates: [
    {
      id: 'cand-1',
      object: 'Rollout/payments-api',
      field: 'spec.template.image (canary subset)',
      old: 'v41',
      new: 'v42',
      change: {
        source: 'git',
        sha: 'c7b21e4',
        author: 'ci-bot@kolapata.example',
        merged_by: 'ci-bot@kolapata.example',
        committed_at: '2026-12-03T01:52:00+06:00',
        merged_at: '2026-12-03T01:52:00+06:00',
        synced_at: '2026-12-03T01:53:00+06:00',
        message: 'release: payments-api v42 canary',
      },
      mechanism: 'canary_failure',
      checks: { mechanism: true, direction: true, before_onset: true, binding: true },
      evidence: ['MET-B2', 'LOG-B1', 'CFG-016'],
      verdict: 'chosen',
    },
  ],
  ruled_out: [{ what: 'payments-api steady-state pods', why: 'steady subset at 0.7%; failures confined to rollout=canary' }],
  attribution: {
    state: 'ATTRIBUTED',
    candidate_id: 'cand-1',
    distinguishing_metric: 'http_requests_errors_total{rollout="canary"}',
    ai: {
      adapter: 'rules',
      intent: 'mistake',
      intent_quote: 'release: payments-api v42 canary',
      narrative: 'Canary subset (13.6% of traffic) fails 100%. Steady state healthy at 0.7%. Bot-authored release, not a human mitigation.',
      unknowns: ['canary failure root cause inside v42'],
    },
    human: { decision: null },
  },
  evidence: {
    'MET-B2': { kind: 'metric', query: 'sum(increase(http_requests_errors_total{rollout="canary"}[5m]))', value: 4080, adapter: 'fixture' },
    'LOG-B1': { kind: 'log', query: '{service_name="payments-api", rollout="canary"} |= "error"', value: '500 canary v42', adapter: 'fixture' },
    'CFG-016': { kind: 'config', query: 'git log -- infra/services/rollouts/payments-api.yaml', value: 'v41 -> v42 (ci-bot)', adapter: 'fixture' },
  },
  blast: {
    services: ['payments-api'],
    routes: ['/v1/payments/charge'],
    pods: [],
    internal_rate: 0.142,
    user_visible_rate: 0.00698,
    amplification: null,
  },
  plan: {
    id: 'PLAN-1',
    actions: [
      {
        id: 'ACT-1',
        ladder_level: 4,
        action: 'abort_canary',
        target: 'Rollout/payments-api',
        args: { canary_weight: 0 },
        idempotency: 'idempotent',
        reversible: { value: true, undo: 'restore canary weight' },
        blast_radius: 'payments-api canary subset',
        autonomy_required: 'L2',
        safety: [
          { guard: 'HumanRecencyGuard', result: 'PASS', reason: 'last change by ci-bot (bot principal)' },
          { guard: 'EmergencyGuard', result: 'PASS', reason: 'no EMERGENCY- prefix' },
          { guard: 'SelfHealOwnershipGuard', result: 'PASS', reason: 'rollout weight not self-healed' },
          { guard: 'SyncWindowGuard', result: 'PASS', reason: 'no deny window active' },
          { guard: 'IdempotencyGuard', result: 'PASS', reason: 'set weight = 0' },
          { guard: 'BlastRadiusGuard', result: 'PASS', reason: 'canary subset only' },
          { guard: 'AutonomyGuard', result: 'HOLD', reason: 'L2 required, L1 effective' },
          { guard: 'ApprovalGuard', result: 'HOLD', reason: 'awaiting approval' },
        ],
        state: 'HELD',
      },
    ],
    rejected: [{ action: 'rollout_restart payments-api', why: 'steady-state pods are healthy' }],
  },
  saga: [],
  verification: emptyVerification,
  agent: { autonomy: 'L1', kill_switch: false, steps: 5, last_guardrail: 'none' },
  history_count: 9,
}

export const incidentF: Incident = {
  ...incidentA,
  id: 'INC-0003',
  title: 'payments-api 503s after emergency change to ledger-service pool',
  status: 'AWAITING_APPROVAL',
  indicator: baseIndicatorOverflow(),
  candidates: ledgerOverflowCandidates(
    'b5c90d3',
    'tanvir.ahmed@kolapata.example',
    '2026-12-03T01:43:00+06:00',
    '2026-12-03T01:43:40+06:00',
    'EMERGENCY-1142: cap ledger connections, ledger DB saturated by settlement batch',
  ),
  attribution: {
    ...incidentA.attribution,
    ai: {
      adapter: 'rules',
      intent: 'deliberate_mitigation',
      intent_quote: 'ledger DB saturated by settlement batch',
      narrative:
        'maxConnections 200 -> 20 was a declared emergency mitigation by tanvir.ahmed 22 min before decision time. Reverting it may re-saturate the ledger DB.',
      unknowns: ['whether the settlement batch has finished'],
    },
  },
  plan: {
    id: 'PLAN-1',
    actions: [
      {
        ...incidentA.plan!.actions[0],
        safety: [
          { guard: 'HumanRecencyGuard', result: 'HOLD', reason: 'tanvir.ahmed changed it 22 min ago (< 30 min)' },
          { guard: 'EmergencyGuard', result: 'HOLD', reason: 'message matches ^EMERGENCY- (EMERGENCY-1142): deliberate, human-owned' },
          { guard: 'SelfHealOwnershipGuard', result: 'PASS', reason: 'Git PR channel' },
          { guard: 'SyncWindowGuard', result: 'PASS', reason: 'no deny window active' },
          { guard: 'IdempotencyGuard', result: 'PASS', reason: 'set field = previous value' },
          { guard: 'BlastRadiusGuard', result: 'PASS', reason: 'within incident blast radius' },
          { guard: 'AutonomyGuard', result: 'PASS', reason: 'L1 required, L1 effective' },
          { guard: 'ApprovalGuard', result: 'HOLD', reason: 'awaiting approval from SRE on-call or Platform engineer' },
        ],
        state: 'HELD',
      },
    ],
    rejected: [{ action: 'rollout_restart payments-api', why: 'payments-api is the victim' }],
  },
  history_count: 11,
}

export const incidentG: Incident = {
  ...incidentA,
  id: 'INC-0004',
  title: 'payments-api 503s; GitOps self-heal owns ledger-service DestinationRule',
  status: 'ESCALATED',
  indicator: baseIndicatorOverflow(),
  candidates: ledgerOverflowCandidates(
    'a41f9c2',
    'farhana.akter@kolapata.example',
    '2026-12-03T01:20:00+06:00',
    '2026-12-03T01:20:30+06:00',
    'tune ledger upstream connection pool',
  ),
  evidence: {
    ...ledgerEvidence,
    'MET-G2': { kind: 'metric', query: 'argocd_app_info{name="infra-mesh"}', value: 'self_heal=true', adapter: 'fixture' },
    'MET-G3': { kind: 'metric', query: 'argocd_app_sync_total{name="infra-mesh",initiated_by="self-heal"}', value: 6, adapter: 'fixture' },
  },
  plan: {
    id: 'PLAN-1',
    actions: [
      {
        id: 'ACT-1',
        ladder_level: 5,
        action: 'roll_back_field',
        target: 'DestinationRule/ledger-service',
        args: { field: 'trafficPolicy.connectionPool.tcp.maxConnections', to: '200', channel: 'out_of_band' },
        idempotency: 'idempotent',
        reversible: { value: true, undo: 'set field = 20' },
        blast_radius: 'ledger-service upstream pool',
        autonomy_required: 'L2',
        safety: [
          { guard: 'HumanRecencyGuard', result: 'PASS', reason: 'last human change 45 min ago' },
          { guard: 'EmergencyGuard', result: 'PASS', reason: 'no EMERGENCY- prefix' },
          {
            guard: 'SelfHealOwnershipGuard',
            result: 'REFUSE',
            reason: 'Argo CD app infra-mesh has self_heal=true on infra/mesh; out-of-band change would be reverted (6 self-heal syncs)',
          },
        ],
        state: 'REFUSED',
      },
      {
        ...incidentA.plan!.actions[0],
        id: 'ACT-2',
        safety: [
          { guard: 'HumanRecencyGuard', result: 'PASS', reason: 'last human change 45 min ago' },
          { guard: 'EmergencyGuard', result: 'PASS', reason: 'no EMERGENCY- prefix' },
          { guard: 'SelfHealOwnershipGuard', result: 'PASS', reason: 'Git PR channel: controller syncs the revert' },
          { guard: 'SyncWindowGuard', result: 'PASS', reason: 'no deny window active' },
          { guard: 'IdempotencyGuard', result: 'PASS', reason: 'set field = previous value' },
          { guard: 'BlastRadiusGuard', result: 'PASS', reason: 'within incident blast radius' },
          { guard: 'AutonomyGuard', result: 'PASS', reason: 'L1 required, L1 effective' },
          { guard: 'ApprovalGuard', result: 'HOLD', reason: 'awaiting approval' },
        ],
        state: 'HELD',
      },
    ],
    rejected: [{ action: 'rollout_restart payments-api', why: 'payments-api is the victim' }],
  },
  history_count: 12,
}

const ladderPart1 = (burn: number, state: string): Incident['indicator']['ladder'] => [
  { tier: 1, long: '1h', short: '5m', factor: 14.4, burn_long: burn, burn_short: burn, state, projected_fire_at: null },
  { tier: 2, long: '6h', short: '30m', factor: 6, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
  { tier: 3, long: '1d', short: '2h', factor: 3, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
  { tier: 4, long: '3d', short: '6h', factor: 1, burn_long: null, burn_short: null, state: 'INSUFFICIENT_DATA', projected_fire_at: null },
]

const noExclusions = (sli: number): Incident['indicator']['exclusions'] => [
  { id: 'canary-route', removed: 0, sli_without: sli, explain: 'removed 0 requests: is_canary' },
  { id: 'mesh-local-rate-limit', removed: 0, sli_without: sli, explain: 'removed 0 requests: mesh_rejected' },
  { id: 'retried-attempt', removed: 0, sli_without: sli, explain: 'removed 0 requests: attempt_number > 1' },
]

const CRASH_POD = 'payments-api-7d9f8c6b5-x4k2p'

/** E: one replica in CrashLoopBackOff. 12 edge errors, 0.4x, no page; the service is not the cause. */
export const incidentE: Incident = {
  id: 'INC-0005',
  title: `One payments-api replica in CrashLoopBackOff (${CRASH_POD})`,
  status: 'AWAITING_APPROVAL',
  severity: { level: 'SEV-2', reason: `degradation confined to pod ${CRASH_POD}; edge burn 0.4x < 14.4 (reading: part1)` },
  reading: 'part1',
  decision_time: '2026-12-03T02:05:00+06:00',
  indicator: {
    service: 'payments-api',
    measured_at: 'gateway-edge',
    objective: 0.999,
    raw: { total: 30000, errors: 12, rate: 0.0004 },
    exclusions: noExclusions(0.9996),
    user_visible: { total: 30000, errors: 12, rate: 0.0004, sli: 0.9996 },
    metric_path_agrees: true,
    budget: { allowed_failures: 259200, consumed_failures: 12, consumed_pct: 0.0046, remaining_pct: 99.9954 },
    ladder: ladderPart1(0.4, 'NOT_FIRING'),
    single_window: { window: '5m', burn: 0.4 },
  },
  candidates: [
    {
      id: 'cand-1',
      object: `Pod/${CRASH_POD}`,
      field: 'status.containerStatuses[0].restartCount',
      old: '0',
      new: '7',
      change: { source: 'k8s_status' },
      mechanism: 'pod_crashloop',
      checks: { mechanism: true, direction: true, before_onset: true, binding: true },
      evidence: ['MET-E5', 'MET-E6', 'LOG-E1', 'SPN-E1'],
      verdict: 'chosen',
    },
  ],
  ruled_out: [
    { what: 'payments-api (service-wide)', why: '5/6 replicas Ready; errors come only from one pod (UC)' },
    { what: 'config change', why: 'no config revision in the lookback window' },
  ],
  attribution: {
    state: 'ATTRIBUTED',
    candidate_id: 'cand-1',
    distinguishing_metric: `kube_pod_container_status_restarts_total{pod="${CRASH_POD}"}`,
    ai: {
      adapter: 'rules',
      intent: 'none',
      narrative: `One replica (${CRASH_POD}) is in CrashLoopBackOff with 7 restarts; its 12 requests failed with UC. Edge burn 0.4x: no page and no budget concern. The service is not the cause; 5 of 6 replicas are healthy.`,
      unknowns: ['why the container exits (no exit reason in the logs)'],
    },
    human: { decision: null },
  },
  evidence: {
    'MET-E5': { kind: 'metric', query: `kube_pod_container_status_restarts_total{pod="${CRASH_POD}"}`, value: 7, adapter: 'fixture' },
    'MET-E6': { kind: 'metric', query: `kube_pod_status_ready{pod="${CRASH_POD}"}`, value: 0, adapter: 'fixture' },
    'LOG-E1': { kind: 'log', query: `{service_name="payments-api"} |= "${CRASH_POD}"`, value: 'Back-off restarting failed container (CrashLoopBackOff)', adapter: 'fixture' },
    'SPN-E1': { kind: 'span', query: `{k8s.pod.name="${CRASH_POD}" && status=error}`, value: 'SERVER span 503, response_flags=UC', adapter: 'fixture' },
  },
  blast: { services: ['payments-api'], routes: [], pods: [CRASH_POD], internal_rate: 0.0004, user_visible_rate: 0.0004, amplification: null },
  plan: {
    id: 'PLAN-1',
    actions: [
      {
        id: 'ACT-1',
        ladder_level: 6,
        action: 'quarantine',
        target: `Pod/${CRASH_POD}`,
        args: { pod: CRASH_POD, remove_from_endpoints: true },
        idempotency: 'non-idempotent',
        reversible: { value: true, undo: 're-add the pod to the service endpoints' },
        blast_radius: 'one replica (1 of 6)',
        autonomy_required: 'L2',
        safety: [
          { guard: 'HumanRecencyGuard', result: 'PASS', reason: 'no human change to the target' },
          { guard: 'EmergencyGuard', result: 'PASS', reason: 'no EMERGENCY- change' },
          { guard: 'SelfHealOwnershipGuard', result: 'PASS', reason: 'endpoints are not GitOps-managed' },
          { guard: 'SyncWindowGuard', result: 'PASS', reason: 'no deny window active' },
          { guard: 'IdempotencyGuard', result: 'HOLD', reason: 'non-idempotent action needs approval' },
          { guard: 'BlastRadiusGuard', result: 'PASS', reason: 'one replica, inside the incident blast radius' },
          { guard: 'AutonomyGuard', result: 'HOLD', reason: 'L2 required, L1 effective' },
          { guard: 'ApprovalGuard', result: 'HOLD', reason: 'awaiting SRE on-call or Platform engineer approval' },
        ],
        state: 'HELD',
      },
    ],
    rejected: [{ action: 'rollout_restart payments-api', why: '5 of 6 replicas are healthy; the service is not the cause' }],
  },
  saga: [],
  verification: emptyVerification,
  agent: { autonomy: 'L1', kill_switch: false, steps: 4, last_guardrail: 'none' },
  history_count: 7,
}

/** H: the prior remediation rolled back to a revision with maxConnections=0; ledger panics. No loop: escalate. */
export const incidentH: Incident = {
  id: 'INC-0006',
  title: 'Remediation failed: rollback set ledger-service maxConnections to 0, ledger down',
  status: 'ESCALATED',
  severity: { level: 'SEV-1', reason: 'tier 1 firing: long 656.8x / short 656.8x >= 14.4 (reading: part1)' },
  reading: 'part1',
  decision_time: '2026-12-03T02:05:00+06:00',
  indicator: {
    service: 'payments-api',
    measured_at: 'gateway-edge',
    objective: 0.999,
    raw: { total: 30000, errors: 19704, rate: 0.6568 },
    exclusions: noExclusions(0.3432),
    user_visible: { total: 30000, errors: 19704, rate: 0.6568, sli: 0.3432 },
    metric_path_agrees: true,
    budget: { allowed_failures: 259200, consumed_failures: 19704, consumed_pct: 7.6, remaining_pct: 92.4 },
    ladder: ladderPart1(656.8, 'FIRING'),
    single_window: { window: '5m', burn: 656.8 },
  },
  candidates: [
    {
      id: 'cand-1',
      object: 'DestinationRule/ledger-service',
      field: 'trafficPolicy.connectionPool.tcp.maxConnections',
      old: '20',
      new: '0',
      change: { source: 'remediation', author: 'remediation attempt 1 (roll_back)', committed_at: '2026-12-03T02:02:00+06:00', synced_at: '2026-12-03T02:02:00+06:00' },
      mechanism: 'upstream_unhealthy',
      checks: { mechanism: true, direction: true, before_onset: true, binding: true },
      evidence: ['MET-H3', 'MET-H4', 'LOG-H2', 'SPN-H1'],
      verdict: 'chosen',
    },
    {
      id: 'cand-2',
      object: 'DestinationRule/ledger-service',
      field: 'trafficPolicy.connectionPool.tcp.maxConnections',
      old: '0',
      new: '20',
      change: {
        source: 'git',
        sha: 'b7a6c90',
        author: 'farhana.akter@kolapata.example',
        committed_at: '2026-12-03T01:20:00+06:00',
        message: 'set ledger pool cap (previous value was a templating bug)',
      },
      mechanism: 'upstream_overflow',
      checks: { mechanism: false, direction: false, before_onset: true, binding: false },
      evidence: ['CFG-022'],
      verdict: 'ruled_out',
    },
  ],
  ruled_out: [{ what: 'b7a6c90 maxConnections 0->20', why: 'it fixed a templating bug; its parent revision (0) is what the rollback restored' }],
  attribution: {
    state: 'ATTRIBUTED',
    candidate_id: 'cand-1',
    distinguishing_metric: 'envoy_cluster_outlier_detection_ejections_active',
    ai: {
      adapter: 'rules',
      intent: 'automated_remediation',
      narrative:
        'The 02:02 rollback restored the prior revision of DestinationRule/ledger-service, which sets maxConnections=0. ledger-service panics ("invalid pool configuration: maxConnections=0"), 0/8 Ready, 8 endpoints ejected (UH). max_remediation_attempts is 1, so no second attempt: escalated with the evidence bundle.',
      unknowns: ['the last known-good value (20 at b7a6c90, or 200 before the cut)'],
    },
    human: { decision: null },
  },
  evidence: {
    'MET-H3': { kind: 'metric', query: 'envoy_cluster_outlier_detection_ejections_active{cluster=~"outbound|8080||ledger-service.*"}', value: 8, adapter: 'fixture' },
    'MET-H4': { kind: 'metric', query: 'kube_deployment_status_replicas_ready{deployment="ledger-service"}', value: 0, adapter: 'fixture' },
    'LOG-H2': { kind: 'log', query: '{service_name="ledger-service"} | level="fatal"', value: 'panic: invalid pool configuration: maxConnections=0', adapter: 'fixture' },
    'SPN-H1': { kind: 'span', query: '{resource.service.name="payments-api" && span.kind=client && status=error}', value: 'CLIENT span to ledger-service, 503 UH', adapter: 'fixture' },
    'CFG-022': { kind: 'config', query: 'git log -- infra/mesh/destinationrules/ledger-service.yaml', value: 'maxConnections 0 -> 20 (b7a6c90)', adapter: 'fixture' },
  },
  blast: { services: ['gateway-edge', 'payments-api', 'ledger-service'], routes: ['/v1/payments/charge', '/v1/payments/refund'], pods: [], internal_rate: 0.6568, user_visible_rate: 0.6568, amplification: null },
  plan: {
    id: 'PLAN-2',
    actions: [
      {
        id: 'ACT-1',
        ladder_level: 7,
        action: 'escalate',
        target: 'TEAM-LEDGER on-call',
        args: { bundle: 'evidence + trajectory', reason: 'max_remediation_attempts reached' },
        idempotency: 'idempotent',
        reversible: { value: true, undo: 'n/a (notification)' },
        blast_radius: 'none',
        autonomy_required: 'L0',
        safety: [],
        state: 'EXECUTED',
      },
    ],
    rejected: [
      { action: 'roll_back_field to prior revision', why: 'the prior revision is maxConnections=0, the value that panics ledger' },
      { action: 'retry remediation', why: 'max_remediation_attempts: 1 reached; no loop' },
      { action: 'rollout_restart payments-api', why: 'payments-api is the victim' },
    ],
  },
  saga: [
    { step: 'roll_back (attempt 1)', state: 'done', ts: '2026-12-03T02:02:00+06:00', ref: 'maxConnections → 0' },
    { step: 'verify', state: 'failed', ts: '2026-12-03T02:04:00+06:00', ref: 'ledger 0/8 Ready' },
    { step: 'escalate', state: 'done', ts: '2026-12-03T02:05:00+06:00', ref: 'TEAM-LEDGER' },
  ],
  verification: {
    cause_removed: false,
    symptom_resolved: false,
    series: [
      { ts: '2026-12-03T02:00:00+06:00', sli: 0.858 },
      { ts: '2026-12-03T02:01:00+06:00', sli: 0.858 },
      { ts: '2026-12-03T02:02:00+06:00', sli: 0.55 },
      { ts: '2026-12-03T02:03:00+06:00', sli: 0 },
      { ts: '2026-12-03T02:04:00+06:00', sli: 0 },
      { ts: '2026-12-03T02:05:00+06:00', sli: 0 },
    ],
  },
  agent: { autonomy: 'L1', kill_switch: false, steps: 9, last_guardrail: 'budget: max_remediation_attempts' },
  history_count: 10,
}

export const mockIncidents: Record<string, Incident> = {
  A: incidentA,
  B: incidentB,
  E: incidentE,
  F: incidentF,
  G: incidentG,
  H: incidentH,
}

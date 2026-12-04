// In-browser mock backend. Used only when the real API is unreachable or VITE_USE_MOCKS=true.
// It answers the same paths and error shapes as MASTER_PLAN §4.5 so pages behave identically.
// Recompute on config change follows MASTER_PLAN §5.1 from the stored raw counts (no re-ingest).
import type { ApiErrorBody, Incident, LadderTier, ReplayRequest, Service, SloConfig } from '@/api/types'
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
}

/** Request rate comes from the fixture context (statement: steady 100 rps), not from slo.yaml. */
const FIXTURE_RPS = 100

// Persist mock state across reloads (sessionStorage) so the mock behaves like a stored backend.
const STORE_KEY = 'chabagan.mock.v2'
interface Persisted {
  config: SloConfig
  injected: string[]
  replaySeq: number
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
const injected: string[] = persisted?.injected ?? []
function save() {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify({ config: state.config, injected, replaySeq: state.replaySeq } satisfies Persisted))
  } catch {
    /* storage unavailable: state stays in memory */
  }
}

const state = {
  config: structuredClone(persisted?.config ?? DEFAULT_CONFIG),
  seq: 0,
  replaySeq: persisted?.replaySeq ?? 0,
  /** stored incidents keep the original fixture view; the served view is recomputed. */
  incidents: new Map<string, Incident>(),
  autonomy: 'L1',
  killSwitch: false,
}

function addIncident(template: Incident): Incident {
  state.seq += 1
  const inc = structuredClone(template)
  inc.id = `INC-${String(state.seq).padStart(4, '0')}`
  state.incidents.set(inc.id, inc)
  return inc
}

// Pre-load the four mock scenarios so every page has data in mock mode.
for (const key of ['A', 'B', 'F', 'G', ...injected]) addIncident(mockIncidents[key])

const err = (status: number, error: string, message: string, detail?: unknown): MockResult => ({
  status,
  json: { error, message, detail } satisfies ApiErrorBody,
})

function seconds(w: string): number {
  const m = /^(\d+)([smhd])$/.exec(w)
  if (!m) return NaN
  return Number(m[1]) * { s: 1, m: 60, h: 3600, d: 86400 }[m[2] as 's' | 'm' | 'h' | 'd']
}

/** §5.1 recompute: burn = rate / (1 - objective); ladder by reading; budget from window. */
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

const fmtBurn = (v: number | null) => (v == null ? '—' : `${Number(v.toFixed(1))}x`)

const delay = () => new Promise((r) => setTimeout(r, 120))

export async function mockFetch(method: string, rawPath: string, body?: unknown): Promise<MockResult> {
  await delay()
  const path = rawPath.split('?')[0]
  const seg = path.split('/').filter(Boolean).map(decodeURIComponent)

  if (method === 'GET' && path === '/healthz') return { status: 200, json: { status: 'ok', mode: 'mock' } }
  if (method === 'GET' && path === '/services') return { status: 200, json: SERVICES }
  if (method === 'GET' && path === '/alerts') return { status: 200, json: [] }

  if (path === '/config/slo') {
    if (method === 'GET') return { status: 200, json: state.config }
    if (method === 'PUT') {
      const next = body as SloConfig
      const o = next?.defaults?.objective
      if (typeof o !== 'number' || o <= 0 || o >= 1)
        return err(422, 'VALIDATION_ERROR', 'defaults.objective must be a number between 0 and 1', { field: 'defaults.objective' })
      state.config = structuredClone(next)
      save()
      return { status: 200, json: state.config }
    }
  }

  if (method === 'GET' && path === '/incidents') {
    return { status: 200, json: [...state.incidents.values()].map(recompute).reverse() }
  }
  if (seg[0] === 'incidents' && seg.length === 2 && method === 'GET') {
    const inc = state.incidents.get(seg[1])
    if (!inc) return err(404, 'UNKNOWN_REFERENCE', `incident ${seg[1]} not found`, { incident_id: seg[1] })
    return { status: 200, json: recompute(inc) }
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
    injected.push(req.scenario)
    state.replaySeq += 1
    save()
    return { status: 201, json: { replay_id: `RPL-${String(state.replaySeq).padStart(4, '0')}`, incident_ids: [inc.id] } }
  }

  if (method === 'POST' && path === '/autonomy') {
    state.autonomy = (body as { level: string }).level
    return { status: 200, json: { level: state.autonomy } }
  }
  if (method === 'POST' && path === '/kill-switch') {
    state.killSwitch = (body as { on: boolean }).on
    return { status: 200, json: { on: state.killSwitch } }
  }

  return err(404, 'UNKNOWN_REFERENCE', `no mock for ${method} ${path}`)
}

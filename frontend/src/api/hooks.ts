import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, request } from './client'
import type {
  ActionRequest,
  AiBlock,
  ActionResult,
  ApprovalRequest,
  AttributionDecisionRequest,
  ClosureRequest,
  HistoryEvent,
  AgentConfig,
  PlatformStatus,
  Readiness,
  Revision,
  Incident,
  IncidentListItem,
  ReplayRequest,
  ReplayResponse,
  Service,
  SloConfig,
  PlanEditRequest,
  TakeoverRequest,
  TrajectoryStep,
} from './types'

export const qk = {
  incidents: ['incidents'] as const,
  incident: (id: string) => ['incidents', id] as const,
  services: ['services'] as const,
  sloConfig: ['config', 'slo'] as const,
  health: ['healthz'] as const,
  history: (entityId: string) => ['history', entityId] as const,
}

/** GET /incidents may return an array or {items: [...]}. Accept both, keep field names. */
function unwrapList<T>(data: unknown): T[] {
  if (Array.isArray(data)) return data as T[]
  if (data && typeof data === 'object' && Array.isArray((data as { items?: unknown }).items))
    return (data as { items: T[] }).items
  return []
}

/**
 * GET /incidents returns summaries (no indicator). Overview needs SLI, burn and service per incident,
 * so summaries without an indicator are hydrated from GET /incidents/{id} (first 25).
 */
export function useIncidents() {
  return useQuery({
    queryKey: qk.incidents,
    queryFn: async () => {
      const list = unwrapList<IncidentListItem>(await api.get('/incidents'))
      if (list.every((i) => i.indicator)) return list
      return Promise.all(
        list.map((i, n) =>
          i.indicator || n >= 25
            ? i
            : api.get<Incident>(`/incidents/${encodeURIComponent(i.id)}`).then(
                (full) => ({ ...i, ...full }) as IncidentListItem,
                () => i,
              ),
        ),
      )
    },
  })
}

export function useIncident(id: string | undefined) {
  return useQuery({
    queryKey: qk.incident(id ?? ''),
    queryFn: () => api.get<Incident>(`/incidents/${encodeURIComponent(id!)}`),
    enabled: !!id,
    refetchInterval: 2000,
  })
}

export function useServices() {
  return useQuery({
    queryKey: qk.services,
    queryFn: async () => unwrapList<Service>(await api.get('/services')),
    refetchInterval: 30000,
  })
}

export function useHealth() {
  return useQuery({
    queryKey: qk.health,
    queryFn: () => api.get<{ status?: string }>('/healthz'),
    refetchInterval: 5000,
  })
}

export function useRevisions(object?: string) {
  return useQuery({
    queryKey: ['revisions', object ?? ''],
    queryFn: async () => unwrapList<Revision>(await api.get(`/revisions${object ? `?object=${encodeURIComponent(object)}` : ''}`)),
    refetchInterval: 30000,
  })
}

export function useAgentConfig() {
  return useQuery({ queryKey: ['config', 'agent'], queryFn: () => api.get<AgentConfig>('/config/agent'), refetchInterval: 10000 })
}

/** /readyz answers 503 when the store, worker or a breaker is not ready; treat any error as not ready. */
export function useReadiness() {
  return useQuery({
    queryKey: ['readyz'],
    queryFn: async (): Promise<Readiness> => {
      try {
        return await api.get<Readiness>('/readyz')
      } catch (e) {
        return { status: 'not_ready', error: e instanceof Error ? e.message : String(e) }
      }
    },
    refetchInterval: 5000,
  })
}

export function usePlatformStatus() {
  return useQuery({ queryKey: ['platform', 'status'], queryFn: () => api.get<PlatformStatus>('/platform/status'), refetchInterval: 5000, retry: false })
}

/** True when the configured reasoning adapter is not the one answering (LLM breaker open → rules). */
/**
 * Fallback = an LLM is configured but rules are answering (active starts with "rules", or the breaker is open).
 * active can carry the model name ("llm (gemini-3.5-flash)"), so compare the source, not the whole string.
 */
export function isReasoningFallback(r?: PlatformStatus['reasoning']) {
  if (!r?.configured || !r.active) return false
  const src = (s: string) => s.trim().split(/[\s(]/)[0].toLowerCase()
  return src(r.configured) !== src(r.active) || r.breaker === 'open'
}

export function useReasoningFallback() {
  const st = usePlatformStatus()
  const r = st.data?.reasoning
  return { fallback: isReasoningFallback(r), configured: r?.configured, active: r?.active, breaker: r?.breaker }
}

export function useSloConfig() {
  return useQuery({ queryKey: qk.sloConfig, queryFn: () => api.get<SloConfig>('/config/slo'), refetchInterval: false })
}

export function usePutSloConfig() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (cfg: SloConfig) => api.put<unknown>('/config/slo', cfg),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.sloConfig })
      qc.invalidateQueries({ queryKey: qk.incidents })
    },
  })
}

export function useReplay() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (req: ReplayRequest) => api.post<ReplayResponse>('/replays', req),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.incidents }),
  })
}

/** An autonomy or kill-switch change can hold or release actions on every open incident. */
function refreshAfterAutonomy(qc: ReturnType<typeof useQueryClient>) {
  for (const key of [['config', 'agent'], ['incidents'], ['history'], ['trajectory']]) qc.invalidateQueries({ queryKey: key })
}

export function useAutonomy() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (level: string) => api.post('/autonomy', { level }), onSuccess: () => refreshAfterAutonomy(qc) })
}

export function useKillSwitch() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (on: boolean) => api.post('/kill-switch', { on }), onSuccess: () => refreshAfterAutonomy(qc) })
}

/** The pipeline's own identities. Events by them are machine events, whatever role they carry. */
const SYSTEM_ACTORS = new Set(['cha-bagan-ops', 'worker', 'system'])
const AGENT_ACTORS = new Set(['sardar', 'agent', 'auto-agent'])

/**
 * Normalise one audit event. The API stores `{seq, stream_id, type, payload, actor, role, ts}`;
 * the UI reads reason / before / after from the payload when they are not top-level.
 */
export function toEvent(raw: unknown, i: number): HistoryEvent {
  const r = (raw ?? {}) as Record<string, unknown>
  const p = (r.payload && typeof r.payload === 'object' ? r.payload : {}) as Record<string, unknown>
  const actor = (r.actor as string | undefined) ?? undefined
  const role = (r.role as string | undefined) ?? undefined
  const actorType =
    (r.actor_type as string | undefined) ??
    (role === 'agent' || (actor && AGENT_ACTORS.has(actor)) ? 'agent' : role === 'guard' || role === 'system' || (actor && SYSTEM_ACTORS.has(actor)) ? 'system' : actor ? 'human' : undefined)
  const pick = (...keys: string[]) => keys.map((k) => r[k] ?? p[k]).find((v) => v !== undefined && v !== null)
  const reason = pick('reason', 'message', 'title', 'rationale')
  return {
    ...(r as Partial<HistoryEvent>),
    seq: (r.seq as number | undefined) ?? i + 1,
    ts: String(r.ts ?? r.at ?? r.timestamp ?? ''),
    type: String(r.type ?? r.event ?? r.kind ?? 'event'),
    entity_id: (r.entity_id ?? r.stream_id) as string | undefined,
    actor,
    role,
    actor_type: actorType,
    reason: reason == null ? undefined : String(reason),
    before: pick('before', 'from'),
    after: pick('after', 'to', 'level', 'status'),
    detail: r.detail ?? (Object.keys(p).length ? p : undefined),
  }
}

/** GET /history/{id}, normalised. Shared by useHistory and the Learn page (same query key, same shape). */
export async function fetchHistory(entityId: string) {
  return unwrapList<unknown>(await api.get(`/history/${encodeURIComponent(entityId)}`)).map(toEvent)
}

export function useHistory(entityId: string | undefined, opts?: { refetchInterval?: number }) {
  return useQuery({
    queryKey: qk.history(entityId ?? ''),
    queryFn: () => fetchHistory(entityId!),
    enabled: !!entityId,
    refetchInterval: opts?.refetchInterval ?? 2000,
  })
}

/** Every incident command refreshes the incident, its history and the list. No optimistic UI (FRONTEND_DESIGN §8). */
function useIncidentCommand<TReq, TRes>(incidentId: string, path: string | ((body: TReq) => string)) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: TReq) => api.post<TRes>(`/incidents/${encodeURIComponent(incidentId)}${typeof path === 'string' ? path : path(body)}`, body),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.incident(incidentId) })
      qc.invalidateQueries({ queryKey: qk.history(incidentId) })
      qc.invalidateQueries({ queryKey: ['trajectory', incidentId] })
      qc.invalidateQueries({ queryKey: qk.incidents, exact: true })
    },
  })
}

export const useAttributionDecision = (id: string) => useIncidentCommand<AttributionDecisionRequest, unknown>(id, '/attribution')
export const useApproval = (id: string) => useIncidentCommand<ApprovalRequest, unknown>(id, '/approvals')
export const useExecuteAction = (id: string) => useIncidentCommand<ActionRequest, ActionResult>(id, '/actions')
export const useVerify = (id: string) => useIncidentCommand<{ actor: string }, unknown>(id, '/verification')
export const useClose = (id: string) => useIncidentCommand<ClosureRequest, unknown>(id, '/closure')
export const usePlanEdit = (id: string) =>
  useIncidentCommand<PlanEditRequest & { plan_id: string }, unknown>(id, (b) => `/plans/${encodeURIComponent(b.plan_id)}/edit`)
export const useResume = (id: string) => useIncidentCommand<{ actor: string; role: string; rationale: string }, unknown>(id, '/resume')
/** POST /incidents/{id}/explain with no body: run the AI step again; returns the ai block. */
export function useExplain(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => request<AiBlock>('POST', `/incidents/${encodeURIComponent(id)}/explain`),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.incident(id) })
      qc.invalidateQueries({ queryKey: qk.history(id) })
      qc.invalidateQueries({ queryKey: ['platform', 'status'] })
    },
  })
}
export const useRunAgent = (id: string) =>
  useIncidentCommand<{ adapter: string; actor: string; role: string }, { run_id?: string; status?: string }>(id, '/agent/run')
export const useTakeover = (id: string) => useIncidentCommand<TakeoverRequest, unknown>(id, '/agent/takeover')

/** GET /incidents/{id}/trajectory. A 404 NOT_IMPLEMENTED (endpoint not on the backend yet) is not retried. */
export function useTrajectory(id: string | undefined) {
  return useQuery({
    queryKey: ['trajectory', id ?? ''],
    queryFn: async () => unwrapList<TrajectoryStep>(await api.get(`/incidents/${encodeURIComponent(id!)}/trajectory`)),
    enabled: !!id,
    retry: false,
    refetchInterval: (q) => (q.state.error ? false : 1500),
  })
}

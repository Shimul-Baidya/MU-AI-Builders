import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import type {
  ActionRequest,
  ActionResult,
  ApprovalRequest,
  AttributionDecisionRequest,
  ClosureRequest,
  HistoryEvent,
  Incident,
  IncidentListItem,
  ReplayRequest,
  ReplayResponse,
  Service,
  SloConfig,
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

export function useIncidents() {
  return useQuery({
    queryKey: qk.incidents,
    queryFn: async () => unwrapList<IncidentListItem>(await api.get('/incidents')),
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

export function useAutonomy() {
  return useMutation({ mutationFn: (level: string) => api.post('/autonomy', { level }) })
}

export function useKillSwitch() {
  return useMutation({ mutationFn: (on: boolean) => api.post('/kill-switch', { on }) })
}

/** Normalise one audit event; tolerate `event`/`at` spellings until docs/API.md fixes the names. */
function toEvent(raw: unknown, i: number): HistoryEvent {
  const r = (raw ?? {}) as Record<string, unknown>
  return {
    ...(r as Partial<HistoryEvent>),
    seq: (r.seq as number | undefined) ?? i + 1,
    ts: String(r.ts ?? r.at ?? r.timestamp ?? ''),
    type: String(r.type ?? r.event ?? r.kind ?? 'event'),
  }
}

export function useHistory(entityId: string | undefined, opts?: { refetchInterval?: number }) {
  return useQuery({
    queryKey: qk.history(entityId ?? ''),
    queryFn: async () => unwrapList<unknown>(await api.get(`/history/${encodeURIComponent(entityId!)}`)).map(toEvent),
    enabled: !!entityId,
    refetchInterval: opts?.refetchInterval ?? 2000,
  })
}

/** Every incident command refreshes the incident, its history and the list. No optimistic UI (FRONTEND_DESIGN §8). */
function useIncidentCommand<TReq, TRes>(incidentId: string, path: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: TReq) => api.post<TRes>(`/incidents/${encodeURIComponent(incidentId)}${path}`, body),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.incident(incidentId) })
      qc.invalidateQueries({ queryKey: qk.history(incidentId) })
      qc.invalidateQueries({ queryKey: qk.incidents, exact: true })
    },
  })
}

export const useAttributionDecision = (id: string) => useIncidentCommand<AttributionDecisionRequest, unknown>(id, '/attribution')
export const useApproval = (id: string) => useIncidentCommand<ApprovalRequest, unknown>(id, '/approvals')
export const useExecuteAction = (id: string) => useIncidentCommand<ActionRequest, ActionResult>(id, '/actions')
export const useVerify = (id: string) => useIncidentCommand<{ actor: string }, unknown>(id, '/verification')
export const useClose = (id: string) => useIncidentCommand<ClosureRequest, unknown>(id, '/closure')

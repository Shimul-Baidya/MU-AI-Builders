import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import type { Incident, IncidentListItem, ReplayRequest, ReplayResponse, Service, SloConfig } from './types'

export const qk = {
  incidents: ['incidents'] as const,
  incident: (id: string) => ['incidents', id] as const,
  services: ['services'] as const,
  sloConfig: ['config', 'slo'] as const,
  health: ['healthz'] as const,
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

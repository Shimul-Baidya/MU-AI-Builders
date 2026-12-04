import type { Incident, IncidentListItem, Service } from '@/api/types'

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

/** The action awaiting a human decision (first HELD/PROPOSED), else the first action. */
export function nextAction(inc: Incident) {
  const actions = inc.plan?.actions ?? []
  return actions.find((a) => a.state === 'HELD' || a.state === 'PROPOSED') ?? actions[0]
}

export function tier1(i: IncidentListItem) {
  return i.indicator?.ladder.find((t) => t.tier === 1)
}

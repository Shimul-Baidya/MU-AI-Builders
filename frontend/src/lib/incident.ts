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

/** The action the operator acts on next: approved (to execute), then held/proposed, then the last executed. */
export function nextAction(inc: Incident) {
  const actions = inc.plan?.actions ?? []
  return (
    actions.find((a) => a.state === 'APPROVED') ??
    actions.find((a) => (a.state === 'HELD' || a.state === 'PROPOSED') && !a.safety.some((g) => g.result === 'REFUSE')) ??
    actions.find((a) => a.state === 'EXECUTED') ??
    actions[0]
  )
}

export const isRecovered = (inc: Incident) => inc.verification.cause_removed === true && inc.verification.symptom_resolved === true

/** The single primary action on the incident screen (FRONTEND_DESIGN §2.3: one primary per screen). */
export type PrimaryStep = { kind: 'approve' | 'execute'; actionId: string } | { kind: 'verify' } | { kind: 'close' } | null

export function primaryStep(inc: Incident): PrimaryStep {
  if (inc.status === 'RESOLVED') return null
  if (isRecovered(inc)) return { kind: 'close' }
  if (inc.status === 'VERIFYING' && inc.verification.symptom_resolved == null) return { kind: 'verify' }
  const a = nextAction(inc)
  if (!a) return null
  if (a.state === 'APPROVED') return { kind: 'execute', actionId: a.id }
  if ((a.state === 'HELD' || a.state === 'PROPOSED') && !a.safety.some((g) => g.result === 'REFUSE')) {
    const holds = a.safety.some((g) => g.result === 'HOLD')
    return { kind: holds ? 'approve' : 'execute', actionId: a.id }
  }
  return null
}

export function tier1(i: IncidentListItem) {
  return i.indicator?.ladder.find((t) => t.tier === 1)
}

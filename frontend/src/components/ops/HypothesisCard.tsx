import { Check, X } from 'lucide-react'
import type { Candidate } from '@/api/types'
import { cn } from '@/lib/utils'
import { EvidenceChip } from './EvidenceDrawer'
import { ObjectRef } from './refs'
import { StatusChip } from './StatusChip'

const CHECKS: [keyof Candidate['checks'], string][] = [
  ['mechanism', 'mechanism'],
  ['direction', 'direction'],
  ['before_onset', 'before onset'],
  ['binding', 'binding'],
]

export function HypothesisCard({ rank, candidate, reason }: { rank: number; candidate: Candidate; reason?: string }) {
  const chosen = candidate.verdict === 'chosen'
  return (
    <div className={cn('grid grid-cols-[24px_1fr_auto] gap-x-2 gap-y-1 py-2 border-t border-line first:border-t-0')}>
      <span className="font-mono text-muted tnum">{rank}</span>
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2">
          <ObjectRef value={candidate.object} />
          <span className="font-mono text-[12px] text-muted break-all">{candidate.field}</span>
          <span className="font-mono text-[12px] tnum">
            {candidate.old} → {candidate.new}
          </span>
          {candidate.change.sha && <span className="font-mono text-[12px] text-muted">{candidate.change.sha}</span>}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex h-5 items-center rounded-sm border border-line px-1.5 font-mono text-[11px] text-muted">
            {candidate.mechanism}
          </span>
          {CHECKS.map(([k, label]) => {
            const ok = candidate.checks[k]
            return (
              <span key={k} className={cn('inline-flex items-center gap-0.5 type-sm', ok ? 'text-ok' : 'text-crit')}>
                {ok ? <Check className="size-3" /> : <X className="size-3" />}
                {label}
              </span>
            )
          })}
        </div>
        {candidate.evidence.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {candidate.evidence.map((id) => (
              <EvidenceChip key={id} id={id} />
            ))}
          </div>
        )}
        {!chosen && reason && <p className="type-sm text-muted">{reason}</p>}
      </div>
      <div>
        {chosen ? (
          <StatusChip tone="ok">chosen</StatusChip>
        ) : (
          <StatusChip tone="neutral">{candidate.verdict.replace(/_/g, ' ')}</StatusChip>
        )}
      </div>
    </div>
  )
}

/** Ruled-out entry with no matching candidate record (e.g. "ledger-service down"). */
export function RuledOutRow({ rank, what, why }: { rank: number; what: string; why: string }) {
  return (
    <div className="grid grid-cols-[24px_1fr_auto] gap-x-2 py-2 border-t border-line first:border-t-0">
      <span className="font-mono text-muted tnum">{rank}</span>
      <div className="min-w-0">
        <div className="font-mono text-[12px] break-all">{what}</div>
        <p className="type-sm text-muted">{why}</p>
      </div>
      <StatusChip tone="neutral">ruled out</StatusChip>
    </div>
  )
}

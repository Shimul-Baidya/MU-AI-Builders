import type { SafetyResult } from '@/api/types'
import { cn } from '@/lib/utils'
import { StatusChip, type Tone } from './StatusChip'

/** Fixed order from MASTER_PLAN §5.6. */
export const GUARD_ORDER = [
  ['HumanRecencyGuard', 'Human recency'],
  ['EmergencyGuard', 'Emergency'],
  ['SelfHealOwnershipGuard', 'Self-heal owner'],
  ['SyncWindowGuard', 'Sync window'],
  ['IdempotencyGuard', 'Idempotency'],
  ['BlastRadiusGuard', 'Blast radius'],
  ['AutonomyGuard', 'Autonomy'],
  ['ApprovalGuard', 'Approval'],
] as const

const resultTone = (r: string | undefined): Tone =>
  r === 'PASS' ? 'ok' : r === 'HOLD' ? 'human' : r === 'REFUSE' ? 'crit' : 'neutral'

export function GuardChain({ safety, compact }: { safety: SafetyResult[]; compact?: boolean }) {
  const byName = new Map(safety.map((s) => [s.guard, s]))
  const firstStop = GUARD_ORDER.map(([g]) => byName.get(g)).find((s) => s && s.result !== 'PASS')
  // Guards not in the fixed list (added later) still render, after the known ones.
  const extra = safety.filter((s) => !GUARD_ORDER.some(([g]) => g === s.guard))
  return (
    <div>
      <div className="flex flex-wrap gap-1">
        {GUARD_ORDER.map(([g, label]) => {
          const s = byName.get(g)
          return (
            <StatusChip key={g} tone={resultTone(s?.result)} title={s ? `${g} · ${s.result} · ${s.reason}` : `${g} · not evaluated`} className={cn(compact && 'px-1')}>
              {compact ? (s?.result ?? 'n/a') : `${label} ${s?.result ?? 'n/a'}`}
            </StatusChip>
          )
        })}
        {extra.map((s) => (
          <StatusChip key={s.guard} tone={resultTone(s.result)} title={s.reason}>
            {s.guard} {s.result}
          </StatusChip>
        ))}
      </div>
      {firstStop && (
        <p className={cn('mt-1.5 type-sm', firstStop.result === 'REFUSE' ? 'text-crit' : 'text-human')}>
          <span className="font-mono">{firstStop.guard}</span> · {firstStop.result} · {firstStop.reason}
        </p>
      )}
    </div>
  )
}

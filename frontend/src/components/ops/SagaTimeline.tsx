import { Undo2 } from 'lucide-react'
import type { SagaStep } from '@/api/types'
import { bstTime } from '@/lib/format'
import { cn } from '@/lib/utils'

const dot: Record<string, string> = {
  done: 'bg-ok border-ok',
  failed: 'bg-crit border-crit',
  pending: 'bg-transparent border-line-strong',
  running: 'bg-warn border-warn',
  compensated: 'bg-crit border-crit',
}

/** Remediation Saga: Open PR → CI → Approval → Merge → Sync confirmed → Verify; compensations indented in crit. */
export function SagaTimeline({ steps }: { steps: SagaStep[] }) {
  return (
    <ol className="relative">
      {steps.map((s, i) => {
        const compensation = /compensat|undo|revert_back/.test(s.step) || s.state === 'compensated'
        return (
          <li key={`${s.step}-${i}`} className={cn('relative flex items-start gap-2 pb-2 last:pb-0', compensation && 'pl-5')}>
            {i < steps.length - 1 && <span className="absolute left-[4px] top-3 bottom-0 w-px bg-line" aria-hidden />}
            <span className={cn('mt-1 size-[9px] shrink-0 rounded-full border', dot[s.state] ?? dot.pending)} aria-hidden />
            <div className="min-w-0 flex-1 flex items-baseline gap-2 flex-wrap">
              {compensation && <Undo2 className="size-3 text-crit" />}
              <span className={cn('font-mono text-[12px]', compensation ? 'text-crit' : 'text-fg')}>{s.step}</span>
              <span className={cn('type-sm', s.state === 'failed' ? 'text-crit' : s.state === 'done' ? 'text-ok' : 'text-muted')}>{s.state}</span>
              {s.ref && <span className="font-mono text-[11px] text-muted">{s.ref}</span>}
              {s.ts && <span className="ml-auto font-mono text-[11px] text-faint">{bstTime(s.ts)}</span>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

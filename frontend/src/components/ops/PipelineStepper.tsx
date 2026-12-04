import { Check, Circle, CircleDot, OctagonX } from 'lucide-react'
import type { PipelineStage } from '@/api/types'
import { cn } from '@/lib/utils'

const STYLE: Record<string, { icon: typeof Check; cls: string; label: string }> = {
  done: { icon: Check, cls: 'text-ok border-ok/50', label: 'done' },
  current: { icon: CircleDot, cls: 'text-human border-human', label: 'in progress' },
  stopped: { icon: OctagonX, cls: 'text-warn border-warn', label: 'chain ended here' },
  pending: { icon: Circle, cls: 'text-faint border-line', label: 'not reached' },
}

/** Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn; a stage that ended the chain says why. */
export function PipelineStepper({ stages }: { stages: PipelineStage[] }) {
  return (
    <ol className="grid grid-cols-8 gap-1" aria-label="Pipeline stages">
      {stages.map((s, i) => {
        const st = STYLE[s.state] ?? STYLE.pending
        const Icon = st.icon
        return (
          <li key={s.stage} className={cn('rounded border bg-panel px-2 py-1.5 min-w-0', st.cls)} title={`${s.stage} · ${st.label}${s.reason ? ` · ${s.reason}` : ''}`}>
            <div className="flex items-center gap-1">
              <span className="font-mono text-[10px] text-faint">{String(i + 1).padStart(2, '0')}</span>
              <Icon className="size-3.5 shrink-0" />
              <span className="text-[12px] font-semibold text-fg truncate">{s.stage}</span>
            </div>
            <div className={cn('type-sm truncate', s.state === 'pending' ? 'text-faint' : 'text-muted')}>{s.reason ?? st.label}</div>
          </li>
        )
      })}
    </ol>
  )
}

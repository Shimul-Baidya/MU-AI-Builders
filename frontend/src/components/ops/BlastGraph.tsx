import { ArrowRight } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface BlastNode {
  name: string
  role: 'entry' | 'affected' | 'cause' | 'victim'
  note?: string
}

const ROLE: Record<BlastNode['role'], { cls: string; tag: string }> = {
  entry: { cls: 'border-line-strong text-muted', tag: 'users' },
  affected: { cls: 'border-crit/70 text-fg', tag: 'user-visible errors' },
  victim: { cls: 'border-crit text-fg', tag: 'failing · victim' },
  cause: { cls: 'border-warn text-fg border-dashed', tag: 'cause' },
}

/** Request path from users through the affected services to the attributed cause (left → right). */
export function BlastGraph({ nodes }: { nodes: BlastNode[] }) {
  return (
    <div className="flex items-stretch gap-1.5 overflow-x-auto pb-1" role="list" aria-label="Blast radius path">
      {nodes.map((n, i) => (
        <div key={`${n.name}-${i}`} className="flex items-center gap-1.5 shrink-0" role="listitem">
          {i > 0 && <ArrowRight className="size-4 text-faint shrink-0" aria-hidden />}
          <div className={cn('rounded border bg-raised px-2 py-1 min-w-[120px]', ROLE[n.role].cls)}>
            <div className="font-mono text-[12px] leading-4">{n.name}</div>
            <div className={cn('type-sm', n.role === 'cause' ? 'text-warn' : n.role === 'entry' ? 'text-faint' : 'text-crit')}>{n.note ?? ROLE[n.role].tag}</div>
          </div>
        </div>
      ))}
    </div>
  )
}

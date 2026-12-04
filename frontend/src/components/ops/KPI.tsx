import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface KPIProps {
  label: string
  value: ReactNode
  sub?: ReactNode
  tone?: 'crit' | 'warn' | 'ok' | 'human' | 'default'
  className?: string
}

const toneCls = { crit: 'text-crit', warn: 'text-warn', ok: 'text-ok', human: 'text-human', default: 'text-fg' }

/** eyebrow label, kpi value, muted sub line. No sparkline without real data. */
export function KPI({ label, value, sub, tone = 'default', className }: KPIProps) {
  return (
    <div className={cn('px-3 py-2.5 min-w-0', className)}>
      <div className="eyebrow truncate">{label}</div>
      <div className={cn('type-kpi mt-1 truncate', toneCls[tone])}>{value}</div>
      {sub && <div className="type-sm text-muted mt-1 truncate">{sub}</div>}
    </div>
  )
}

/** Horizontal KPI strip inside one bordered container with 1px dividers. */
export function KPIStrip({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn('bg-panel border border-line rounded grid divide-x divide-line', className)}>{children}</div>
  )
}

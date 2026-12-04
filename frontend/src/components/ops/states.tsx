import { Inbox, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { ApiError } from '@/api/client'
import { cn } from '@/lib/utils'

export function EmptyState({ icon: Icon = Inbox, children, action }: { icon?: LucideIcon; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-8 text-center text-muted">
      <Icon className="size-5 stroke-[1.75] text-faint" aria-hidden />
      <p>{children}</p>
      {action}
    </div>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('rounded-sm bg-raised animate-pulse', className)} />
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-6 w-full" />
      ))}
    </div>
  )
}

/** Inline error panel body: API error code (mono) + message + detail. */
export function ErrorState({ error }: { error: unknown }) {
  const e = error instanceof ApiError ? error : null
  return (
    <div className="rounded border border-crit/50 bg-crit/12 px-3 py-2 type-sm">
      <span className="font-mono font-semibold text-crit">{e?.code ?? 'ERROR'}</span>
      <span className="text-fg"> · {e?.message ?? (error instanceof Error ? error.message : String(error))}</span>
      {e?.detail != null && <pre className="mt-1 font-mono text-[11px] text-muted whitespace-pre-wrap">{JSON.stringify(e.detail)}</pre>}
    </div>
  )
}

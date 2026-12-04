import { CircleCheck, Info, OctagonX } from 'lucide-react'
import { toast } from 'sonner'
import { ApiError } from '@/api/client'

function detailText(detail: unknown): string | null {
  if (detail == null) return null
  if (typeof detail === 'string') return detail
  if (typeof detail === 'object')
    return Object.entries(detail as Record<string, unknown>)
      .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
      .join(' · ')
  return String(detail)
}

/** ErrorToast: `error` code in mono + message + detail (FRONTEND_DESIGN §5). */
export function toastError(err: unknown) {
  const e = err instanceof ApiError ? err : null
  const code = e?.code ?? 'ERROR'
  const msg = e?.message ?? (err instanceof Error ? err.message : String(err))
  const detail = detailText(e?.detail)
  toast.custom(() => (
    <div className="flex gap-2 items-start">
      <OctagonX className="size-4 text-crit mt-0.5 shrink-0" />
      <div className="min-w-0">
        <div className="font-mono text-[12px] font-semibold text-crit">{code}</div>
        <div className="text-fg">{msg}</div>
        {detail && <div className="type-sm text-muted mt-0.5 break-words">{detail}</div>}
      </div>
    </div>
  ), { duration: 8000 })
}

export function toastOk(title: string, sub?: string) {
  toast.custom(() => (
    <div className="flex gap-2 items-start">
      <CircleCheck className="size-4 text-ok mt-0.5 shrink-0" />
      <div className="min-w-0">
        <div className="text-fg">{title}</div>
        {sub && <div className="type-sm text-muted font-mono">{sub}</div>}
      </div>
    </div>
  ))
}

export function toastInfo(title: string, sub?: string) {
  toast.custom(() => (
    <div className="flex gap-2 items-start">
      <Info className="size-4 text-neutral mt-0.5 shrink-0" />
      <div className="min-w-0">
        <div className="font-mono text-[12px] text-fg">{title}</div>
        {sub && <div className="type-sm text-muted">{sub}</div>}
      </div>
    </div>
  ))
}

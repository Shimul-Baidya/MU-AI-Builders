import { Check, Minus, OctagonX, PauseCircle, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export type Tone = 'crit' | 'warn' | 'human' | 'ok' | 'neutral'

const toneClass: Record<Tone, string> = {
  crit: 'text-crit border-crit bg-crit/12',
  warn: 'text-warn border-warn bg-warn/12',
  human: 'text-human border-human bg-human/12',
  ok: 'text-ok border-ok bg-ok/12',
  neutral: 'text-neutral border-neutral bg-neutral/12',
}
export const toneText: Record<Tone, string> = {
  crit: 'text-crit',
  warn: 'text-warn',
  human: 'text-human',
  ok: 'text-ok',
  neutral: 'text-neutral',
}
const toneIcon: Record<Tone, LucideIcon> = {
  crit: OctagonX,
  warn: TriangleAlert,
  human: PauseCircle,
  ok: Check,
  neutral: Minus,
}

interface StatusChipProps {
  tone: Tone
  children: ReactNode
  icon?: LucideIcon | null
  title?: string
  dashed?: boolean
  className?: string
}

/** Status = text + icon + colour (FRONTEND_DESIGN §1.4). */
export function StatusChip({ tone, children, icon, title, dashed, className }: StatusChipProps) {
  const Icon = icon === null ? null : (icon ?? toneIcon[tone])
  return (
    <span
      title={title}
      className={cn(
        'inline-flex h-5 items-center gap-1 rounded-sm border px-1.5 text-[11px] font-semibold uppercase leading-none whitespace-nowrap',
        toneClass[tone],
        dashed && 'border-dashed',
        className,
      )}
    >
      {Icon && <Icon className="size-3 stroke-[2]" aria-hidden />}
      {children}
    </span>
  )
}

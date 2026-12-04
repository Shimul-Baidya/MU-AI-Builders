import type { LifecycleStatus as LS, Severity, TierState } from '@/api/types'
import { StatusChip, type Tone } from './StatusChip'
import { cn } from '@/lib/utils'

/** SEV-1 crit, SEV-2 warn, SEV-3 neutral, UNATTRIBUTED neutral dashed. Hover = reason. */
export function SevBadge({ severity }: { severity: Severity }) {
  const tone: Tone = severity.level === 'SEV-1' ? 'crit' : severity.level === 'SEV-2' ? 'warn' : 'neutral'
  return (
    <StatusChip tone={tone} dashed={severity.level === 'UNATTRIBUTED'} title={severity.reason} icon={null}>
      {severity.level}
    </StatusChip>
  )
}

const lifecycleTone = (s: string): Tone =>
  s === 'AWAITING_APPROVAL' || s === 'NEEDS_REVIEW'
    ? 'human'
    : s === 'ESCALATED'
      ? 'crit'
      : s === 'RESOLVED'
        ? 'ok'
        : 'neutral'

const toneTextBorder: Record<Tone, string> = {
  crit: 'text-crit border-crit/60',
  warn: 'text-warn border-warn/60',
  human: 'text-human border-human/60',
  ok: 'text-ok border-ok/60',
  neutral: 'text-muted border-line-strong',
}

/** One of the 10 §9 statuses, mono, semantic colour. */
export function LifecycleStatus({ status }: { status: LS | string }) {
  return (
    <span
      className={cn(
        'inline-flex h-5 items-center rounded-sm border px-1.5 font-mono text-[11px] font-semibold leading-none',
        toneTextBorder[lifecycleTone(status)],
      )}
    >
      {status}
    </span>
  )
}

export function tierTone(state: TierState): Tone {
  switch (state) {
    case 'FIRING':
      return 'crit'
    case 'PROJECTED':
      return 'warn'
    case 'NOT_FIRING':
      return 'ok'
    default:
      return 'neutral'
  }
}

export function tierLabel(state: TierState): string {
  switch (state) {
    case 'FIRING':
      return 'FIRING'
    case 'NOT_FIRING':
      return 'not firing'
    case 'INSUFFICIENT_DATA':
      return 'insufficient data'
    case 'PROJECTED':
      return 'projected'
    default:
      return String(state).replace(/_/g, ' ').toLowerCase()
  }
}

export function TierChip({ state, title }: { state: TierState; title?: string }) {
  return (
    <StatusChip tone={tierTone(state)} title={title}>
      {tierLabel(state)}
    </StatusChip>
  )
}

/** Small mono tag marking agent-produced content (FRONTEND_DESIGN §1.5). */
export function SardarTag({ adapter }: { adapter?: string }) {
  return (
    <span className="font-mono text-[10px] font-semibold tracking-[0.08em] text-agent" title={adapter ? `adapter: ${adapter}` : undefined}>
      SARDAR{adapter ? ` · ${adapter}` : ''}
    </span>
  )
}

export function ReadingBadge({ reading }: { reading: string }) {
  return (
    <span className="inline-flex h-5 items-center rounded-sm border border-line-strong px-1.5 font-mono text-[11px] text-muted">
      reading: {reading}
    </span>
  )
}

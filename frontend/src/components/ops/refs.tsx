import { Check, Copy } from 'lucide-react'
import { useState } from 'react'
import { cn } from '@/lib/utils'

const kindDot: Record<string, string> = {
  MET: 'bg-accent',
  LOG: 'bg-human',
  SPN: 'bg-ok',
  CFG: 'bg-agent',
  CHG: 'bg-neutral',
}

/** Mono ID chip; dot colour by prefix. Click → evidence drawer or navigation. */
export function IdChip({ id, onClick, className }: { id: string; onClick?: () => void; className?: string }) {
  const prefix = id.split('-')[0]
  const content = (
    <>
      <span className={cn('size-1.5 rounded-full', kindDot[prefix] ?? 'bg-faint')} aria-hidden />
      {id}
    </>
  )
  const cls = cn(
    'inline-flex h-5 items-center gap-1.5 rounded-sm border border-line bg-raised px-1.5 font-mono text-[12px] text-fg',
    onClick && 'hover:border-line-strong cursor-pointer',
    className,
  )
  return onClick ? (
    <button type="button" className={cls} onClick={onClick} aria-label={`Open evidence ${id}`}>
      {content}
    </button>
  ) : (
    <span className={cls}>{content}</span>
  )
}

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false)
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className="inline-flex size-5 items-center justify-center rounded-sm text-faint hover:text-fg"
      onClick={(e) => {
        e.stopPropagation()
        navigator.clipboard?.writeText(text).then(() => {
          setDone(true)
          setTimeout(() => setDone(false), 1200)
        })
      }}
    >
      {done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
    </button>
  )
}

/** Mono object ref (DestinationRule/ledger-service) with copy on hover. */
export function ObjectRef({ value, className }: { value: string; className?: string }) {
  return (
    <span className={cn('group inline-flex items-center gap-1 font-mono text-[12px] text-fg', className)}>
      <span className="break-all">{value}</span>
      <span className="opacity-0 group-hover:opacity-100 transition-opacity duration-150">
        <CopyButton text={value} label={`Copy ${value}`} />
      </span>
    </span>
  )
}

/** Git-diff style field change. */
export function FieldDiff({ field, from, to }: { field: string; from: string; to: string }) {
  return (
    <div className="font-mono text-[12px] leading-[18px] rounded border border-line overflow-hidden">
      <div className="px-2 py-1 text-muted bg-bg flex items-center justify-between gap-2">
        <span className="break-all">{field}</span>
        <CopyButton text={field} label="Copy field path" />
      </div>
      <div className="px-2 bg-crit/12 text-crit">− {from}</div>
      <div className="px-2 bg-ok/12 text-ok">+ {to}</div>
    </div>
  )
}

/** Untrusted text (commit messages, logs): plain text, never markdown/HTML. */
export function UntrustedText({ text, source }: { text: string; source?: string }) {
  return (
    <div className="rounded border border-line bg-bg">
      <div className="px-2 py-0.5 border-b border-line eyebrow text-[10px] text-faint">
        Untrusted data{source ? ` · ${source}` : ''}
      </div>
      <pre className="px-2 py-1 font-mono text-[12px] leading-[18px] whitespace-pre-wrap break-words text-fg">{text}</pre>
    </div>
  )
}

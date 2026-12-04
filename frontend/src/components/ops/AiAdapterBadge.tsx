import { adapterInfo } from '@/lib/ai'
import { cn } from '@/lib/utils'

/** Which reasoning source wrote the text: the model, rules while the model is pending, or rules as a fallback. */
export function AiAdapterBadge({ adapter }: { adapter?: string }) {
  const info = adapterInfo(adapter)
  const cls =
    info.kind === 'llm'
      ? 'border-agent text-agent'
      : info.kind === 'fallback'
        ? 'border-warn text-warn'
        : 'border-line-strong text-muted'
  const title =
    info.kind === 'llm'
      ? 'Written by the language model; rules still make every decision'
      : info.kind === 'fallback'
        ? `The model was not used${info.detail ? `: ${info.detail}` : ''}; the deterministic rules adapter wrote this`
        : info.kind === 'pending'
          ? 'The AI step has not run yet; this is the rules text'
          : `adapter: ${adapter ?? 'unknown'}`
  return (
    <span
      className={cn('inline-flex h-5 min-w-0 max-w-[320px] items-center rounded-sm border px-1.5 font-mono text-[11px] font-semibold', cls)}
      title={`${title}\n${adapter ?? ''}`}
      data-testid="ai-adapter"
    >
      <span className="shrink-0">{info.label}</span>
      {info.kind === 'fallback' && info.detail && <span className="font-normal ml-1 normal-case truncate">· {info.detail}</span>}
    </span>
  )
}

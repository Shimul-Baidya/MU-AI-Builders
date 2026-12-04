import { UserRoundSearch } from 'lucide-react'
import { useState } from 'react'
import { adapterInfo, disagreementText } from '@/lib/ai'
import { AiAdapterBadge } from './AiAdapterBadge'
import { SardarTag } from './badges'

interface AgentNoteProps {
  text: string
  adapter?: string
  unknowns?: string[]
  extra?: React.ReactNode
  /** The configured model is down and the rules adapter answered (breaker open). */
  fallback?: boolean
  /** Right side of the header, e.g. "Ask AI again". */
  action?: React.ReactNode
  /** ai.review_requested: the model and the rules disagree. */
  reviewRequested?: boolean
  disagreements?: unknown[]
}

/** Agent narrative: 2px agent rule, SARDAR tag, ≤3 lines + expander, Still unknown bullets. No confidence %. */
export function AgentNote({ text, adapter, unknowns, extra, fallback, action, reviewRequested, disagreements }: AgentNoteProps) {
  const showBreakerNote = fallback && adapterInfo(adapter).kind !== 'fallback'
  const [open, setOpen] = useState(false)
  return (
    <div className="border-l-2 border-agent pl-3 py-0.5">
      <div className="flex items-center gap-2 mb-1 min-w-0">
        <SardarTag />
        <AiAdapterBadge adapter={adapter} />
        <span className="type-sm text-faint shrink-0">Proposed by Sardar</span>
        {action && <span className="ml-auto">{action}</span>}
        {showBreakerNote && (
          <span className="rounded-sm border border-warn px-1 font-mono text-[11px] text-warn" title="The configured model is unavailable; the deterministic rules adapter produced this text">
            RULES FALLBACK · model unavailable
          </span>
        )}
      </div>
      {reviewRequested && (
        <div className="mb-1.5 rounded-sm border border-human/60 bg-human/10 px-2 py-1.5 type-sm" role="status">
          <div className="flex items-center gap-1.5 font-semibold text-human">
            <UserRoundSearch className="size-3.5" aria-hidden /> Human review requested
          </div>
          {disagreements && disagreements.length > 0 ? (
            <ul className="mt-0.5 list-disc pl-4 text-fg space-y-0.5">
              {disagreements.map((d, i) => (
                <li key={i}>{disagreementText(d)}</li>
              ))}
            </ul>
          ) : (
            <div className="text-muted">The model and the rules did not agree. Confirm or correct the attribution below.</div>
          )}
        </div>
      )}
      <p className={open ? 'text-fg' : 'text-fg line-clamp-3'}>{text}</p>
      {open && extra}
      <button type="button" className="type-sm text-muted hover:text-fg mt-1" onClick={() => setOpen((o) => !o)}>
        {open ? 'Hide reasoning' : 'Show reasoning'}
      </button>
      {unknowns && unknowns.length > 0 && (
        <div className="mt-2">
          <div className="eyebrow text-[10px]">Still unknown</div>
          <ul className="mt-0.5 list-disc pl-4 type-sm text-muted space-y-0.5">
            {unknowns.map((u) => (
              <li key={u}>{u}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

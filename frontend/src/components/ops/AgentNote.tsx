import { useState } from 'react'
import { SardarTag } from './badges'

interface AgentNoteProps {
  text: string
  adapter?: string
  unknowns?: string[]
  extra?: React.ReactNode
}

/** Agent narrative: 2px agent rule, SARDAR tag, ≤3 lines + expander, Still unknown bullets. No confidence %. */
export function AgentNote({ text, adapter, unknowns, extra }: AgentNoteProps) {
  const [open, setOpen] = useState(false)
  return (
    <div className="border-l-2 border-agent pl-3 py-0.5">
      <div className="flex items-center gap-2 mb-1">
        <SardarTag adapter={adapter} />
        <span className="type-sm text-faint">Proposed by Sardar</span>
      </div>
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

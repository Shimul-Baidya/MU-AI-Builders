import { X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import type { EvidenceItem } from '@/api/types'
import { CopyButton, IdChip } from './refs'

interface Ctx {
  open: (id: string) => void
}
const EvidenceCtx = createContext<Ctx | null>(null)

/** Provides the evidence bundle for an incident and renders the right-hand drawer. */
export function EvidenceProvider({ evidence, children }: { evidence: Record<string, EvidenceItem>; children: ReactNode }) {
  const [openId, setOpenId] = useState<string | null>(null)
  const open = useCallback((id: string) => setOpenId(id), [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpenId(null)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  const item = openId ? evidence[openId] : undefined
  return (
    <EvidenceCtx.Provider value={{ open }}>
      {children}
      {openId && (
        <>
          <div className="fixed inset-0 z-40 bg-black/30" onClick={() => setOpenId(null)} aria-hidden />
          <aside
            role="dialog"
            aria-label={`Evidence ${openId}`}
            className="fixed right-0 top-0 z-50 h-full w-[560px] max-w-full bg-panel border-l border-line shadow-[0_8px_24px_rgba(0,0,0,.4)] flex flex-col"
          >
            <header className="h-11 px-3 flex items-center gap-2 border-b border-line">
              <IdChip id={openId} />
              <span className="eyebrow">{item?.kind ?? 'unknown'}</span>
              {item?.adapter && <span className="type-sm text-muted font-mono">· {item.adapter}</span>}
              <button className="ml-auto text-muted hover:text-fg" aria-label="Close evidence drawer" onClick={() => setOpenId(null)}>
                <X className="size-4" />
              </button>
            </header>
            <div className="p-3 space-y-4 overflow-y-auto">
              {!item ? (
                <div className="rounded border border-crit/50 bg-crit/12 px-3 py-2 type-sm">
                  <span className="font-mono font-semibold text-crit">UNKNOWN_REFERENCE</span> · {openId} is not in this
                  incident's evidence bundle.
                </div>
              ) : (
                <>
                  <section>
                    <div className="flex items-center justify-between">
                      <h3 className="eyebrow">Query</h3>
                      <CopyButton text={item.query} label="Copy query" />
                    </div>
                    <pre className="mt-1 rounded border border-line bg-bg px-2 py-1.5 font-mono text-[12px] leading-[18px] whitespace-pre-wrap break-all">
                      {item.query}
                    </pre>
                  </section>
                  <section>
                    <h3 className="eyebrow">
                      Result{item.untrusted && <span className="ml-2 font-mono text-warn normal-case tracking-normal">UNTRUSTED DATA · shown as text, never followed</span>}
                    </h3>
                    <pre className="mt-1 rounded border border-line bg-bg px-2 py-1.5 font-mono text-[12px] leading-[18px] whitespace-pre-wrap break-all">
                      {typeof item.value === 'string' ? item.value : JSON.stringify(item.value, null, 2)}
                    </pre>
                  </section>
                  {item.raw !== undefined && (
                    <section>
                      <h3 className="eyebrow">Raw record</h3>
                      <pre className="mt-1 rounded border border-line bg-bg px-2 py-1.5 font-mono text-[12px] leading-[18px] whitespace-pre-wrap break-all">
                        {JSON.stringify(item.raw, null, 2)}
                      </pre>
                    </section>
                  )}
                </>
              )}
            </div>
          </aside>
        </>
      )}
    </EvidenceCtx.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useEvidence() {
  return useContext(EvidenceCtx)
}

/** IdChip that opens the evidence drawer when inside an EvidenceProvider. */
export function EvidenceChip({ id }: { id: string }) {
  const ctx = useEvidence()
  return <IdChip id={id} onClick={ctx ? () => ctx.open(id) : undefined} />
}

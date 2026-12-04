import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { Dialog } from '@/components/ui/dialog'
import { setHints, useHints } from '@/state/hints'

const GO: Record<string, [string, string]> = {
  o: ['/', 'Overview'],
  i: ['/incidents', 'Incidents'],
  a: ['/agent', 'Agent Activity'],
  h: ['/history', 'Audit History'],
  l: ['/lab', 'Scenario Lab'],
  s: ['/slo', 'SLO Lab'],
  c: ['/config', 'Configuration'],
  p: ['/platform', 'Platform'],
  e: ['/learn', 'Learn'],
}

const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))

/** Keyboard shortcuts: g then a letter to navigate, H toggles judge hints, ? shows this list. */
export function Shortcuts() {
  const nav = useNavigate()
  const hints = useHints()
  const [help, setHelp] = useState(false)
  const pendingG = useRef<number | null>(null)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || typing(e.target)) return
      if (pendingG.current) {
        const dest = GO[e.key.toLowerCase()]
        window.clearTimeout(pendingG.current)
        pendingG.current = null
        if (dest) {
          e.preventDefault()
          nav(dest[0])
        }
        return
      }
      if (e.key === 'g') pendingG.current = window.setTimeout(() => (pendingG.current = null), 1200)
      else if (e.key === 'H' || (e.key === 'h' && e.shiftKey)) setHints(!hints)
      else if (e.key === '?') setHelp((v) => !v)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [nav, hints])
  return (
    <Dialog open={help} onClose={() => setHelp(false)} title="Keyboard shortcuts">
      <dl className="grid grid-cols-[110px_1fr] gap-y-1 type-sm">
        {Object.entries(GO).map(([k, [, label]]) => (
          <div key={k} className="contents">
            <dt className="font-mono text-fg">g {k}</dt>
            <dd className="text-muted">{label}</dd>
          </div>
        ))}
        <dt className="font-mono text-fg">Shift H</dt>
        <dd className="text-muted">
          “What judges should see” hints: <span className="font-mono text-fg">{hints ? 'on' : 'off'}</span>
        </dd>
        <dt className="font-mono text-fg">?</dt>
        <dd className="text-muted">this list</dd>
      </dl>
      <label className="flex items-center gap-2 type-sm">
        <input type="checkbox" checked={hints} onChange={(e) => setHints(e.target.checked)} /> Show judge hints
      </label>
    </Dialog>
  )
}

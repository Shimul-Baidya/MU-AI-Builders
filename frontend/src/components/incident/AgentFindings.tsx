import { Search, ShieldAlert } from 'lucide-react'
import { Link } from 'react-router'
import type { Incident } from '@/api/types'
import { Panel } from '@/components/ops/Panel'
import { bstDateTime } from '@/lib/format'

type R = Record<string, unknown>
const list = (v: unknown) => (Array.isArray(v) ? (v as R[]) : [])
const s = (v: unknown) => (v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v))

/**
 * Part II attribution transparency: which change sources were searched, earlier operator corrections offered
 * as precedents (R14), what is still unknown, and any injection attempts flagged in untrusted data.
 * Renders nothing when the backend sends none of these fields.
 */
export function AgentFindings({ inc }: { inc: Incident }) {
  const at = ((inc as unknown as R).attribution ?? {}) as R
  const sources = list(at.sources_searched)
  const precedents = list(at.precedents)
  const unknowns = Array.isArray(at.unknowns) ? (at.unknowns as unknown[]) : []
  const flags = list(((inc as unknown as R).agent as R | undefined)?.injection_flags)
  if (!sources.length && !precedents.length && !unknowns.length && !flags.length) return null
  return (
    <Panel title="What the analysis searched" actions={<Search className="size-4 text-muted" />}>
      <div className="space-y-3 type-sm">
        {flags.length > 0 && (
          <div className="rounded-sm border border-crit/60 bg-crit/5 px-2 py-1.5" data-testid="injection-flags">
            <div className="flex items-center gap-1.5 text-crit font-medium">
              <ShieldAlert className="size-4" /> {flags.length} injection attempt{flags.length > 1 ? 's' : ''} found in untrusted data, treated as data and never followed
            </div>
            <ul className="mt-1 space-y-0.5 font-mono text-[12px] text-muted">
              {flags.map((f, i) => (
                <li key={i} className="truncate" title={s(f)}>
                  {bstDateTime(s(f.ts))} · {s(f.source ?? f.evidence_id ?? f.id)} {s(f.marker ?? f.markers ?? f.reason)}
                </li>
              ))}
            </ul>
          </div>
        )}
        {sources.length > 0 && (
          <div>
            <div className="text-muted mb-1">Change sources searched</div>
            <div className="flex flex-wrap gap-1">
              {sources.map((x, i) => (
                <span key={i} className="rounded-sm border border-line px-1.5 font-mono text-[12px]">
                  {s(x.source)} · {s(x.events)} events · {s(x.writes)} writes
                </span>
              ))}
            </div>
          </div>
        )}
        {precedents.length > 0 && (
          <div>
            <div className="text-muted mb-1">Earlier operator corrections offered as precedent</div>
            <ul className="space-y-0.5">
              {precedents.map((p, i) => (
                <li key={i}>
                  <Link to={`/incidents/${s(p.incident_id)}`} className="font-mono text-human hover:underline">{s(p.incident_id)}</Link>
                  <span className="font-mono"> {s(p.object)}{p.field ? `.${s(p.field)}` : ''}</span>
                  <span className="text-muted"> · {s(p.actor)}{p.role ? ` (${s(p.role)})` : ''}</span>
                  {p.rationale ? <span className="text-faint">: “{s(p.rationale)}”</span> : null}
                </li>
              ))}
            </ul>
          </div>
        )}
        {unknowns.length > 0 && (
          <div>
            <div className="text-muted mb-1">Still unknown</div>
            <ul className="list-disc pl-5 space-y-0.5">
              {unknowns.map((u, i) => (
                <li key={i}>{s(u)}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Panel>
  )
}

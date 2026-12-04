import { useQueries, useQuery } from '@tanstack/react-query'
import { BookOpenCheck, Download, FileText, FlaskConical, Server } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, api } from '@/api/client'
import { fetchHistory, qk, useHistory, useIncidents } from '@/api/hooks'
import type { HistoryEvent, Incident } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { StatusChip } from '@/components/ops/StatusChip'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { Button } from '@/components/ui/button'
import { bstDateTime, pct } from '@/lib/format'
import { calibrate, corrections, pirMarkdown } from '@/lib/learn'
import { download } from '@/lib/slo72'
import { cn } from '@/lib/utils'

const selectCls = 'h-8 rounded border border-line bg-raised px-2 text-[13px] text-fg'

/** GET /calibration when the backend has it (T4-S3); otherwise the UI computes it from stored incidents. */
function useBackendCalibration() {
  return useQuery({ queryKey: ['calibration'], retry: false, queryFn: () => api.get<Record<string, unknown>>('/calibration') })
}

function usePir(id: string | undefined) {
  return useQuery({
    queryKey: ['pir', id],
    enabled: !!id,
    retry: false,
    queryFn: () => api.get<{ markdown?: string } | string>(`/incidents/${encodeURIComponent(id!)}/pir`),
  })
}

export function LearnPage() {
  const incidents = useIncidents()
  const list = (incidents.data ?? []) as unknown as Incident[]
  const histories = useQueries({
    queries: list.map((i) => ({
      queryKey: qk.history(i.id),
      queryFn: () => fetchHistory(i.id),
      refetchInterval: 10000,
    })),
  })
  const byId = useMemo(() => {
    const m: Record<string, HistoryEvent[] | undefined> = {}
    list.forEach((inc, n) => {
      const h = histories[n]?.data
      m[inc.id] = h
    })
    return m
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list, histories.map((h) => h.dataUpdatedAt).join()])

  const cal = useMemo(() => calibrate(list, byId), [list, byId])
  const corr = useMemo(() => corrections(list, byId), [list, byId])
  const backend = useBackendCalibration()
  const [pirId, setPirId] = useState<string | undefined>()
  const pirInc = list.find((i) => i.id === (pirId ?? list[0]?.id))

  return (
    <Page title="Learn" hint={['R14', 'Calibration from stored decisions (precision, correct abstention, evidence-path validity), every operator correction with its scope key, and a post-incident review exported as markdown.']}>
      <Panel
        title="Calibration"
        actions={
          backend.isSuccess ? (
            <StatusChip tone="ok" icon={Server}>backend /calibration</StatusChip>
          ) : (
            <StatusChip tone="neutral" icon={FlaskConical} title={backend.error instanceof ApiError ? `${backend.error.code}: ${backend.error.message}` : undefined}>
              computed from stored incidents and operator decisions
            </StatusChip>
          )
        }
        footer="The organisers hold the ground truth, so “correct” here means upheld by the operator. A metric with nothing reviewed yet shows —, never a guess."
      >
        {incidents.isLoading ? (
          <SkeletonRows rows={3} />
        ) : incidents.error ? (
          <ErrorState error={incidents.error} />
        ) : (
          <>
            <KPIStrip className="grid-cols-1 md:grid-cols-3">
              {cal.rows.map((r) => (
                <KPI
                  key={r.metric}
                  label={r.metric}
                  value={r.value == null ? '—' : pct(r.value, 0)}
                  tone={r.value == null ? 'default' : r.value >= 0.9 ? 'ok' : r.value >= 0.6 ? 'warn' : 'crit'}
                  sub={`${r.numerator} / ${r.denominator} · ${r.basis}`}
                />
              ))}
            </KPIStrip>
            <table className="mt-3 w-full type-sm" data-testid="calibration-table">
              <thead className="text-muted">
                <tr className="border-b border-line">
                  <th className="text-left font-medium py-1.5">Incident</th>
                  <th className="text-left font-medium py-1.5">Analysis</th>
                  <th className="text-left font-medium py-1.5">Operator</th>
                  <th className="text-left font-medium py-1.5">Evidence paths</th>
                </tr>
              </thead>
              <tbody>
                {cal.perIncident.map((r) => (
                  <tr key={r.id} className="border-b border-line last:border-0">
                    <td className="py-1.5">
                      <Link to={`/incidents/${r.id}`} className="font-mono text-human hover:underline">
                        {r.id}
                      </Link>
                      {r.scenario && <span className="ml-2 text-faint">{r.scenario}</span>}
                    </td>
                    <td className="py-1.5">{r.attributed ? 'attributed' : <span className="text-human">declined (asked a human)</span>}</td>
                    <td className="py-1.5">
                      {r.human ? (
                        <StatusChip tone={r.human === 'correct' ? 'warn' : 'ok'} icon={null}>
                          {r.human === 'confirm' ? 'confirmed' : r.human === 'correct' ? 'corrected' : 'declined'}
                        </StatusChip>
                      ) : (
                        <span className="text-faint">not reviewed</span>
                      )}
                    </td>
                    <td className="py-1.5 font-mono">
                      <span className={r.invalid.length ? 'text-crit' : 'text-ok'}>
                        {r.validCitations}/{r.citations}
                      </span>
                      {r.invalid.length > 0 && <span className="ml-2 text-crit">missing: {r.invalid.join(', ')}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {backend.isSuccess && <pre className="mt-3 font-mono text-[11px] text-muted whitespace-pre-wrap">{JSON.stringify(backend.data, null, 2)}</pre>}
          </>
        )}
      </Panel>

      <Panel title={`Operator corrections · ${corr.length}`} footer="Each correction is stored with a scope key (object/field or action/target) and offered to later attributions and plans for the same scope." bodyClassName="p-0">
        {corr.length === 0 ? (
          <EmptyState icon={BookOpenCheck}>
            No corrections yet. Correct an attribution (Service owner) or edit a plan on an incident, and it appears here.
          </EmptyState>
        ) : (
          <table className="w-full type-sm" data-testid="corrections">
            <tbody>
              {corr.map((c, n) => (
                <tr key={n} className="border-b border-line last:border-0">
                  <td className="px-3 py-1.5 font-mono text-muted whitespace-nowrap">{bstDateTime(c.ts)}</td>
                  <td className="px-3 py-1.5">
                    <Link to={`/incidents/${c.incident}`} className="font-mono text-human hover:underline">
                      {c.incident}
                    </Link>
                  </td>
                  <td className="px-3 py-1.5 font-mono">{c.scope}</td>
                  <td className="px-3 py-1.5">{c.what}</td>
                  <td className="px-3 py-1.5 text-muted">
                    {[c.actor, c.role].filter(Boolean).join(' · ')}
                    {c.rationale && <span className="text-faint">: “{c.rationale}”</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>

      <PirPanel incidents={list} selected={pirInc} onSelect={setPirId} />
    </Page>
  )
}

function PirPanel({ incidents, selected, onSelect }: { incidents: Incident[]; selected?: Incident; onSelect: (id: string) => void }) {
  const history = useHistory(selected?.id, { refetchInterval: 10000 })
  const backend = usePir(selected?.id)
  const backendText = backend.data == null ? undefined : typeof backend.data === 'string' ? backend.data : backend.data.markdown
  const md = backendText ?? (selected && history.data ? pirMarkdown(selected, history.data) : '')
  return (
    <Panel
      title="Post-incident review"
      actions={
        <>
          <select className={selectCls} value={selected?.id ?? ''} onChange={(e) => onSelect(e.target.value)} data-testid="pir-incident">
            {incidents.map((i) => (
              <option key={i.id} value={i.id}>
                {i.scenario ? `${i.scenario} · ` : ''}
                {i.id} · {i.status}
              </option>
            ))}
          </select>
          <Button size="sm" disabled={!md} onClick={() => download(`PIR-${selected?.id}.md`, md, 'text/markdown')}>
            <Download /> Export .md
          </Button>
        </>
      }
      footer={backendText ? 'From GET /incidents/{id}/pir.' : 'Template from the stored view and the append-only history (no model). The backend PIR endpoint replaces it when it exists.'}
    >
      {!selected ? (
        <EmptyState icon={FileText}>No incidents yet. Inject one from the Scenario Lab.</EmptyState>
      ) : history.isLoading ? (
        <SkeletonRows rows={6} />
      ) : (
        <pre className={cn('font-mono text-[12px] leading-5 text-fg whitespace-pre-wrap max-h-[520px] overflow-auto')} data-testid="pir-markdown">
          {md}
        </pre>
      )}
    </Panel>
  )
}

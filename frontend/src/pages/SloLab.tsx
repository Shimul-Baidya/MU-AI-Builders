import { useQuery } from '@tanstack/react-query'
import { Download, FlaskConical, Server } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ApiError, api } from '@/api/client'
import { useSloConfig } from '@/api/hooks'
import { Page } from '@/components/layout/Page'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { StatusChip, type Tone } from '@/components/ops/StatusChip'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { Button } from '@/components/ui/button'
import { bstDateTime, burn, count, pct } from '@/lib/format'
import {
  burnSeries,
  download,
  evaluate,
  openSlo,
  prometheusRules,
  sliSeries,
  type AdvancedFixture,
  type EvalSettings,
  type LadderTier,
  type SliResult,
} from '@/lib/slo72'
import { cn } from '@/lib/utils'

// Raw organiser fixtures, served as files (never bundled into the JS). Regenerated fixtures are picked up on rebuild.
const FIXTURES = import.meta.glob('../../../fixtures/advanced/**/*.json', { query: '?url', import: 'default' }) as Record<string, () => Promise<string>>
const FIXTURE_LIST = Object.keys(FIXTURES)
  .filter((p) => !p.endsWith('/index.json'))
  .map((p) => {
    const rel = p.split('fixtures/advanced/')[1]
    const name = rel.replace(/\.json$/, '')
    const id = name.startsWith('scenario-') ? name.slice('scenario-'.length) : name.replace('variants/', '')
    return { path: p, id, variant: rel.startsWith('variants/') }
  })
  .sort((a, b) => Number(a.variant) - Number(b.variant) || a.id.localeCompare(b.id))

const DEFAULT_LADDER: LadderTier[] = [
  { tier: 1, long: '1h', short: '5m', factor: 14.4 },
  { tier: 2, long: '6h', short: '30m', factor: 6 },
  { tier: 3, long: '1d', short: '2h', factor: 3 },
  { tier: 4, long: '3d', short: '6h', factor: 1 },
]
/** Not in config/slo.yaml yet: a latency objective. Shown as an assumption and editable here. */
const DEFAULT_LATENCY_OBJECTIVE = 0.99

const axis = { stroke: 'var(--border)', tick: { fill: 'var(--text-muted)', fontSize: 11, fontFamily: 'JetBrains Mono' } }
const tooltipStyle = { background: 'var(--panel)', border: '1px solid var(--border-strong)', borderRadius: 4, fontSize: 12 }
const selectCls = 'h-8 rounded border border-line bg-raised px-2 text-[13px] text-fg'

function useFixture(path: string | undefined) {
  return useQuery({
    queryKey: ['fixture', path],
    enabled: !!path,
    staleTime: Infinity,
    queryFn: async () => {
      const url = await FIXTURES[path!]()
      const res = await fetch(url)
      if (!res.ok) throw new Error(`fixture ${path} not readable (${res.status})`)
      return (await res.json()) as AdvancedFixture
    },
  })
}

/** GET /slo/advanced/{scenario} when the backend has it (T3-S5). A NOT_IMPLEMENTED 404 is expected until then. */
function useBackendR8(id: string | undefined) {
  return useQuery({
    queryKey: ['slo', 'advanced', id],
    enabled: !!id,
    retry: false,
    queryFn: () => api.get<Record<string, unknown>>(`/slo/advanced/${encodeURIComponent(id!)}`),
  })
}

const stateTone = (s: string): Tone => (s === 'FIRING' ? 'crit' : s === 'NO_DATA' ? 'warn' : s === 'INSUFFICIENT_TRAFFIC' ? 'neutral' : 'ok')

export function SloLabPage() {
  const { data: cfg } = useSloConfig()
  const [fixtureId, setFixtureId] = useState(FIXTURE_LIST.find((f) => f.id === 'N')?.path ?? FIXTURE_LIST[0]?.path)
  const [methodOverride, setMethod] = useState<EvalSettings['method'] | null>(null)
  const [latObj, setLatObj] = useState<number | null>(null)
  const [tierN, setTierN] = useState(1)
  const [sliKey, setSliKey] = useState<string | null>(null)

  const counters = (cfg?.counters ?? {}) as { min_requests?: number; latency_threshold_ms?: number; latency_objective?: number }
  const configMethod = (cfg?.defaults?.budgeting_method === 'timeslices' ? 'timeslices' : 'occurrences') as EvalSettings['method']
  const settings: EvalSettings = {
    objective: cfg?.defaults?.objective ?? 0.999,
    latencyObjective: latObj ?? counters.latency_objective ?? DEFAULT_LATENCY_OBJECTIVE,
    latencyThresholdMs: String(counters.latency_threshold_ms ?? 300),
    minRequests: counters.min_requests ?? 100,
    method: methodOverride ?? configMethod,
    ladder: (cfg?.burn_rate_ladder as LadderTier[] | undefined)?.length ? (cfg!.burn_rate_ladder as LadderTier[]) : DEFAULT_LADDER,
  }
  const entry = FIXTURE_LIST.find((f) => f.path === fixtureId)
  const fx = useFixture(fixtureId)
  const backend = useBackendR8(entry && !entry.variant ? entry.id : undefined)
  const settingsKey = JSON.stringify(settings)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const result = useMemo(() => (fx.data ? evaluate(fx.data, settings) : null), [fx.data, settingsKey])

  const at = (i: number) => (result ? new Date(result.start + i * result.stepMs).toISOString() : '')
  const avail = result?.slis.filter((s) => s.kind === 'availability') ?? []
  const primary = avail.slice().sort((a, b) => b.totals.total - a.totals.total)[0]
  const selected = result?.slis.find((s) => s.key === sliKey) ?? primary
  const tier = settings.ladder.find((t) => t.tier === tierN) ?? settings.ladder[0]
  const service = primary?.label.replace(/ availability$/, '') ?? 'service'

  const alerts = useMemo(() => {
    if (!result) return []
    const rows: { at: number; end: number | null; what: string; kind: string; tone: Tone }[] = []
    for (const g of result.gaps) rows.push({ at: g.start, end: g.end + 2, what: `no data · scrape gap (${g.end - g.start + 1} min); not counted as good`, kind: 'NO_DATA', tone: 'warn' })
    for (const s of result.slis)
      for (const f of s.firing) rows.push({ at: f.start, end: f.end, what: `${s.label} · tier ${f.tier}`, kind: 'FIRING', tone: 'crit' })
    return rows.sort((a, b) => a.at - b.at)
  }, [result])

  return (
    <Page
      hint={['R8', '72 h of 1-minute counters: the scrape gap shows as no data (never as good), the counter reset is marked, merchant M-1007 fails inside a healthy aggregate, the payout route is held by the low-traffic guard, and latency-queueing shows latency burning before the first 503. Toggle Occurrences/Timeslices; export Prometheus rules or OpenSLO.']}
      title="SLO Lab · 72 h"
      actions={
        <>
          <Button size="sm" disabled={!result} onClick={() => download(`${service}-slo-rules.yaml`, prometheusRules(service, settings))}>
            <Download /> Prometheus rules
          </Button>
          <Button size="sm" disabled={!result} onClick={() => download(`${service}-openslo.yaml`, openSlo(service, settings, cfg?.defaults?.window_days ?? 30))}>
            <Download /> OpenSLO
          </Button>
        </>
      }
    >
      <Panel>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 type-sm text-muted">
            Fixture
            <select className={selectCls} value={fixtureId} onChange={(e) => setFixtureId(e.target.value)} data-testid="slo-fixture">
              <optgroup label="Scenarios">
                {FIXTURE_LIST.filter((f) => !f.variant).map((f) => (
                  <option key={f.path} value={f.path}>
                    {f.id}
                  </option>
                ))}
              </optgroup>
              <optgroup label="Variants">
                {FIXTURE_LIST.filter((f) => f.variant).map((f) => (
                  <option key={f.path} value={f.path}>
                    {f.id}
                  </option>
                ))}
              </optgroup>
            </select>
          </label>
          <div className="flex items-center gap-1 type-sm text-muted" role="group" aria-label="Budgeting method">
            Budget
            {(['occurrences', 'timeslices'] as const).map((m) => (
              <Button key={m} size="sm" variant={settings.method === m ? 'primary' : 'secondary'} onClick={() => setMethod(m)} data-testid={`method-${m}`}>
                {m === 'occurrences' ? 'Occurrences' : 'Timeslices'}
              </Button>
            ))}
          </div>
          <label className="flex items-center gap-2 type-sm text-muted" title="config/slo.yaml has no latency objective yet; this value is an assumption you can change here">
            Latency objective
            <input
              type="number"
              step={0.001}
              min={0.5}
              max={0.9999}
              value={settings.latencyObjective}
              onChange={(e) => setLatObj(Number(e.target.value) || null)}
              className={cn(selectCls, 'w-24 font-mono')}
            />
          </label>
          <span className="type-sm text-muted">
            objective <span className="font-mono text-fg">{pct(settings.objective, 2)}</span> · min requests <span className="font-mono text-fg">{settings.minRequests}</span> · latency good ≤{' '}
            <span className="font-mono text-fg">{settings.latencyThresholdMs} ms</span> (config/slo.yaml)
          </span>
          <span className="ml-auto">
            {backend.isSuccess ? (
              <StatusChip tone="ok" icon={Server}>backend R8 evaluator</StatusChip>
            ) : (
              <StatusChip
                tone="neutral"
                icon={FlaskConical}
                title={backend.error instanceof ApiError ? `${backend.error.code}: ${backend.error.message}` : 'GET /slo/advanced/{scenario} not available'}
              >
                evaluated in the browser from the raw fixture
              </StatusChip>
            )}
          </span>
        </div>
      </Panel>

      {fx.isLoading && (
        <Panel>
          <SkeletonRows rows={6} />
        </Panel>
      )}
      {fx.error && (
        <Panel>
          <ErrorState error={fx.error} />
        </Panel>
      )}

      {result && fx.data && (
        <>
          <KPIStrip className="grid-cols-2 md:grid-cols-5">
            <KPI label="Window" value={`${Math.round((result.points * result.stepMs) / 3_600_000)} h`} sub={`${count(result.points)} one-minute points · ${fx.data.title ?? entry?.id}`} />
            <KPI label="Scrape gaps" value={result.gaps.length} tone={result.gaps.length ? 'warn' : 'default'} sub={result.gaps.map((g) => bstDateTime(at(g.start))).join(', ') || 'none'} />
            <KPI label="Counter resets" value={result.resets.length} tone={result.resets.length ? 'warn' : 'default'} sub={result.resets[0] ? `${bstDateTime(at(result.resets[0].index))}` : 'none'} />
            <KPI label="SLIs evaluated" value={result.slis.length} sub="availability · latency · merchant · route" />
            <KPI label="Firing now" value={result.slis.filter((s) => s.current.some((c) => c.state === 'FIRING')).length} tone={result.slis.some((s) => s.current.some((c) => c.state === 'FIRING')) ? 'crit' : 'ok'} sub="at the last minute of the window" />
          </KPIStrip>

          <Panel
            title={`Burn rate · ${selected?.label ?? ''} · tier ${tier.tier} (${tier.long} / ${tier.short}, fires at ${tier.factor}×)`}
            actions={
              <div className="flex items-center gap-1">
                {settings.ladder.map((t) => (
                  <Button key={t.tier} size="sm" variant={t.tier === tier.tier ? 'primary' : 'ghost'} onClick={() => setTierN(t.tier)}>
                    T{t.tier}
                  </Button>
                ))}
              </div>
            }
            footer="Shaded amber: scrape gap (no data, not counted as good). Dotted line: counter reset (increase = the new value). Both windows must burn at or above the factor, with enough requests, to fire."
          >
            {selected && <BurnChart sli={selected} tier={tier} result={result} at={at} method={settings.method} />}
          </Panel>

          <Panel title="Every SLI at the end of the window" bodyClassName="p-0">
            <div className="overflow-x-auto">
              <table className="w-full type-sm">
                <thead className="text-muted">
                  <tr className="border-b border-line">
                    <th className="text-left font-medium px-3 py-1.5">SLI</th>
                    <th className="text-right font-medium px-3 py-1.5">72 h SLI</th>
                    <th className="text-right font-medium px-3 py-1.5">objective</th>
                    {settings.ladder.map((t) => (
                      <th key={t.tier} className="text-left font-medium px-3 py-1.5">
                        T{t.tier} {t.long}/{t.short}
                      </th>
                    ))}
                    <th className="text-left font-medium px-3 py-1.5">alerts in 72 h</th>
                  </tr>
                </thead>
                <tbody>
                  {result.slis.map((s) => (
                    <tr
                      key={s.key}
                      className={cn('border-b border-line last:border-0 cursor-pointer hover:bg-raised', s.key === selected?.key && 'bg-raised')}
                      onClick={() => setSliKey(s.key)}
                      data-testid={`sli-row-${s.kind}`}
                    >
                      <td className="px-3 py-1.5">
                        <span className="font-mono text-fg">{s.label}</span>
                        <span className="ml-2 text-faint">{s.kind}</span>
                      </td>
                      <td className="px-3 py-1.5 text-right font-mono">{s.totals.total ? pct(s.totals.good / s.totals.total, 3) : '—'}</td>
                      <td className="px-3 py-1.5 text-right font-mono text-muted">{pct(s.objective, 2)}</td>
                      {s.current.map((c) => (
                        <td key={c.tier} className="px-3 py-1.5" title={`long ${burn(c.long)} over ${count(c.requestsLong)} req · short ${burn(c.short)} over ${count(c.requestsShort)} req`}>
                          <StatusChip tone={stateTone(c.state)} icon={null}>
                            {c.state === 'INSUFFICIENT_TRAFFIC' ? 'LOW TRAFFIC' : c.state.replace('_', ' ')}
                          </StatusChip>
                          <span className="ml-1 font-mono text-muted">{burn(c.short)}</span>
                        </td>
                      ))}
                      <td className="px-3 py-1.5 text-muted">
                        {s.firing.length ? `${s.firing.length} firing interval${s.firing.length > 1 ? 's' : ''}` : 'none'}
                        {s.unguardedFires.length > 0 && (
                          <span className="ml-2 text-human" title="These tiers would have paged on a handful of requests; the low-traffic guard held them.">
                            guard held T{s.unguardedFires.join(', T')}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <div className="grid gap-3 xl:grid-cols-2">
            {result.slis
              .filter((s) => s.kind === 'latency')
              .map((s) => (
                <Panel key={s.key} title={`Latency SLI · ${s.label}`} footer="Share of requests answered within the threshold, against the availability of the same service: queueing shows on latency before the first 5xx.">
                  <SliChart sli={s} other={primary} result={result} at={at} method={settings.method} otherLabel="availability" />
                </Panel>
              ))}
            {result.slis
              .filter((s) => s.kind === 'merchant')
              .map((s) => (
                <Panel key={s.key} title={`Per-merchant SLI · ${s.label}`} footer="One merchant can fail completely inside a healthy aggregate; it gets its own alert.">
                  <SliChart sli={s} other={primary} result={result} at={at} method={settings.method} otherLabel="aggregate" />
                </Panel>
              ))}
          </div>

          <div className="grid gap-3 xl:grid-cols-2">
            <Panel title="Low-traffic guard" bodyClassName="p-0">
              <table className="w-full type-sm">
                <thead className="text-muted">
                  <tr className="border-b border-line">
                    <th className="text-left font-medium px-3 py-1.5">SLI</th>
                    <th className="text-right font-medium px-3 py-1.5">requests (72 h)</th>
                    <th className="text-right font-medium px-3 py-1.5">failures</th>
                    <th className="text-left font-medium px-3 py-1.5">verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {result.slis
                    .filter((s) => s.kind === 'route' || s.unguardedFires.length)
                    .map((s) => (
                      <tr key={s.key} className="border-b border-line last:border-0">
                        <td className="px-3 py-1.5 font-mono">{s.label}</td>
                        <td className="px-3 py-1.5 text-right font-mono">{count(s.totals.total)}</td>
                        <td className="px-3 py-1.5 text-right font-mono">{count(s.totals.total - s.totals.good)}</td>
                        <td className="px-3 py-1.5">
                          {s.unguardedFires.length ? (
                            <span className="text-human">
                              would page on T{s.unguardedFires.join(', T')}; fewer than {settings.minRequests} requests in a window → insufficient traffic, no page
                            </span>
                          ) : s.firing.length ? (
                            <span className="text-crit">pages with enough traffic</span>
                          ) : (
                            <span className="text-muted">quiet</span>
                          )}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </Panel>

            <Panel title={`Alert events · ${alerts.length}`} bodyClassName="p-0 max-h-[320px] overflow-y-auto">
              {alerts.length === 0 ? (
                <EmptyState>No alert fired in 72 h.</EmptyState>
              ) : (
                <table className="w-full type-sm" data-testid="slo-alerts">
                  <tbody>
                    {alerts.map((a, n) => (
                      <tr key={n} className="border-b border-line last:border-0">
                        <td className="px-3 py-1.5 font-mono text-muted whitespace-nowrap">{bstDateTime(at(a.at))}</td>
                        <td className="px-3 py-1.5">
                          <StatusChip tone={a.tone} icon={null}>
                            {a.kind.replace('_', ' ')}
                          </StatusChip>
                        </td>
                        <td className="px-3 py-1.5">{a.what}</td>
                        <td className="px-3 py-1.5 font-mono text-muted whitespace-nowrap">{a.end == null ? 'still firing' : `cleared ${bstDateTime(at(Math.min(a.end, result.points - 1))).slice(7)}`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Panel>
          </div>

          {backend.isSuccess && (
            <Panel title="Backend R8 evaluator (raw)">
              <pre className="font-mono text-[11px] text-muted whitespace-pre-wrap max-h-64 overflow-auto">{JSON.stringify(backend.data, null, 2)}</pre>
            </Panel>
          )}
        </>
      )}
    </Page>
  )
}

const BUCKET = 10

function BurnChart({ sli, tier, result, at, method }: { sli: SliResult; tier: LadderTier; result: NonNullable<ReturnType<typeof evaluate>>; at: (i: number) => string; method: EvalSettings['method'] }) {
  const data = useMemo(() => burnSeries(sli, tier, BUCKET, method), [sli, tier, method])
  const max = Math.max(tier.factor * 1.5, ...data.map((d) => Math.max(d.long ?? 0, d.short ?? 0)))
  return (
    <div className="h-[260px]" data-testid="burn-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="i" type="number" domain={[0, result.points - 1]} tickFormatter={(i: number) => bstDateTime(at(i)).slice(0, 12)} {...axis} />
          <YAxis domain={[0, Math.ceil(max)]} tickFormatter={(v: number) => `${v}×`} width={48} {...axis} />
          {result.gaps.map((g) => (
            <ReferenceArea key={g.start} x1={g.start - 15} x2={g.end + 15} fill="var(--warn)" fillOpacity={0.25} label={{ value: 'no data', fill: 'var(--warn)', fontSize: 11, position: 'insideTop' }} />
          ))}
          {result.resets.map((r) => (
            <ReferenceLine key={`${r.index}${r.series}`} x={r.index} stroke="var(--human)" strokeDasharray="2 3" label={{ value: 'reset', fill: 'var(--human)', fontSize: 11, position: 'insideTopLeft' }} />
          ))}
          <ReferenceLine y={tier.factor} stroke="var(--crit)" strokeDasharray="4 3" label={{ value: `fires at ${tier.factor}×`, fill: 'var(--crit)', fontSize: 11, position: 'insideTopRight' }} />
          <Tooltip contentStyle={tooltipStyle} labelFormatter={(i) => bstDateTime(at(Number(i)))} formatter={(v, name) => [v == null ? 'no data' : burn(Number(v)), name === 'long' ? `long ${tier.long}` : `short ${tier.short}`]} />
          <Line type="monotone" dataKey="long" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
          <Line type="monotone" dataKey="short" stroke="var(--text-muted)" strokeWidth={1} dot={false} isAnimationActive={false} connectNulls={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

function SliChart({ sli, other, result, at, method, otherLabel }: { sli: SliResult; other?: SliResult; result: NonNullable<ReturnType<typeof evaluate>>; at: (i: number) => string; method: EvalSettings['method']; otherLabel: string }) {
  const data = useMemo(() => {
    const a = sliSeries(sli, BUCKET, method)
    const b = other ? sliSeries(other, BUCKET, method) : []
    return a.map((p, n) => ({ i: p.i, sli: p.sli, other: b[n]?.sli ?? null }))
  }, [sli, other, method])
  const min = Math.min(sli.objective, ...data.map((d) => d.sli ?? 1), ...data.map((d) => d.other ?? 1))
  const yMin = Math.max(0, Math.floor((min - 0.01) * 100) / 100)
  return (
    <div className="h-[220px]">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="i" type="number" domain={[0, result.points - 1]} tickFormatter={(i: number) => bstDateTime(at(i)).slice(0, 12)} {...axis} />
          <YAxis domain={[yMin, 1]} tickFormatter={(v: number) => pct(v, 1)} width={56} {...axis} />
          {result.gaps.map((g) => (
            <ReferenceArea key={g.start} x1={g.start - 15} x2={g.end + 15} fill="var(--warn)" fillOpacity={0.25} />
          ))}
          <ReferenceLine y={sli.objective} stroke="var(--crit)" strokeDasharray="4 3" label={{ value: `objective ${pct(sli.objective, 1)}`, fill: 'var(--crit)', fontSize: 11, position: 'insideBottomLeft' }} />
          <Tooltip contentStyle={tooltipStyle} labelFormatter={(i) => bstDateTime(at(Number(i)))} formatter={(v, name) => [v == null ? 'no data' : pct(Number(v), 3), name === 'sli' ? sli.label : otherLabel]} />
          <Area type="monotone" dataKey="other" stroke="var(--text-faint)" fill="var(--panel-raised)" strokeWidth={1} isAnimationActive={false} connectNulls={false} />
          <Line type="monotone" dataKey="sli" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

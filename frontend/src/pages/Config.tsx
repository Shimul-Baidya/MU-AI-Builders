import { useQueryClient } from '@tanstack/react-query'
import { ArrowRight, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '@/api/client'
import { qk, usePutSloConfig, useSloConfig } from '@/api/hooks'
import type { Incident, IncidentListItem, SloConfig } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { Panel } from '@/components/ops/Panel'
import { SevBadge, TierChip } from '@/components/ops/badges'
import { Table, THead, Td, Th, Tr } from '@/components/ops/DataTable'
import { ErrorState, SkeletonRows } from '@/components/ops/states'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Input, Label, Select } from '@/components/ui/input'
import { burn, objective as fmtObjective, pctValue } from '@/lib/format'
import { cn } from '@/lib/utils'

interface Snapshot {
  id: string
  scenario?: string
  title: string
  severity: Incident['severity']
  tier1State: string
  burnShort: number | null
  burnLong: number | null
  objective: number
  consumedPct: number
}

/** Full views carry the indicator; fetch each so the diff works whatever GET /incidents returns. */
async function snapshot(): Promise<Snapshot[]> {
  const raw = await api.get<unknown>('/incidents')
  const list = (Array.isArray(raw) ? raw : ((raw as { items?: IncidentListItem[] })?.items ?? [])) as IncidentListItem[]
  const full = await Promise.all(list.slice(0, 20).map((i) => api.get<Incident>(`/incidents/${encodeURIComponent(i.id)}`)))
  return full.map((inc) => {
    const t1 = inc.indicator.ladder.find((t) => t.tier === 1)
    return {
      id: inc.id,
      scenario: inc.scenario,
      title: inc.title,
      severity: inc.severity,
      tier1State: t1?.state ?? '—',
      burnShort: t1?.burn_short ?? null,
      burnLong: t1?.burn_long ?? null,
      objective: inc.indicator.objective,
      consumedPct: inc.indicator.budget.consumed_pct,
    }
  })
}

export function ConfigPage() {
  const cfg = useSloConfig()
  if (cfg.isLoading || !cfg.data)
    return (
      <Page title="Configuration">
        {cfg.error ? <ErrorState error={cfg.error} /> : <SkeletonRows rows={6} />}
      </Page>
    )
  return <ConfigForm stored={cfg.data} />
}

const toPctString = (o: number | undefined) => (o != null ? String(parseFloat((o * 100).toFixed(4))) : '')

function ConfigForm({ stored }: { stored: SloConfig }) {
  const put = usePutSloConfig()
  const qc = useQueryClient()
  const [draft, setDraft] = useState<SloConfig>(() => structuredClone(stored))
  const [objPct, setObjPct] = useState(() => toPctString(stored.defaults?.objective))
  const [diff, setDiff] = useState<{ before: Snapshot[]; after: Snapshot[]; response: unknown } | null>(null)
  const [busy, setBusy] = useState(false)

  const objVal = Math.round(Number(objPct) * 1e4) / 1e6
  const objValid = objPct.trim() !== '' && Number.isFinite(objVal) && objVal > 0 && objVal < 1
  const withObjective = (c: SloConfig, o: number): SloConfig => ({ ...c, defaults: { ...c.defaults, objective: o } })
  const dirty = JSON.stringify(objValid ? withObjective(draft, objVal) : draft) !== JSON.stringify(stored)

  const update = (patch: Partial<SloConfig>) => setDraft((d) => ({ ...d, ...patch }))

  const save = async () => {
    if (!objValid) return
    setBusy(true)
    try {
      const before = await snapshot()
      const next = withObjective(draft, objVal)
      const response = await put.mutateAsync(next)
      await qc.invalidateQueries({ queryKey: qk.incidents })
      const after = await snapshot()
      setDiff({ before, after, response })
      setDraft(structuredClone(next))
      toastOk('Configuration saved · recomputed from stored observations', 'PUT /config/slo')
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }

  const reset = () => {
    setDraft(structuredClone(stored))
    setObjPct(toPctString(stored.defaults?.objective))
  }

  return (
    <Page
      hint={['R1', 'Change the objective (99.9 → 99) and save: indicator, budget, burn and tiers recompute from stored data without re-ingest. Every threshold here is YAML, not code.']}
      title="Configuration"
      actions={
        <>
          <Button variant="ghost" onClick={reset} disabled={!dirty || busy}>
            <RotateCcw /> Discard
          </Button>
          <Button variant="primary" onClick={save} loading={busy} disabled={!dirty || !objValid} disabledReason={!objValid ? 'Objective must be between 0 and 100 (exclusive)' : 'No changes'}>
            Save and recompute
          </Button>
        </>
      }
    >
      <div className="grid grid-cols-12 gap-3 items-start">
        <Panel title="Objective" className="col-span-4">
          <div className="space-y-3">
            <label className="block">
              <Label>Objective (%)</Label>
              <Input
                value={objPct}
                onChange={(e) => setObjPct(e.target.value)}
                inputMode="decimal"
                className={cn('w-full font-mono tnum', !objValid && 'border-crit')}
                aria-invalid={!objValid}
              />
              <span className="type-sm text-muted">
                allowed error rate {objValid ? `${parseFloat(((1 - objVal) * 100).toFixed(4))}%` : '—'} · burn = error rate / (1 − objective)
              </span>
            </label>
            {draft.defaults?.window_days !== undefined && (
              <label className="block">
                <Label>Budget window (days)</Label>
                <Input
                  type="number"
                  min={1}
                  value={draft.defaults.window_days}
                  onChange={(e) => update({ defaults: { ...draft.defaults, window_days: Number(e.target.value) } })}
                  className="w-full font-mono tnum"
                />
              </label>
            )}
            {draft.reading !== undefined && (
              <label className="block">
                <Label>Reading (missing long window)</Label>
                <Select value={draft.reading} onChange={(e) => update({ reading: e.target.value as SloConfig['reading'] })} className="w-full font-mono">
                  <option value="part1">part1 · extrapolate tier 1, tiers 2–4 insufficient</option>
                  <option value="corrected">corrected · clean prior, projected fire time</option>
                </Select>
              </label>
            )}
          </div>
        </Panel>

        <Panel title="Exclusions" className="col-span-4" bodyClassName="p-0">
          <Table>
            <THead>
              <tr>
                <Th>Rule</Th>
                <Th>Enabled</Th>
              </tr>
            </THead>
            <tbody>
              {(draft.exclusions ?? []).map((ex, i) => (
                <Tr key={ex.id}>
                  <Td mono>{ex.id}</Td>
                  <Td>
                    <input
                      type="checkbox"
                      className="accent-[var(--accent)]"
                      checked={ex.enabled !== false}
                      aria-label={`Enable ${ex.id}`}
                      onChange={(e) => {
                        const exclusions = [...(draft.exclusions ?? [])]
                        exclusions[i] = { ...ex, enabled: e.target.checked }
                        update({ exclusions })
                      }}
                    />
                  </Td>
                </Tr>
              ))}
              {(draft.exclusions ?? []).length === 0 && (
                <Tr>
                  <Td colSpan={2} className="text-muted">
                    No exclusions in config.
                  </Td>
                </Tr>
              )}
            </tbody>
          </Table>
        </Panel>

        <Panel title="Burn-rate ladder" className="col-span-4" bodyClassName="p-0">
          <Table>
            <THead>
              <tr>
                <Th>Tier</Th>
                <Th>Long</Th>
                <Th>Short</Th>
                <Th numeric>Factor</Th>
              </tr>
            </THead>
            <tbody>
              {(draft.burn_rate_ladder ?? []).map((t, i) => (
                <Tr key={i}>
                  <Td mono>{t.tier ?? i + 1}</Td>
                  <Td mono>{t.long}</Td>
                  <Td mono>{t.short}</Td>
                  <Td numeric>
                    <Input
                      type="number"
                      step="0.1"
                      value={t.factor}
                      aria-label={`Tier ${t.tier ?? i + 1} factor`}
                      className="h-6 w-20 text-right font-mono tnum"
                      onChange={(e) => {
                        const burn_rate_ladder = [...(draft.burn_rate_ladder ?? [])]
                        burn_rate_ladder[i] = { ...t, factor: Number(e.target.value) }
                        update({ burn_rate_ladder })
                      }}
                    />
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </Panel>
      </div>

      {diff && <RecomputeTable before={diff.before} after={diff.after} />}

      <Panel title="Stored config (read-only view)">
        <pre className="font-mono text-[12px] leading-[18px] text-muted whitespace-pre-wrap">{JSON.stringify(stored, null, 2)}</pre>
      </Panel>
    </Page>
  )
}

function RecomputeTable({ before, after }: { before: Snapshot[]; after: Snapshot[] }) {
  const prev = new Map(before.map((s) => [s.id, s]))
  return (
    <Panel title="Recompute · before → after (no re-ingest)" bodyClassName="p-0">
      <Table>
        <THead>
          <tr>
            <Th>Incident</Th>
            {after.some((a) => a.scenario) && <Th>Scenario</Th>}
            <Th>Objective</Th>
            <Th>Tier 1 burn (short / long)</Th>
            <Th>Tier 1 state</Th>
            <Th>Severity</Th>
            <Th numeric>Budget consumed</Th>
          </tr>
        </THead>
        <tbody>
          {after.map((a) => {
            const b = prev.get(a.id)
            const changed = b && b.tier1State !== a.tier1State
            return (
              <Tr key={a.id} className={cn(changed && 'bg-raised')}>
                <Td mono>
                  <Link to={`/incidents/${encodeURIComponent(a.id)}`} className="hover:underline">
                    {a.id}
                  </Link>
                </Td>
                {after.some((x) => x.scenario) && <Td mono>{a.scenario ?? '—'}</Td>}
                <Td mono className="tnum">
                  {b ? fmtObjective(b.objective) : '—'} <ArrowRight className="inline size-3 text-faint" /> {fmtObjective(a.objective)}
                </Td>
                <Td mono className="tnum">
                  {b ? `${burn(b.burnShort)} / ${burn(b.burnLong)}` : '—'} <ArrowRight className="inline size-3 text-faint" /> {burn(a.burnShort)} / {burn(a.burnLong)}
                </Td>
                <Td>
                  <span className="inline-flex items-center gap-1.5">
                    {b && <TierChip state={b.tier1State} />}
                    <ArrowRight className="size-3 text-faint" />
                    <TierChip state={a.tier1State} />
                  </span>
                </Td>
                <Td>
                  <span className="inline-flex items-center gap-1.5">
                    {b && <SevBadge severity={b.severity} />}
                    <ArrowRight className="size-3 text-faint" />
                    <SevBadge severity={a.severity} />
                  </span>
                </Td>
                <Td numeric>
                  {b ? pctValue(b.consumedPct) : '—'} → {pctValue(a.consumedPct)}
                </Td>
              </Tr>
            )
          })}
        </tbody>
      </Table>
    </Panel>
  )
}

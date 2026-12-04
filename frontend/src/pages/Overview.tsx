import { FlaskConical, Siren } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { useIncidents, useServices } from '@/api/hooks'
import type { IncidentListItem } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { LifecycleStatus, SevBadge, TierChip } from '@/components/ops/badges'
import { Table, THead, Td, Th, Tr } from '@/components/ops/DataTable'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { Button } from '@/components/ui/button'
import { bstTime, burn, count, pct, pctValue } from '@/lib/format'
import { bySeverity, isOpen, tier1 } from '@/lib/incident'
import { isReadOnly } from '@/lib/roles'
import { useOps } from '@/state/ops'

function nextStep(i: IncidentListItem): string {
  switch (i.status) {
    case 'AWAITING_APPROVAL':
      return 'Owner approval'
    case 'NEEDS_REVIEW':
      return 'Review attribution'
    case 'ESCALATED':
      return 'Escalated to human'
    case 'VERIFYING':
      return 'Verify recovery'
    case 'RESOLVED':
      return '—'
    default:
      return 'Sardar analysing'
  }
}

export function OverviewPage() {
  const incidents = useIncidents()
  const services = useServices()
  const navigate = useNavigate()
  const { autonomy, killSwitch, role } = useOps()
  const manager = isReadOnly(role)

  const list = incidents.data ?? []
  const open = list.filter(isOpen).sort(bySeverity)
  const top = open.find((i) => i.indicator)
  const ind = top?.indicator
  const t1 = top ? tier1(top) : undefined
  const sevCounts = ['SEV-1', 'SEV-2', 'SEV-3', 'UNATTRIBUTED']
    .map((s) => [s, open.filter((i) => i.severity.level === s).length] as const)
    .filter(([, n]) => n > 0)
  const awaiting = open.filter((i) => i.status === 'AWAITING_APPROVAL').length

  // latest open incident per service (exact service name from indicator.service)
  const byService = new Map<string, IncidentListItem>()
  for (const i of open) if (i.indicator && !byService.has(i.indicator.service)) byService.set(i.indicator.service, i)

  return (
    <Page
      hint={['D1 · R1 · R3', 'Every incident ranked by severity with its user-visible burn, not the raw dashboard rate. Inject a scenario to start.']}
      title="Overview"
      actions={
        <Link to="/lab">
          <Button variant="primary">
            <FlaskConical /> Inject scenario
          </Button>
        </Link>
      }
    >
      <KPIStrip className="grid-cols-6">
        <KPI
          label="Edge availability (SLI)"
          value={pct(ind?.user_visible.sli)}
          tone={t1?.state === 'FIRING' ? 'crit' : 'default'}
          sub={ind ? `objective ${pct(ind.objective, 1)} · ${ind.single_window.window} · ${top!.id}` : 'no open incident'}
        />
        <KPI label="Error budget remaining" value={pctValue(ind?.budget.remaining_pct)} sub={ind ? `${count(ind.budget.consumed_failures)} of ${count(ind.budget.allowed_failures)} used` : '—'} />
        <KPI
          label="Burn (short / long)"
          value={t1 ? `${burn(t1.burn_short)} / ${burn(t1.burn_long)}` : '—'}
          tone={t1?.state === 'FIRING' ? 'crit' : 'default'}
          sub={t1 ? `tier 1 · ${t1.short} / ${t1.long} · threshold ${burn(t1.factor)}` : '—'}
        />
        <KPI label="Active incidents" value={open.length} sub={sevCounts.length ? sevCounts.map(([s, n]) => `${n} ${s}`).join(' · ') : 'none'} />
        <KPI label="Awaiting approval" value={awaiting} tone={awaiting ? 'human' : 'default'} sub="actions held for an Owner" />
        <KPI label="Agent" value={<span className="font-mono">{autonomy}</span>} tone={killSwitch ? 'crit' : 'default'} sub={killSwitch ? 'kill switch ON' : 'kill switch off'} />
      </KPIStrip>

      {manager && <BudgetPanel items={list} />}

      <div className="grid grid-cols-12 gap-3">
        <Panel title="Services" className="col-span-8" bodyClassName="p-0">
          {services.isLoading ? (
            <div className="p-3">
              <SkeletonRows />
            </div>
          ) : services.error ? (
            <div className="p-3">
              <ErrorState error={services.error} />
            </div>
          ) : (
            <Table>
              <THead>
                <tr>
                  <Th>Service</Th>
                  <Th>Owner</Th>
                  <Th>Edge path</Th>
                  <Th numeric>SLI</Th>
                  <Th numeric>Budget left</Th>
                  <Th numeric>Burn 5m / 1h</Th>
                  <Th>Tier 1</Th>
                  <Th numeric>Open</Th>
                </tr>
              </THead>
              <tbody>
                {(services.data ?? []).map((s) => {
                  const inc = byService.get(s.name)
                  const t = inc ? tier1(inc) : undefined
                  const openCount = open.filter((i) => i.indicator?.service === s.name).length
                  return (
                    <Tr key={s.name} onClick={inc ? () => navigate(`/incidents/${inc.id}`) : undefined}>
                      <Td mono>{s.name}</Td>
                      <Td className="text-muted">{s.owner ?? '—'}</Td>
                      <Td className="text-muted">{s.edge_path ? 'edge' : s.edge_path === false ? 'internal metrics only' : '—'}</Td>
                      <Td numeric>{inc?.indicator ? pct(inc.indicator.user_visible.sli) : '—'}</Td>
                      <Td numeric>{inc?.indicator ? pctValue(inc.indicator.budget.remaining_pct) : '—'}</Td>
                      <Td numeric>{t ? `${burn(t.burn_short)} / ${burn(t.burn_long)}` : '—'}</Td>
                      <Td>{t ? <TierChip state={t.state} /> : <span className="text-faint">—</span>}</Td>
                      <Td numeric>{openCount || '—'}</Td>
                    </Tr>
                  )
                })}
              </tbody>
            </Table>
          )}
        </Panel>
        <Panel title="Alerts" className="col-span-4">
          {open.filter((i) => tier1(i)?.state === 'FIRING').length === 0 ? (
            <EmptyState>No burn-rate alert firing.</EmptyState>
          ) : (
            <ul className="space-y-2">
              {open
                .filter((i) => tier1(i)?.state === 'FIRING')
                .map((i) => (
                  <li key={i.id} className="flex items-start gap-2">
                    <TierChip state="FIRING" />
                    <div className="min-w-0 type-sm">
                      <div>
                        Page burn threshold crossed · <span className="font-mono">{i.indicator?.service}</span>
                      </div>
                      <div className="text-muted font-mono">
                        {i.id} · {bstTime(i.decision_time)}
                      </div>
                    </div>
                  </li>
                ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel title="Active incidents" bodyClassName="p-0">
        <IncidentTable items={open} loading={incidents.isLoading} error={incidents.error} />
      </Panel>

      {!manager && <BudgetPanel items={list} />}
    </Page>
  )
}

/** Error budget per incident (T2-Z2 manager view). Read-only: every figure comes from the indicator. */
function BudgetPanel({ items }: { items: IncidentListItem[] }) {
  const navigate = useNavigate()
  const rows = items.filter((i) => i.indicator).sort((a, b) => b.indicator!.budget.consumed_pct - a.indicator!.budget.consumed_pct)
  return (
    <Panel title="Error budget by incident" bodyClassName="p-0">
      {rows.length === 0 ? (
        <EmptyState>No incident has consumed budget.</EmptyState>
      ) : (
        <Table>
          <THead>
            <tr>
              <Th>Incident</Th>
              <Th>SEV</Th>
              <Th>Service</Th>
              <Th numeric>Failures charged</Th>
              <Th numeric>Allowed ({rows[0].indicator!.objective * 100}%)</Th>
              <Th>Consumed</Th>
              <Th numeric>Remaining</Th>
            </tr>
          </THead>
          <tbody>
            {rows.map((i) => {
              const b = i.indicator!.budget
              const used = Math.min(100, Math.max(0, b.consumed_pct))
              return (
                <Tr key={i.id} onClick={() => navigate(`/incidents/${i.id}`)}>
                  <Td mono>
                    {i.id}
                    {(i as { scenario?: string }).scenario && <span className="text-faint"> · {(i as { scenario?: string }).scenario}</span>}
                  </Td>
                  <Td>
                    <SevBadge severity={i.severity} />
                  </Td>
                  <Td mono className="text-muted">
                    {i.indicator!.service}
                  </Td>
                  <Td numeric>{count(b.consumed_failures)}</Td>
                  <Td numeric className="text-muted">
                    {count(b.allowed_failures)}
                  </Td>
                  <Td>
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 w-32 rounded-sm bg-raised overflow-hidden" role="meter" aria-valuenow={used} aria-valuemin={0} aria-valuemax={100} aria-label={`${i.id} budget consumed`}>
                        <div className="h-full bg-accent" style={{ width: `${Math.max(used, 0.5)}%` }} />
                      </div>
                      <span className="type-sm tnum">{pctValue(b.consumed_pct)}</span>
                    </div>
                  </Td>
                  <Td numeric>{pctValue(b.remaining_pct)}</Td>
                </Tr>
              )
            })}
          </tbody>
        </Table>
      )}
    </Panel>
  )
}

export function IncidentTable({ items, loading, error }: { items: IncidentListItem[]; loading?: boolean; error?: unknown }) {
  const navigate = useNavigate()
  if (loading)
    return (
      <div className="p-3">
        <SkeletonRows />
      </div>
    )
  if (error)
    return (
      <div className="p-3">
        <ErrorState error={error} />
      </div>
    )
  if (items.length === 0)
    return (
      <EmptyState
        icon={Siren}
        action={
          <Link to="/lab">
            <Button size="sm">Open Scenario Lab</Button>
          </Link>
        }
      >
        No incidents. Inject a scenario from Scenario Lab.
      </EmptyState>
    )
  return (
    <Table>
      <THead>
        <tr>
          <Th>ID</Th>
          <Th>Title</Th>
          <Th>SEV</Th>
          <Th>Status</Th>
          <Th>Service</Th>
          <Th>Decision time</Th>
          <Th>Next step</Th>
        </tr>
      </THead>
      <tbody>
        {items.map((i) => (
          <Tr key={i.id} onClick={() => navigate(`/incidents/${encodeURIComponent(i.id)}`)}>
            <Td mono>{i.id}</Td>
            <Td className="max-w-[420px] truncate">{i.title}</Td>
            <Td>
              <SevBadge severity={i.severity} />
            </Td>
            <Td>
              <LifecycleStatus status={i.status} />
            </Td>
            <Td mono className="text-muted">{i.indicator?.service ?? '—'}</Td>
            <Td mono className="text-muted">{bstTime(i.decision_time)}</Td>
            <Td className="text-muted">{nextStep(i)}</Td>
          </Tr>
        ))}
      </tbody>
    </Table>
  )
}

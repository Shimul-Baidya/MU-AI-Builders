import { useNavigate } from 'react-router'
import { useIncidents, useServices } from '@/api/hooks'
import type { Incident, Service } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { SevBadge } from '@/components/ops/badges'
import { Table, THead, Td, Th, Tr } from '@/components/ops/DataTable'
import { Panel } from '@/components/ops/Panel'
import { ErrorState, SkeletonRows } from '@/components/ops/states'
import { chosenCandidate, isOpen, ownerOf } from '@/lib/incident'
import { cn } from '@/lib/utils'

const SEV_RANK: Record<string, number> = { 'SEV-1': 0, 'SEV-2': 1, UNATTRIBUTED: 2, 'SEV-3': 3 }

interface Row {
  svc: Service & { objective?: number }
  failing: Partial<Incident>[]
  cause: Partial<Incident>[]
}

function Lane({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <div>
      <div className="eyebrow text-[10px] mb-1">{title}</div>
      <div className="flex flex-wrap gap-1.5">
        {rows.map((r) => (
          <div
            key={r.svc.name}
            className={cn(
              'rounded border bg-raised px-2 py-1 min-w-[140px]',
              r.cause.length ? 'border-warn border-dashed' : r.failing.length ? 'border-crit/70' : 'border-line',
            )}
          >
            <div className="font-mono text-[12px]">{r.svc.name}</div>
            <div className={cn('type-sm', r.cause.length ? 'text-warn' : r.failing.length ? 'text-crit' : 'text-faint')}>
              {r.cause.length ? `cause in ${r.cause.length}` : r.failing.length ? `failing in ${r.failing.length}` : 'healthy'}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

/** Service directory with blast-radius roles: where errors are seen vs which service's object was the cause. */
export function ServicesPage() {
  const services = useServices()
  const incidents = useIncidents()
  const navigate = useNavigate()
  const open = ((incidents.data ?? []) as Partial<Incident>[]).filter((i) => isOpen(i as Incident))
  const rows: Row[] = (services.data ?? []).map((svc) => ({
    svc,
    failing: open.filter((i) => i.indicator?.service === svc.name),
    cause: open.filter((i) => i.candidates && ownerOf(chosenCandidate(i as Incident)?.object, services.data)?.name === svc.name),
  }))
  const worst = (list: Partial<Incident>[]) => [...list].sort((a, b) => (SEV_RANK[a.severity!.level] ?? 9) - (SEV_RANK[b.severity!.level] ?? 9))[0]
  if (services.error) return <Page title="Services" hint={['R3', 'Service directory with owners and edge-path membership, read from the environment, never hard-coded.']}><ErrorState error={services.error} /></Page>
  return (
    <Page title="Services">
      <Panel title="Request path">
        {services.isLoading ? (
          <SkeletonRows rows={2} />
        ) : (
          <div className="space-y-3">
            <Lane title="On the edge path (user-visible SLI)" rows={rows.filter((r) => r.svc.edge_path)} />
            <Lane title="Off the edge path (internal metrics only)" rows={rows.filter((r) => r.svc.edge_path === false)} />
          </div>
        )}
      </Panel>
      <Panel title="Directory" bodyClassName="p-0">
        <Table>
          <THead>
            <tr>
              <Th>Service</Th>
              <Th>Owner</Th>
              <Th>Edge path</Th>
              <Th numeric>Objective</Th>
              <Th>Errors seen in</Th>
              <Th>Attributed cause in</Th>
            </tr>
          </THead>
          <tbody>
            {rows.map((r) => {
              const w = worst(r.failing)
              return (
                <Tr key={r.svc.name} onClick={w ? () => navigate(`/incidents/${w.id}`) : undefined}>
                  <Td mono>{r.svc.name}</Td>
                  <Td className="text-muted">{r.svc.owner ?? '—'}</Td>
                  <Td className="text-muted">{r.svc.edge_path ? 'edge' : 'internal'}</Td>
                  <Td numeric>{r.svc.objective != null ? `${(r.svc.objective * 100).toFixed(1)}%` : '—'}</Td>
                  <Td>
                    {w ? (
                      <span className="inline-flex items-center gap-1.5">
                        <SevBadge severity={w.severity!} />
                        <span className="type-sm text-muted">{r.failing.length} open</span>
                      </span>
                    ) : (
                      <span className="text-faint">—</span>
                    )}
                  </Td>
                  <Td>{r.cause.length ? <span className="type-sm text-warn">{r.cause.length} incident{r.cause.length > 1 ? 's' : ''}</span> : <span className="text-faint">—</span>}</Td>
                </Tr>
              )
            })}
          </tbody>
        </Table>
      </Panel>
    </Page>
  )
}

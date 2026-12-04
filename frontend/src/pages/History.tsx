import { Download } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError } from '@/api/client'
import { useHistory, useIncidents } from '@/api/hooks'
import type { HistoryEvent } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { LifecycleStatus, SevBadge } from '@/components/ops/badges'
import { Table, THead, Td, Th, Tr } from '@/components/ops/DataTable'
import { Panel } from '@/components/ops/Panel'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { Timeline } from '@/components/ops/Timeline'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { bstDateTime } from '@/lib/format'

const MACHINE = new Set(['agent', 'guard', 'system'])
type ActorFilter = 'all' | 'human' | 'machine'

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  URL.revokeObjectURL(url)
}

const cell = (v: unknown) => (v == null ? '' : typeof v === 'string' ? v : JSON.stringify(v)).replace(/\|/g, '\\|')

function toMarkdown(entityId: string, events: HistoryEvent[]) {
  const rows = events.map((e) => `| ${e.seq ?? ''} | ${bstDateTime(e.ts)} | \`${e.type}\` | ${cell(e.actor)} | ${cell(e.role)} | ${cell(e.reason)} | ${cell(e.before)} → ${cell(e.after)} |`)
  return [`# History ${entityId}`, '', '| # | Time (BST) | Event | Actor | Role | Note | Before → After |', '|---|---|---|---|---|---|---|', ...rows, ''].join('\n')
}

/** S8 Audit History: append-only event stream with actor, role and before/after. Read-only for every role. */
export function HistoryPage() {
  const { entityId } = useParams()
  return entityId ? <EntityHistory entityId={entityId} /> : <HistoryIndex />
}

function HistoryIndex() {
  const incidents = useIncidents()
  return (
    <Page title="Audit History">
      <Panel title="Incidents" bodyClassName="p-0">
        {incidents.isLoading ? (
          <SkeletonRows rows={5} />
        ) : incidents.error ? (
          <ErrorState error={incidents.error} />
        ) : (incidents.data ?? []).length === 0 ? (
          <EmptyState>No incidents yet. Inject a scenario from Scenario Lab.</EmptyState>
        ) : (
          <Table>
            <THead>
              <tr>
                <Th>Entity</Th>
                <Th>Title</Th>
                <Th>Severity</Th>
                <Th>Status</Th>
                <Th numeric>Events</Th>
              </tr>
            </THead>
            <tbody>
              {(incidents.data ?? []).map((i) => (
                <Tr key={i.id}>
                  <Td mono>
                    <Link to={`/history/${encodeURIComponent(i.id)}`} className="hover:underline">
                      {i.id}
                    </Link>
                  </Td>
                  <Td>{i.title}</Td>
                  <Td>
                    <SevBadge severity={i.severity} />
                  </Td>
                  <Td>
                    <LifecycleStatus status={i.status} />
                  </Td>
                  <Td numeric>{(i as { history_count?: number }).history_count ?? '—'}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        )}
      </Panel>
    </Page>
  )
}

function EntityHistory({ entityId }: { entityId: string }) {
  const h = useHistory(entityId, { refetchInterval: 5000 })
  const [type, setType] = useState('')
  const [actor, setActor] = useState<ActorFilter>('all')
  const events = useMemo(() => h.data ?? [], [h.data])
  const filtered = events.filter(
    (e) =>
      (!type || e.type.includes(type.trim())) &&
      (actor === 'all' || (actor === 'machine' ? MACHINE.has(e.role ?? '') : !MACHINE.has(e.role ?? '') && !!e.actor)),
  )
  return (
    <Page
      title={
        <>
          Audit History · <span className="font-mono">{entityId}</span>
        </>
      }
      actions={
        <>
          <Link to={`/incidents/${encodeURIComponent(entityId)}`} className="type-sm text-muted hover:text-fg mr-2">
            Open incident
          </Link>
          <Button size="sm" disabled={!events.length} onClick={() => download(`${entityId}-history.json`, JSON.stringify(events, null, 2), 'application/json')}>
            <Download /> JSON
          </Button>
          <Button size="sm" disabled={!events.length} onClick={() => download(`${entityId}-history.md`, toMarkdown(entityId, events), 'text/markdown')}>
            <Download /> Markdown
          </Button>
        </>
      }
    >
      <Panel
        title={`${filtered.length} of ${events.length} events · append-only, oldest first`}
        actions={
          <div className="flex items-center gap-2">
            <Input placeholder="event type contains…" value={type} onChange={(e) => setType(e.target.value)} className="h-6 w-48 font-mono text-[12px]" />
            <Select value={actor} onChange={(e) => setActor(e.target.value as ActorFilter)} className="h-6 text-[12px]">
              <option value="all">all actors</option>
              <option value="human">humans</option>
              <option value="machine">agent / guards / system</option>
            </Select>
          </div>
        }
      >
        {h.isLoading ? (
          <SkeletonRows rows={8} />
        ) : h.error ? (
          <>
            <ErrorState error={h.error} />
            {h.error instanceof ApiError && h.error.status === 404 && <p className="type-sm text-muted mt-2">Unknown entity: nothing is mapped to a near match.</p>}
          </>
        ) : filtered.length === 0 ? (
          <EmptyState>No events match.</EmptyState>
        ) : (
          <Timeline events={filtered} newestFirst={false} />
        )}
      </Panel>
    </Page>
  )
}

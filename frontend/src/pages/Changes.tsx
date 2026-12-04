import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useIncidents, useRevisions } from '@/api/hooks'
import type { Incident, Revision } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { Table, THead, Td, Th, Tr } from '@/components/ops/DataTable'
import { Panel } from '@/components/ops/Panel'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { Input } from '@/components/ui/input'
import { ago, bstDateTime } from '@/lib/format'

/** A revision is the attributed cause of an incident when object, field, new value and change id all match. */
function attributedIn(r: Revision, incidents: Partial<Incident>[]) {
  return incidents.filter((inc) => {
    const c = inc.candidates?.find((x) => x.id === inc.attribution?.candidate_id)
    if (!c) return false
    const sameChange = (c.change.sha && c.change.sha === r.sha) || (c.change as { id?: string }).id === r.id || c.evidence.includes(r.id)
    return c.object === r.object && c.field === r.field && c.new === r.new && sameChange
  })
}

/** R10: every change event the platform can see, newest first, with the incidents it was blamed for. */
export function ChangesPage() {
  const revs = useRevisions()
  const incidents = useIncidents()
  const [q, setQ] = useState('')
  const rows = useMemo(() => {
    const list = [...(revs.data ?? [])].sort((a, b) => String(b.committed_at ?? '').localeCompare(String(a.committed_at ?? '')))
    const needle = q.trim().toLowerCase()
    return needle ? list.filter((r) => [r.object, r.field, r.sha, r.author, r.id, r.source].some((v) => String(v ?? '').toLowerCase().includes(needle))) : list
  }, [revs.data, q])
  const incs = (incidents.data ?? []) as Partial<Incident>[]
  return (
    <Page title="Changes" hint={['R10', 'Every recorded configuration change with its source, commit and author, and the incident whose attribution names it.']}>
      <Panel
        title={`${rows.length} change events · git, GitOps, k8s audit, flags`}
        bodyClassName="p-0"
        actions={<Input placeholder="filter object, field, sha, author…" value={q} onChange={(e) => setQ(e.target.value)} className="h-6 w-64 font-mono text-[12px]" />}
      >
        {revs.isLoading ? (
          <div className="p-3">
            <SkeletonRows rows={6} />
          </div>
        ) : revs.error ? (
          <div className="p-3">
            <ErrorState error={revs.error} />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState>No change events{q ? ' match' : ''}.</EmptyState>
        ) : (
          <Table>
            <THead>
              <tr>
                <Th>Committed</Th>
                <Th>Object</Th>
                <Th>Field</Th>
                <Th>Change</Th>
                <Th>Commit</Th>
                <Th>Author</Th>
                <Th>Source</Th>
                <Th>Attributed cause in</Th>
              </tr>
            </THead>
            <tbody>
              {rows.map((r) => {
                const blamed = attributedIn(r, incs)
                return (
                  <Tr key={`${r.id}-${r.sha}`}>
                    <Td mono className="whitespace-nowrap" title={r.committed_at}>
                      {r.committed_at ? bstDateTime(r.committed_at) : '—'}
                      {r.committed_at && <div className="type-sm text-faint">{ago(r.committed_at)}</div>}
                    </Td>
                    <Td mono>{r.object}</Td>
                    <Td mono className="text-muted" title={r.field}>
                      {r.field.split('.').slice(-2).join('.')}
                    </Td>
                    <Td mono className="whitespace-nowrap">
                      <span className="text-crit">{r.old}</span> → <span className="text-ok">{r.new}</span>
                    </Td>
                    <Td mono>
                      {r.sha ?? '—'} <span className="text-faint">{r.id}</span>
                    </Td>
                    <Td className="text-muted">{r.author?.split('@')[0] ?? '—'}</Td>
                    <Td mono className="text-muted">
                      {r.source}
                    </Td>
                    <Td>
                      {blamed.length === 0 ? (
                        <span className="text-faint">—</span>
                      ) : (
                        <span className="flex flex-wrap gap-1">
                          {blamed.map((i) => (
                            <Link key={i.id} to={`/incidents/${encodeURIComponent(i.id!)}`} className="font-mono text-[12px] rounded-sm border border-warn/60 text-warn px-1.5 hover:bg-warn/12">
                              {i.id}
                            </Link>
                          ))}
                        </span>
                      )}
                    </Td>
                  </Tr>
                )
              })}
            </tbody>
          </Table>
        )}
      </Panel>
    </Page>
  )
}

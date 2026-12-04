import { useIncidents } from '@/api/hooks'
import { Page } from '@/components/layout/Page'
import { Panel } from '@/components/ops/Panel'
import { bySeverity } from '@/lib/incident'
import { IncidentTable } from './Overview'

export function IncidentsPage() {
  const q = useIncidents()
  const items = [...(q.data ?? [])].sort(bySeverity)
  return (
    <Page title="Incidents">
      <Panel title={`All incidents · ${items.length}`} bodyClassName="p-0">
        <IncidentTable items={items} loading={q.isLoading} error={q.error} />
      </Panel>
    </Page>
  )
}

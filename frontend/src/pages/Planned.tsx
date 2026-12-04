import { Construction } from 'lucide-react'
import { Page } from '@/components/layout/Page'
import { Panel } from '@/components/ops/Panel'
import { EmptyState } from '@/components/ops/states'

/** Honest placeholder for screens scheduled in later tasks (MASTER_PLAN §6). */
export function PlannedPage({ title, task, scope }: { title: string; task: string; scope: string }) {
  return (
    <Page title={title}>
      <Panel title="Not built yet">
        <EmptyState icon={Construction}>
          Scheduled in <span className="font-mono text-fg">{task}</span>: {scope}
        </EmptyState>
      </Panel>
    </Page>
  )
}

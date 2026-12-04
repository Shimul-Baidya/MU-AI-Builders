import { Bot } from 'lucide-react'
import { useRunAgent } from '@/api/hooks'
import type { Incident } from '@/api/types'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { canOperate } from '@/lib/roles'
import { useOps } from '@/state/ops'

/**
 * "Run agent": POST /incidents/{id}/agent/run {"adapter":"llm"}. The backend answers 202 and records each
 * step as an agent_step event; the trajectory panel polls GET /trajectory and fills in step by step.
 * The agent only reads and proposes: every write it proposes still needs a human approval.
 */
export function RunAgentButton({ inc }: { inc: Incident }) {
  const { role, actor, apiRole } = useOps()
  const run = useRunAgent(inc.id)
  if (inc.agent?.takeover || ['RESOLVED', 'CLOSED'].includes(inc.status)) return null
  const go = async () => {
    try {
      const r = await run.mutateAsync({ adapter: 'llm', actor, role: apiRole })
      toastOk('Agent started', `${(r as { run_id?: string })?.run_id ?? 'run'} · steps appear in the trajectory as they are recorded`)
    } catch (e) {
      toastError(e)
    }
  }
  return (
    <Button size="sm" variant="secondary" disabled={!canOperate(role) || run.isPending} onClick={go} data-testid="run-agent" title="Run the bounded agent (reads and proposes only; writes still need a human)">
      <Bot /> {run.isPending ? 'Starting…' : 'Run agent'}
    </Button>
  )
}

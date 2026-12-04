import { Gauge } from 'lucide-react'
import type { Incident, PlanAction } from '@/api/types'
import { isEscalation } from '@/lib/incident'
import { useOps } from '@/state/ops'

const RANK: Record<string, number> = { L0: 0, L1: 1, L2: 2, L3: 3 }
const MEANING: Record<string, string> = { L0: 'observe only', L1: 'suggest', L2: 'act with approval', L3: 'act within guardrails' }

/** Makes the autonomy rule visible: what the action needs, what is in effect, and what a level change would do. */
export function AutonomyLine({ inc, action }: { inc: Incident; action: PlanAction }) {
  const { killSwitch } = useOps()
  if (!['HELD', 'PROPOSED', 'READY', 'APPROVED'].includes(action.state) || isEscalation(action)) return null
  const need = String(action.autonomy_required)
  const eff = killSwitch ? 'L0' : inc.agent.takeover ? 'L0' : String(inc.agent.autonomy)
  const others = action.safety.filter((g) => g.result !== 'PASS' && g.guard !== 'AutonomyGuard' && g.guard !== 'ApprovalGuard')
  const refused = action.safety.some((g) => g.result === 'REFUSE')
  const enough = (RANK[eff] ?? 0) >= (RANK[need] ?? 9)

  let text: string
  if (refused) text = 'Refused by a guard: no autonomy level can run it.'
  else if (killSwitch) text = 'Kill switch is on: everything is held at L0.'
  else if (inc.agent.takeover) text = `A human took over: the agent will not run it at any level.`
  else {
    const also = others.length ? ` ${others.map((g) => g.guard).join(' + ')} also holds it.` : ''
    if (!enough) text = `AutonomyGuard holds it: needs ${need} (${MEANING[need] ?? need}).${also}`
    else if (eff === 'L3') text = others.length ? `L3 allows the agent to run it, but${also.replace(' also', '')}` : 'L3: the agent runs it within guardrails, no approval needed.'
    else text = `${eff} allows it with a human approval. At L3 the agent runs it itself.${also}`
  }

  return (
    <div className="flex items-start gap-1.5 type-sm text-muted" data-testid="autonomy-line">
      <Gauge className="size-3.5 mt-0.5 shrink-0" aria-hidden />
      <span>
        <span className="font-mono text-fg">
          {need} needed · {eff} now
        </span>{' '}
        · {text}
      </span>
    </div>
  )
}

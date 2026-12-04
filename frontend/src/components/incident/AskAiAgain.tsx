import { Sparkles } from 'lucide-react'
import { useExplain } from '@/api/hooks'
import type { Incident } from '@/api/types'
import { toastError, toastInfo, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { adapterInfo } from '@/lib/ai'
import { canOperate } from '@/lib/roles'
import { useOps } from '@/state/ops'

/** POST /incidents/{id}/explain (no body): run the AI step again. The answer replaces attribution.ai; rules still decide. */
export function AskAiAgain({ inc }: { inc: Incident }) {
  const { role } = useOps()
  const explain = useExplain(inc.id)
  const gate = canOperate(role)
  const run = async () => {
    try {
      const ai = await explain.mutateAsync()
      const info = adapterInfo(ai?.adapter)
      if (info.kind === 'llm') toastOk('AI analysis updated', `${info.label}${ai?.review_requested ? ' · human review requested' : ''}`)
      else toastInfo(`AI answered with ${info.label}`, info.detail ?? 'rules text kept; the model was not used')
    } catch (e) {
      toastError(e)
    }
  }
  return (
    <Button size="sm" variant="ghost" loading={explain.isPending} disabled={!gate.allowed} disabledReason={gate.reason} onClick={run} title="POST /incidents/{id}/explain: ask the model again">
      <Sparkles /> Ask AI again
    </Button>
  )
}

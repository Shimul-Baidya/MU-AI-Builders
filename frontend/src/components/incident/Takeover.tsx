import { Hand } from 'lucide-react'
import { useState } from 'react'
import { useTakeover } from '@/api/hooks'
import type { Incident } from '@/api/types'
import { StatusChip } from '@/components/ops/StatusChip'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Label, Textarea } from '@/components/ui/input'
import { bstTime } from '@/lib/format'
import { canOperate } from '@/lib/roles'
import { useOps } from '@/state/ops'

/** "Take over": a human stops the agent on this incident. Recorded as a `takeover` event with person, role, time and rationale. */
export function TakeoverButton({ inc }: { inc: Incident }) {
  const { role, actor, apiRole } = useOps()
  const takeover = useTakeover(inc.id)
  const [open, setOpen] = useState(false)
  const [rationale, setRationale] = useState('')
  const gate = canOperate(role)
  const held = inc.agent.takeover

  if (held)
    return (
      <StatusChip tone="human" icon={Hand}>
        human in control · {held.actor.split('@')[0]} {bstTime(held.ts)}
      </StatusChip>
    )
  if (['RESOLVED', 'CLOSED'].includes(inc.status)) return null

  const submit = async () => {
    try {
      await takeover.mutateAsync({ actor, role: apiRole, rationale: rationale.trim() })
      toastOk('You have taken over', 'the agent stops at its next step · every action now needs a human')
      setOpen(false)
    } catch (e) {
      toastError(e)
    }
  }

  return (
    <>
      <Button size="sm" variant="secondary" disabled={!gate.allowed} disabledReason={gate.reason} onClick={() => setOpen(true)} title="Stop the agent on this incident">
        <Hand /> Take over
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={`Take over ${inc.id}`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" loading={takeover.isPending} disabled={!rationale.trim()} disabledReason="Rationale is required" onClick={submit}>
              Take over
            </Button>
          </>
        }
      >
        <p className="type-sm text-muted">
          The agent stops at its next step and proposes nothing further on this incident. Plan, approvals and history stay as they are. Autonomy for this incident drops
          to L0 (from <span className="font-mono text-fg">{inc.agent.autonomy}</span>).
        </p>
        <label className="block">
          <Label>Rationale (required, stored in history)</Label>
          <Textarea value={rationale} onChange={(e) => setRationale(e.target.value)} rows={3} className="w-full" />
        </label>
      </Dialog>
    </>
  )
}

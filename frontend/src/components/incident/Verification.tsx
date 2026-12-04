import { CircleCheckBig } from 'lucide-react'
import { useState } from 'react'
import { useClose, useSloConfig, useVerify } from '@/api/hooks'
import type { Incident } from '@/api/types'
import { Panel } from '@/components/ops/Panel'
import { EmptyState } from '@/components/ops/states'
import { toastError, toastOk } from '@/components/ops/toast'
import { VerifyChart } from '@/components/ops/VerifyChart'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Label, Textarea } from '@/components/ui/input'
import { count, pctValue } from '@/lib/format'
import { isRecovered, type PrimaryStep } from '@/lib/incident'
import { canClose, canOperate } from '@/lib/roles'
import { useOps } from '@/state/ops'

export function useHoldMinutes() {
  const cfg = useSloConfig()
  return Number((cfg.data?.verification as { hold_minutes?: number } | undefined)?.hold_minutes ?? 5)
}

/** S2 §7: indicator vs objective with the hold period shaded; Cause removed and Symptom resolved recorded separately. */
export function VerificationPanel({ inc, primary }: { inc: Incident; primary: PrimaryStep }) {
  const { role, actor } = useOps()
  const gate = canOperate(role)
  const verify = useVerify(inc.id)
  const hold = useHoldMinutes()
  const v = inc.verification
  const ran = v.cause_removed != null || v.symptom_resolved != null || v.series.length > 0
  const canRun = inc.status === 'VERIFYING' && v.symptom_resolved == null

  const run = async () => {
    try {
      await verify.mutateAsync({ actor })
      toastOk('Verification recorded', `POST /incidents/${inc.id}/verification`)
    } catch (e) {
      toastError(e)
    }
  }

  return (
    <Panel
      id="verification"
      title="Verification"
      actions={
        canRun && (
          <Button size="sm" variant={primary?.kind === 'verify' ? 'primary' : 'secondary'} loading={verify.isPending} disabled={!gate.allowed} disabledReason={gate.reason} onClick={run}>
            Run verification
          </Button>
        )
      }
    >
      {!ran ? (
        <EmptyState>{canRun ? `Action executed. Run verification: the SLI must stay at or above the objective for ${hold} min.` : 'Verification runs after an action is executed.'}</EmptyState>
      ) : (
        <>
          <VerifyChart verification={v} objective={inc.indicator.objective} holdMinutes={hold} />
          {v.cause_removed === true && v.symptom_resolved === false && (
            <p className="mt-2 type-sm text-crit">Cause removed but the symptom persists. No second revert: the next step is a held, different action or escalation.</p>
          )}
        </>
      )}
    </Panel>
  )
}

/** Close incident: disabled with the reason until verification is recorded. The dialog shows budget consumed. */
export function CloseIncidentButton({ inc, primary }: { inc: Incident; primary: PrimaryStep }) {
  const { role, actor, roleLabel, apiRole } = useOps()
  const gate = canClose(role)
  const close = useClose(inc.id)
  const [open, setOpen] = useState(false)
  const [rationale, setRationale] = useState('')
  if (inc.status === 'RESOLVED') return null
  const recovered = isRecovered(inc)
  const v = inc.verification
  const reason = !recovered
    ? `Verification required: cause removed ${v.cause_removed === true ? 'yes' : 'not recorded'}, symptom resolved ${v.symptom_resolved === true ? 'yes' : v.symptom_resolved === false ? 'no' : 'not recorded'}`
    : gate.reason
  const b = inc.indicator.budget

  const submit = async () => {
    try {
      await close.mutateAsync({ actor, role: apiRole, rationale: rationale.trim() })
      toastOk(`${inc.id} resolved`, `POST /incidents/${inc.id}/closure`)
      setOpen(false)
    } catch (e) {
      toastError(e)
    }
  }

  return (
    <>
      <Button size="sm" variant={primary?.kind === 'close' ? 'primary' : 'secondary'} disabled={!recovered || !gate.allowed} disabledReason={reason} onClick={() => setOpen(true)}>
        <CircleCheckBig /> Close incident
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={`Close ${inc.id}`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" loading={close.isPending} disabled={!rationale.trim()} disabledReason="Rationale is required" onClick={submit}>
              Close as RESOLVED
            </Button>
          </>
        }
      >
        <dl className="grid grid-cols-[160px_1fr] gap-y-1 type-sm">
          <dt className="text-muted">Cause removed</dt>
          <dd className="text-ok">yes</dd>
          <dt className="text-muted">Symptom resolved</dt>
          <dd className="text-ok">yes</dd>
          <dt className="text-muted">Budget consumed</dt>
          <dd className="tnum">
            {count(b.consumed_failures)} of {count(b.allowed_failures)} failures ({pctValue(b.consumed_pct)})
          </dd>
          <dt className="text-muted">Closed by</dt>
          <dd>
            {actor} · {roleLabel}
          </dd>
        </dl>
        <label className="block">
          <Label>Closure note (required)</Label>
          <Textarea value={rationale} onChange={(e) => setRationale(e.target.value)} rows={3} className="w-full" />
        </label>
        <p className="type-sm text-muted">The closure is appended to history. Reopening later keeps this record.</p>
      </Dialog>
    </>
  )
}

import { useState } from 'react'
import { useAttributionDecision } from '@/api/hooks'
import type { AttributionDecisionRequest, Incident } from '@/api/types'
import { HumanStamp } from '@/components/ops/HumanStamp'
import { FieldDiff } from '@/components/ops/refs'
import { StatusChip } from '@/components/ops/StatusChip'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Input, Label, Textarea } from '@/components/ui/input'
import { chosenCandidate } from '@/lib/incident'
import { canReviewAttribution } from '@/lib/roles'
import { useOps } from '@/state/ops'

const VERB: Record<string, { label: string; tone: 'ok' | 'human' | 'crit' }> = {
  confirm: { label: 'Confirmed', tone: 'ok' },
  correct: { label: 'Corrected', tone: 'human' },
  decline: { label: 'Declined', tone: 'crit' },
}

/** The human decision already recorded on the attribution, if any. */
export function HumanDecision({ inc }: { inc: Incident }) {
  const h = inc.attribution.human
  if (!h.decision) return null
  const v = VERB[h.decision] ?? { label: h.decision, tone: 'human' as const }
  return (
    <div className="rounded border border-line bg-raised px-2 py-1.5 space-y-1">
      <div className="flex items-center gap-2 flex-wrap">
        <StatusChip tone={v.tone}>{v.label}</StatusChip>
        <HumanStamp actor={h.actor} role={h.role} ts={h.ts} rationale={h.rationale} />
      </div>
      {h.correction && (
        <div className="space-y-1">
          <div className="font-mono text-[12px]">
            {h.correction.object_kind}/{h.correction.object_name}
            {h.correction.change_event && <span className="text-muted"> · {h.correction.change_event}</span>}
          </div>
          <FieldDiff field={h.correction.field} from={h.correction.previous_value} to={h.correction.current_value} />
          <p className="type-sm text-muted">Stored as a correction (feeds Learn calibration). The agent's original attribution stays in history.</p>
        </div>
      )}
    </div>
  )
}

/** Confirm / Correct / Decline (Service owner). Correct opens an inline form. */
export function AttributionReview({ inc }: { inc: Incident }) {
  const { role, actor, apiRole } = useOps()
  const gate = canReviewAttribution(role)
  const mut = useAttributionDecision(inc.id)
  const [mode, setMode] = useState<null | 'correct' | 'decline'>(null)
  const chosen = chosenCandidate(inc)
  const ruledOut = inc.ruled_out.map((r) => `${r.what}: ${r.why}`)

  const send = async (body: Omit<AttributionDecisionRequest, 'actor' | 'role'>, label: string) => {
    try {
      await mut.mutateAsync({ ...body, actor, role: apiRole })
      toastOk(`Attribution ${label}`, `POST /incidents/${inc.id}/attribution`)
      setMode(null)
    } catch (e) {
      toastError(e)
    }
  }

  return (
    <div className="space-y-2">
      <HumanDecision inc={inc} />
      <div className="flex gap-2">
        <Button size="sm" disabled={!gate.allowed} disabledReason={gate.reason} loading={mut.isPending && mode === null} onClick={() => send({ decision: 'confirm', ruled_out: ruledOut }, 'confirmed')}>
          Confirm
        </Button>
        <Button size="sm" variant="ghost" disabled={!gate.allowed} disabledReason={gate.reason} onClick={() => setMode(mode === 'correct' ? null : 'correct')}>
          Correct
        </Button>
        <Button size="sm" variant="ghost" disabled={!gate.allowed} disabledReason={gate.reason} onClick={() => setMode(mode === 'decline' ? null : 'decline')}>
          Decline
        </Button>
      </div>
      {mode === 'correct' && chosen && (
        <CorrectForm
          defaults={{
            object_kind: chosen.object.split('/')[0] ?? '',
            object_name: chosen.object.split('/').slice(1).join('/'),
            field: chosen.field,
            previous_value: chosen.old,
            current_value: chosen.new,
            change_event: chosen.change.sha ?? '',
          }}
          ruledOut={ruledOut}
          loading={mut.isPending}
          onCancel={() => setMode(null)}
          onSubmit={(b) => send({ decision: 'correct', ...b }, 'corrected')}
        />
      )}
      {mode === 'decline' && (
        <DeclineForm loading={mut.isPending} onCancel={() => setMode(null)} onSubmit={(rationale) => send({ decision: 'decline', ruled_out: ruledOut, rationale }, 'declined')} />
      )}
    </div>
  )
}

type CorrectBody = Required<Pick<AttributionDecisionRequest, 'object_kind' | 'object_name' | 'field' | 'previous_value' | 'current_value' | 'change_event'>>

function CorrectForm({
  defaults,
  ruledOut,
  loading,
  onCancel,
  onSubmit,
}: {
  defaults: CorrectBody
  ruledOut: string[]
  loading: boolean
  onCancel: () => void
  onSubmit: (b: CorrectBody & { ruled_out: string[]; rationale: string }) => void
}) {
  const [f, setF] = useState(defaults)
  const [ro, setRo] = useState(ruledOut.join('\n'))
  const [rationale, setRationale] = useState('')
  const field = (k: keyof CorrectBody, label: string) => (
    <label className="block">
      <Label>{label}</Label>
      <Input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} className="w-full font-mono" />
    </label>
  )
  const valid = f.object_kind && f.object_name && f.field && f.previous_value && f.current_value && rationale.trim()
  return (
    <div className="rounded border border-line-strong p-2 space-y-2">
      <div className="eyebrow text-[10px]">Correct the attribution</div>
      <div className="grid grid-cols-2 gap-2">
        {field('object_kind', 'Object kind')}
        {field('object_name', 'Object name')}
      </div>
      {field('field', 'Field')}
      <div className="grid grid-cols-3 gap-2">
        {field('previous_value', 'Previous value')}
        {field('current_value', 'Current value')}
        {field('change_event', 'Change event (sha / id)')}
      </div>
      <label className="block">
        <Label>Ruled out (one per line)</Label>
        <Textarea value={ro} onChange={(e) => setRo(e.target.value)} rows={3} className="w-full font-mono text-[12px]" />
      </label>
      <label className="block">
        <Label>Rationale (required)</Label>
        <Textarea value={rationale} onChange={(e) => setRationale(e.target.value)} rows={2} className="w-full" />
      </label>
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          size="sm"
          loading={loading}
          disabled={!valid}
          disabledReason="Object, field, both values and a rationale are required"
          onClick={() => onSubmit({ ...f, ruled_out: ro.split('\n').map((s) => s.trim()).filter(Boolean), rationale: rationale.trim() })}
        >
          Submit correction
        </Button>
      </div>
    </div>
  )
}

function DeclineForm({ loading, onCancel, onSubmit }: { loading: boolean; onCancel: () => void; onSubmit: (rationale: string) => void }) {
  const [rationale, setRationale] = useState('')
  return (
    <div className="rounded border border-line-strong p-2 space-y-2">
      <div className="eyebrow text-[10px]">Decline the attribution</div>
      <p className="type-sm text-muted">Severity becomes UNATTRIBUTED and the incident goes to NEEDS_REVIEW. Nothing is executed.</p>
      <label className="block">
        <Label>Why the evidence does not support this cause (required)</Label>
        <Textarea value={rationale} onChange={(e) => setRationale(e.target.value)} rows={2} className="w-full" />
      </label>
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" variant="danger" loading={loading} disabled={!rationale.trim()} disabledReason="Rationale is required" onClick={() => onSubmit(rationale.trim())}>
          Decline attribution
        </Button>
      </div>
    </div>
  )
}

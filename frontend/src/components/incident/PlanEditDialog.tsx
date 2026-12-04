import { useMemo, useState } from 'react'
import { usePlanEdit } from '@/api/hooks'
import type { Incident, PlanAction } from '@/api/types'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Label, Textarea } from '@/components/ui/input'
import { canonicalJson } from '@/lib/hash'
import { useOps } from '@/state/ops'

type Parsed = { ok: true; value: Record<string, unknown> } | { ok: false; error: string }

function parse(text: string): Parsed {
  try {
    const v = JSON.parse(text)
    if (!v || typeof v !== 'object' || Array.isArray(v)) return { ok: false, error: 'args must be a JSON object' }
    return { ok: true, value: v as Record<string, unknown> }
  } catch (e) {
    return { ok: false, error: (e as Error).message }
  }
}

/** One row per key that differs: removed, added or changed. */
function diffArgs(before: Record<string, unknown>, after: Record<string, unknown>) {
  const keys = [...new Set([...Object.keys(before), ...Object.keys(after)])].sort()
  return keys
    .filter((k) => canonicalJson(before[k]) !== canonicalJson(after[k]))
    .map((k) => ({ key: k, before: k in before ? canonicalJson(before[k]) : null, after: k in after ? canonicalJson(after[k]) : null }))
}

/** Operator edit of an action's args. The server stores it as plan_edited + correction_recorded and re-holds approval. */
export function PlanEditDialog({ open, onClose, inc, action }: { open: boolean; onClose: () => void; inc: Incident; action: PlanAction }) {
  const { actor, apiRole } = useOps()
  const edit = usePlanEdit(inc.id)
  const [text, setText] = useState(() => JSON.stringify(action.args, null, 2))
  const [rationale, setRationale] = useState('')
  const parsed = useMemo(() => parse(text), [text])
  const diff = parsed.ok ? diffArgs(action.args, parsed.value) : []
  const reason = !parsed.ok ? parsed.error : !diff.length ? 'Change at least one argument' : !rationale.trim() ? 'Rationale is required' : undefined

  const submit = async () => {
    if (!parsed.ok || !inc.plan) return
    try {
      await edit.mutateAsync({ plan_id: inc.plan.id, action_id: action.id, args: parsed.value, actor, role: apiRole, rationale: rationale.trim() })
      toastOk(`${action.action} edited`, 'stored as a correction · approval needed for the new args')
      onClose()
    } catch (e) {
      toastError(e)
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Edit ${action.action}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={edit.isPending} disabled={!!reason} disabledReason={reason} onClick={submit}>
            Save edit
          </Button>
        </>
      }
    >
      <p className="type-sm text-muted">
        Target <span className="font-mono text-fg">{action.target}</span>. Saving changes the args hash, so any earlier approval no longer applies and the action is held
        again. The edit is kept as a correction for later incidents.
      </p>
      <label className="block">
        <Label>Args (JSON)</Label>
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={7} className="w-full font-mono text-[12px]" spellCheck={false} />
      </label>
      {!parsed.ok && <div className="type-sm text-crit font-mono">{parsed.error}</div>}
      {parsed.ok && diff.length > 0 && (
        <div>
          <div className="eyebrow text-[10px] mb-1">Diff</div>
          <table className="w-full type-sm font-mono text-[12px] border border-line rounded-sm">
            <tbody>
              {diff.map((d) => (
                <tr key={d.key} className="border-b border-line last:border-0">
                  <td className="px-2 py-1 text-muted w-1/4">{d.key}</td>
                  <td className="px-2 py-1 text-crit line-through break-all">{d.before ?? '—'}</td>
                  <td className="px-2 py-1 text-ok break-all">{d.after ?? '(removed)'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <label className="block">
        <Label>Rationale (required, stored in history)</Label>
        <Textarea value={rationale} onChange={(e) => setRationale(e.target.value)} rows={2} className="w-full" />
      </label>
    </Dialog>
  )
}

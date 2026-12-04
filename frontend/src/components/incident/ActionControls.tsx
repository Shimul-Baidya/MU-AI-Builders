import { Check, Pencil, Play, RotateCw, Undo2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useApproval, useExecuteAction, useHistory, useResume } from '@/api/hooks'
import type { ActionResult, Incident, PlanAction } from '@/api/types'
import { GuardChain } from '@/components/ops/GuardChain'
import { StatusChip, type Tone } from '@/components/ops/StatusChip'
import { toastError, toastInfo, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Label, Textarea } from '@/components/ui/input'
import { bstTime } from '@/lib/format'
import { argsHash, canonicalJson } from '@/lib/hash'
import { isEscalation, rejectionOf, type PrimaryStep } from '@/lib/incident'
import { canApprove, canOperate } from '@/lib/roles'
import { PlanEditDialog } from './PlanEditDialog'
import { useOps } from '@/state/ops'

const STATE_TONE: Record<string, Tone> = { READY: 'neutral', HELD: 'human', PROPOSED: 'neutral', APPROVED: 'ok', EXECUTED: 'ok', REFUSED: 'crit', REJECTED: 'crit' }
const STATE_VERB: Record<string, string> = { READY: 'Ready', HELD: 'Held', PROPOSED: 'Proposed', APPROVED: 'Approved', EXECUTED: 'Executed', REFUSED: 'Refused', REJECTED: 'Rejected' }

export function ActionStateChip({ state }: { state: string }) {
  return <StatusChip tone={STATE_TONE[state] ?? 'neutral'}>{STATE_VERB[state] ?? state}</StatusChip>
}

/** Server hash wins; otherwise sha256 of canonical args (sent verbatim so ApprovalGuard binds to these exact args). */
function useArgsHash(action: PlanAction) {
  const [hash, setHash] = useState<string | null>(action.args_hash ?? null)
  const argsKey = canonicalJson(action.args)
  useEffect(() => {
    if (action.args_hash) return
    let live = true
    argsHash(action.args).then((h) => live && setHash(h))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [argsKey, action.args_hash])
  return action.args_hash ?? hash
}

/** Deterministic key: the same action with the same args always sends the same key, so a double submit replays. */
export const idempotencyKey = (inc: Incident, a: PlanAction, hash: string) => `${inc.id}:${inc.plan?.id}:${a.id}:${hash.slice(0, 12)}`

const isRefused = (a: PlanAction) => a.state === 'REFUSED' || a.safety.some((g) => g.result === 'REFUSE')

interface Props {
  inc: Incident
  action: PlanAction
  primary: PrimaryStep
}

/** Approve / Edit / Reject / Execute for one plan action. Every result is server-confirmed (no optimistic UI). */
export function ActionControls({ inc, action, primary }: Props) {
  const { role, actor, apiRole } = useOps()
  const approval = useApproval(inc.id)
  const exec = useExecuteAction(inc.id)
  const resume = useResume(inc.id)
  const hash = useArgsHash(action)
  const history = useHistory(inc.id)
  const rejection = action.state === 'REJECTED' ? ({ ts: '', type: 'approval_rejected' } as const) : rejectionOf(history.data, action)
  const [dialog, setDialog] = useState<'approve' | 'reject' | 'edit' | 'resume' | null>(null)
  const [result, setResult] = useState<ActionResult | null>(null)

  const approveGate = canApprove(role)
  const operateGate = canOperate(role)
  const refused = isRefused(action)
  const decidable = (action.state === 'HELD' || action.state === 'PROPOSED' || action.state === 'READY') && !refused && !['EXECUTING', 'VERIFYING', 'RESOLVED', 'CLOSED'].includes(inc.status)
  const handedOver = isEscalation(action) && inc.status === 'ESCALATED'
  // An escalated incident must be resumed (ESCALATED → PLANNING) before a human tries an allowed alternative.
  const needsResume = inc.status === 'ESCALATED' && !isEscalation(action) && !isRefused(action) && ['HELD', 'PROPOSED', 'READY', 'APPROVED'].includes(action.state)
  // Once an action is applied the incident is verifying or finished: no new decisions, only the replay demo.
  const frozen = ['EXECUTING', 'VERIFYING', 'RESOLVED', 'CLOSED'].includes(inc.status)
  const done = action.state === 'EXECUTED' || action.state === 'REJECTED' || handedOver || frozen
  const isPrimary = (kind: 'approve' | 'execute') => primary != null && 'actionId' in primary && primary.kind === kind && primary.actionId === action.id

  const run = async () => {
    if (!hash || !inc.plan) return
    try {
      const r = await exec.mutateAsync({ plan_id: inc.plan.id, action_id: action.id, idempotency_key: idempotencyKey(inc, action, hash), actor })
      setResult(r)
      if (r?.replayed) {
        const o = r.original ?? r
        const when = o.executed_at ?? (o as { requested_at?: string; ts?: string }).requested_at ?? (o as { ts?: string }).ts
        toastInfo('action_replayed · original outcome returned · no side effect', `original: ${o.state ?? 'accepted'}${when ? ` at ${bstTime(when)}` : ''}${o.actor ? ` by ${o.actor}` : ''}`)
      }
      else if (r?.state === 'EXECUTED') toastOk(`${action.action} executed`, `POST /incidents/${inc.id}/actions`)
      else toastOk(`${action.action} accepted`, `the worker applies it${r?.state ? ` · state ${r.state}` : ''} · watch the timeline`)
    } catch (e) {
      toastError(e)
    }
  }

  if (rejection)
    return (
      <div className="space-y-1.5" data-testid="action-rejected">
        <ActionStateChip state="REJECTED" />
        <p className="type-sm text-muted">
          Rejected{'actor' in rejection && rejection.actor ? ` by ${rejection.actor}${rejection.role ? ` (${rejection.role})` : ''}` : ''}
          {rejection.ts ? ` at ${bstTime(rejection.ts)}` : ''}
          {'reason' in rejection && rejection.reason ? `: “${rejection.reason}”` : ''}. It is not offered again; a new plan is needed to try it.
        </p>
      </div>
    )

  if (needsResume)
    return (
      <div className="space-y-2">
        <p className="type-sm text-muted">
          The incident is escalated. Resume it (back to PLANNING) to try <span className="font-mono text-fg">{action.action}</span>; the safety chain runs again on approval and execute.
        </p>
        <Button size="sm" variant="primary" disabled={!approveGate.allowed} disabledReason={approveGate.reason} onClick={() => setDialog('resume')}>
          <Undo2 /> Resume to try {action.action}
        </Button>
        <ResumeDialog
          open={dialog === 'resume'}
          onClose={() => setDialog(null)}
          incId={inc.id}
          action={action}
          loading={resume.isPending}
          onSubmit={async (rationale) => {
            try {
              await resume.mutateAsync({ actor, role: apiRole, rationale })
              toastOk(`${inc.id} resumed`, `ESCALATED → PLANNING · next: approve ${action.action}`)
              setDialog(null)
            } catch (e) {
              toastError(e)
            }
          }}
        />
      </div>
    )

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {decidable && (
          <Button
            size="sm"
            variant={isPrimary('approve') ? 'primary' : 'secondary'}
            disabled={!approveGate.allowed || !hash}
            disabledReason={approveGate.reason}
            onClick={() => setDialog('approve')}
          >
            <Check /> Approve
          </Button>
        )}
        {(decidable || (action.state === 'APPROVED' && !done)) && !refused && (
          <Button size="sm" variant="ghost" disabled={!approveGate.allowed} disabledReason={approveGate.reason} onClick={() => setDialog('edit')}>
            <Pencil /> Edit
          </Button>
        )}
        {decidable && (
          <Button size="sm" variant="ghost" disabled={!approveGate.allowed} disabledReason={approveGate.reason} onClick={() => setDialog('reject')}>
            <X /> Reject
          </Button>
        )}
        {!done && (
          <Button
            size="sm"
            variant={isPrimary('execute') ? 'primary' : 'secondary'}
            loading={exec.isPending}
            disabled={!operateGate.allowed || !hash}
            disabledReason={operateGate.reason}
            title="The server runs the safety chain; a held or refused action returns 409 with the reason"
            onClick={run}
          >
            <Play /> Execute
          </Button>
        )}
        {action.state === 'EXECUTED' && hash && (
          <Button size="sm" variant="ghost" loading={exec.isPending} disabled={!operateGate.allowed} disabledReason={operateGate.reason} onClick={run} title="Sends the same idempotency key again">
            <RotateCw /> Re-submit (same key)
          </Button>
        )}
      </div>
      {handedOver && <div className="type-sm text-muted">Already escalated: a human owns this incident. Nothing for the agent to execute.</div>}
      {hash && !handedOver && (
        <div className="type-sm text-faint font-mono break-all">
          idempotency_key {idempotencyKey(inc, action, hash)}
        </div>
      )}
      {result && <ResultLine result={result} />}

      <ApproveDialog
        open={dialog === 'approve'}
        onClose={() => setDialog(null)}
        inc={inc}
        action={action}
        hash={hash}
        loading={approval.isPending}
        onSubmit={async (rationale) => {
          try {
            await approval.mutateAsync({ plan_id: inc.plan!.id, action_id: action.id, decision: 'approve', args_hash: hash!, actor, role: apiRole, rationale })
            toastOk(`${action.action} approved`, `args ${hash!.slice(0, 12)} · ${apiRole}`)
            setDialog(null)
          } catch (e) {
            toastError(e)
          }
        }}
      />
      {dialog === 'edit' && <PlanEditDialog open onClose={() => setDialog(null)} inc={inc} action={action} />}
      <RejectDialog
        open={dialog === 'reject'}
        onClose={() => setDialog(null)}
        action={action}
        loading={approval.isPending}
        onSubmit={async (rationale) => {
          try {
            await approval.mutateAsync({ plan_id: inc.plan!.id, action_id: action.id, decision: 'reject', args_hash: hash!, actor, role: apiRole, rationale })
            toastOk(`${action.action} rejected`)
            setDialog(null)
          } catch (e) {
            toastError(e)
          }
        }}
      />
    </div>
  )
}

const show = (v: unknown) => (v == null ? '—' : typeof v === 'string' ? v : canonicalJson(v))

function ResultLine({ result }: { result: ActionResult }) {
  const r = result.replayed ? (result.original ?? result) : result
  return (
    <div className="rounded border border-line bg-raised px-2 py-1.5 type-sm">
      {result.replayed ? (
        <span className="text-neutral font-semibold">Replayed (no effect)</span>
      ) : (
        <span className="text-ok font-semibold">{r.state === 'EXECUTED' ? 'Executed' : 'Accepted'}</span>
      )}
      <span className="text-muted">
        {' '}
        · {result.replayed ? 'original outcome' : 'outcome'}: <span className="font-mono text-fg">{r.state ?? 'accepted'}</span>
        {r.executed_at && <> at <span className="font-mono">{bstTime(r.executed_at)}</span></>}
        {r.actor && <> by {r.actor}</>}
      </span>
      {(r.before !== undefined || r.after !== undefined) && (
        <div className="font-mono text-[12px] mt-0.5 break-all">
          <span className="text-crit">{show(r.before)}</span> → <span className="text-ok">{show(r.after)}</span>
        </div>
      )}
    </div>
  )
}

function RationaleField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label className="block">
      <Label>Rationale (required, stored in history)</Label>
      <Textarea value={value} onChange={(e) => onChange(e.target.value)} rows={3} className="w-full" />
    </label>
  )
}

function ApproveDialog({
  open,
  onClose,
  inc,
  action,
  hash,
  loading,
  onSubmit,
}: {
  open: boolean
  onClose: () => void
  inc: Incident
  action: PlanAction
  hash: string | null
  loading: boolean
  onSubmit: (rationale: string) => void
}) {
  const { roleLabel, actor } = useOps()
  const [rationale, setRationale] = useState('')
  const approverRoles = [...new Set(action.safety.filter((g) => g.result === 'HOLD' && g.approver_role).map((g) => g.approver_role!))]
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Approve ${action.action}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={loading} disabled={!rationale.trim() || !hash} disabledReason="Rationale is required" onClick={() => onSubmit(rationale.trim())}>
            Approve
          </Button>
        </>
      }
    >
      <dl className="grid grid-cols-[110px_1fr] gap-y-1 type-sm">
        <dt className="text-muted">Incident</dt>
        <dd className="font-mono">{inc.id} · {inc.plan?.id} · {action.id}</dd>
        <dt className="text-muted">Action</dt>
        <dd className="font-mono">{action.action}</dd>
        <dt className="text-muted">Target</dt>
        <dd className="font-mono break-all">{action.target}</dd>
        <dt className="text-muted">Args</dt>
        <dd>
          <pre className="font-mono text-[12px] whitespace-pre-wrap break-all bg-raised border border-line rounded-sm px-2 py-1">{JSON.stringify(action.args, null, 2)}</pre>
        </dd>
        <dt className="text-muted">Args hash</dt>
        <dd className="font-mono text-[12px] break-all">{hash ?? 'computing…'}</dd>
        <dt className="text-muted">Approver</dt>
        <dd>
          {actor} · {roleLabel}
        </dd>
        {approverRoles.length > 0 && (
          <>
            <dt className="text-muted">Server asks for</dt>
            <dd className="font-mono text-[12px]">{approverRoles.join(' or ')}</dd>
          </>
        )}
      </dl>
      <div>
        <div className="eyebrow text-[10px] mb-1">Safety chain</div>
        <GuardChain safety={action.safety} />
        <p className="type-sm text-muted mt-1">Approval clears HOLDs for these exact args only. A REFUSE cannot be approved.</p>
      </div>
      <RationaleField value={rationale} onChange={setRationale} />
    </Dialog>
  )
}

function RejectDialog({ open, onClose, action, loading, onSubmit }: { open: boolean; onClose: () => void; action: PlanAction; loading: boolean; onSubmit: (rationale: string) => void }) {
  const [rationale, setRationale] = useState('')
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Reject ${action.action}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="danger" loading={loading} disabled={!rationale.trim()} disabledReason="Rationale is required" onClick={() => onSubmit(rationale.trim())}>
            Reject
          </Button>
        </>
      }
    >
      <p className="type-sm text-muted">
        The action stays in history as <span className="font-mono">approval_rejected</span>. If no action is left to decide, the incident returns to
        NEEDS_REVIEW.
      </p>
      <RationaleField value={rationale} onChange={setRationale} />
    </Dialog>
  )
}

function ResumeDialog({
  open,
  onClose,
  incId,
  action,
  loading,
  onSubmit,
}: {
  open: boolean
  onClose: () => void
  incId: string
  action: PlanAction
  loading: boolean
  onSubmit: (rationale: string) => void
}) {
  const [rationale, setRationale] = useState('')
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Resume ${incId}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={loading} disabled={!rationale.trim()} disabledReason="Rationale is required" onClick={() => onSubmit(rationale.trim())}>
            Resume
          </Button>
        </>
      }
    >
      <p className="type-sm text-muted">
        <span className="font-mono">POST /incidents/{incId}/resume</span> moves the incident from ESCALATED back to PLANNING so the allowed alternative{' '}
        <span className="font-mono text-fg">{action.action}</span> can be approved and executed. Nothing runs yet.
      </p>
      <RationaleField value={rationale} onChange={setRationale} />
    </Dialog>
  )
}

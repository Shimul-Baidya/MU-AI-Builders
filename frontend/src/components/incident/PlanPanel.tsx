import type { Incident } from '@/api/types'
import { GuardChain } from '@/components/ops/GuardChain'
import { Panel } from '@/components/ops/Panel'
import { ObjectRef } from '@/components/ops/refs'
import { EmptyState } from '@/components/ops/states'
import { canonicalJson } from '@/lib/hash'
import type { PrimaryStep } from '@/lib/incident'
import { ActionControls, ActionStateChip } from './ActionControls'

function Badge({ children, title }: { children: React.ReactNode; title?: string }) {
  return (
    <span title={title} className="rounded-sm border border-line px-1.5 type-sm text-muted">
      {children}
    </span>
  )
}

/** S2 §5 Plan: ladder steps least → most invasive, each with badges, the safety chain and the decision controls. */
export function PlanPanel({ inc, primary }: { inc: Incident; primary: PrimaryStep }) {
  const plan = inc.plan
  return (
    <Panel id="plan" title={`D3 · Plan${plan ? ` · ${plan.id}` : ''}`}>
      {!plan || plan.actions.length === 0 ? (
        <EmptyState>No plan built yet.</EmptyState>
      ) : (
        <div className="space-y-0">
          {[...plan.actions]
            .sort((a, b) => a.ladder_level - b.ladder_level)
            .map((a) => (
              <div key={a.id} className="py-3 border-t border-line first:border-t-0 first:pt-0 space-y-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-faint w-14 shrink-0">ladder {a.ladder_level}</span>
                  <span className="font-mono text-[13px] font-semibold">{a.action}</span>
                  <span className="font-mono text-[11px] text-faint">{a.id}</span>
                  {skillName((a as { skill?: unknown }).skill) && (
                    <span className="font-mono text-[11px] text-agent" title={skillTitle((a as { skill?: unknown }).skill)}>
                      skill:{skillName((a as { skill?: unknown }).skill)}
                    </span>
                  )}
                  {(a as { edited?: unknown }).edited ? (
                    <span className="rounded-sm border border-human px-1 font-mono text-[11px] text-human" title={typeof (a as { edited?: unknown }).edited === 'object' ? JSON.stringify((a as { edited?: unknown }).edited) : 'edited by an operator'}>
                      edited by operator
                    </span>
                  ) : null}
                  <span className="ml-auto">
                    <ActionStateChip state={a.state} />
                  </span>
                </div>
                <div className="pl-16 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <ObjectRef value={a.target} />
                    <span className="font-mono text-[12px] text-muted break-all">{canonicalJson(a.args)}</span>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    <Badge>{a.idempotency}</Badge>
                    <Badge title={a.reversible.undo}>{a.reversible.value ? `reversible · ${a.reversible.undo}` : 'irreversible'}</Badge>
                    <Badge>blast: {a.blast_radius}</Badge>
                    <Badge>
                      autonomy <span className="font-mono">{a.autonomy_required}</span>
                    </Badge>
                    {a.channel && (
                      <Badge title={a.channel === 'git' ? 'Through a Git pull request: the GitOps controller syncs it' : 'Applied directly to the live object'}>
                        channel <span className="font-mono">{a.channel}</span>
                      </Badge>
                    )}
                  </div>
                  {a.safety.length > 0 && <GuardChain safety={a.safety} />}
                  <ActionControls inc={inc} action={a} primary={primary} />
                </div>
              </div>
            ))}
          {plan.rejected.length > 0 && (
            <div className="pt-3 border-t border-line">
              <div className="eyebrow text-[10px]">Rejected alternatives</div>
              <ul className="mt-1 space-y-0.5 type-sm">
                {plan.rejected.map((r) => (
                  <li key={r.action}>
                    <span className="font-mono text-crit">{r.action}</span> <span className="text-muted">· {r.why}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}

/** A plan action's runbook: the backend sends {name, description, path, approvers, verify} (or just a name). */
function skillName(v: unknown): string | undefined {
  if (!v) return undefined
  return typeof v === 'string' ? v : typeof v === 'object' && 'name' in v ? String((v as { name: unknown }).name) : undefined
}
function skillTitle(v: unknown): string {
  if (!v || typeof v !== 'object') return 'runbook (skills/*/SKILL.md) this action follows'
  const o = v as { description?: string; approvers?: string[]; path?: string }
  return [o.description, o.approvers?.length ? `approvers: ${o.approvers.join(', ')}` : '', o.path].filter(Boolean).join('\n')
}

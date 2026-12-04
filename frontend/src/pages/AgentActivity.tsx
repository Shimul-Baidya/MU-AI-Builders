import { useQueries } from '@tanstack/react-query'
import { Bot, ExternalLink, Power } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { fetchHistory, qk, useAgentConfig, useAutonomy, useIncidents, useKillSwitch } from '@/api/hooks'
import type { HistoryEvent, Incident, PlanAction } from '@/api/types'
import { TrajectoryPanel } from '@/components/incident/Trajectory'
import { RunAgentButton } from '@/components/incident/RunAgent'
import { SkillsPanel } from '@/components/incident/Skills'
import { TakeoverButton } from '@/components/incident/Takeover'
import { Page } from '@/components/layout/Page'
import { AiAdapterBadge } from '@/components/ops/AiAdapterBadge'
import { LifecycleStatus, SevBadge } from '@/components/ops/badges'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { StatusChip, type Tone } from '@/components/ops/StatusChip'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { isEscalation } from '@/lib/incident'
import { canOperate } from '@/lib/roles'
import { cn } from '@/lib/utils'
import { AUTONOMY_LEVELS, useOps } from '@/state/ops'

const RANK: Record<string, number> = { L0: 0, L1: 1, L2: 2, L3: 3 }
const OPEN = ['HELD', 'PROPOSED', 'READY', 'APPROVED']

/** What the current level does to one proposed action. Policy stays on the server; this only explains it. */
function verdict(inc: Incident, a: PlanAction, level: string, killSwitch: boolean): { tone: Tone; text: string } {
  if (a.safety.some((g) => g.result === 'REFUSE')) return { tone: 'crit', text: 'refused by a guard at every level' }
  if (killSwitch) return { tone: 'crit', text: 'kill switch: held at L0' }
  if (inc.agent?.takeover) return { tone: 'human', text: 'human took over' }
  const others = a.safety.filter((g) => g.result !== 'PASS' && g.guard !== 'AutonomyGuard' && g.guard !== 'ApprovalGuard')
  const enough = (RANK[level] ?? 0) >= (RANK[String(a.autonomy_required)] ?? 9)
  if (!enough) return { tone: 'human', text: `held: needs ${a.autonomy_required}` }
  if (others.length) return { tone: 'human', text: `needs approval (${others.map((g) => g.guard.replace('Guard', '')).join(', ')})` }
  if (level === 'L3' && a.channel === 'git') return { tone: 'human', text: 'agent opens the PR; a human approves the merge (R11)' }
  if (level === 'L3') return { tone: 'ok', text: 'agent runs it, then reports' }
  return { tone: 'neutral', text: 'needs a named human approval' }
}

/** S2 item 8 at fleet level (R15): agent runs, trajectory replay, autonomy per action, take over, kill switch. */
export function AgentActivityPage() {
  const incidents = useIncidents()
  const list = useMemo(() => (incidents.data ?? []) as unknown as Incident[], [incidents.data])
  const histories = useQueries({ queries: list.map((i) => ({ queryKey: qk.history(i.id), queryFn: () => fetchHistory(i.id), refetchInterval: 5000 })) })
  const { autonomy, killSwitch, role, setAutonomy, setKillSwitch } = useOps()
  const setLevel = useAutonomy()
  const kill = useKillSwitch()
  const agentCfg = useAgentConfig()
  const [sel, setSel] = useState<string | undefined>()
  const selected = list.find((i) => i.id === sel) ?? list[0]
  const operate = canOperate(role)

  const stats = useMemo(() => {
    const all: HistoryEvent[] = histories.flatMap((h) => h.data ?? [])
    const model = all.filter((e) => /^reasoning_/.test(e.type))
    return {
      modelCalls: model.length,
      modelFailed: model.filter((e) => e.type === 'reasoning_failed').length,
      rejected: all.filter((e) => /guardrail_rejected|injection_flagged|action_refused/.test(e.type)).length,
      human: all.filter((e) => e.actor_type === 'human').length,
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [histories.map((h) => h.dataUpdatedAt).join()])

  const actions = list.flatMap((inc) => (inc.plan?.actions ?? []).filter((a) => OPEN.includes(a.state) && !isEscalation(a)).map((a) => ({ inc, a })))
  const budgets = Object.entries(agentCfg.data?.budgets ?? {})

  const change = (lvl: string) =>
    setLevel.mutate(lvl, {
      onSuccess: () => {
        setAutonomy(lvl)
        toastOk(`Autonomy set to ${lvl}`, 'POST /autonomy · every open incident is re-evaluated by the server')
      },
      onError: (e) => toastError(e),
    })

  return (
    <Page title="Agent Activity" hint={['R15 · R16', 'Replay any incident’s trajectory step by step; raise the level and watch the same action go from held (L1) to needs approval (L2) to agent runs it (L3); press the kill switch and everything drops to L0; Take over stops the agent at its next step.']}>
      <KPIStrip className="grid-cols-2 md:grid-cols-6">
        <KPI label="Autonomy" value={killSwitch ? 'L0' : autonomy} tone={killSwitch ? 'crit' : 'default'} sub={killSwitch ? 'kill switch on' : 'global level (POST /autonomy)'} />
        <KPI label="Open incidents" value={list.filter((i) => !['RESOLVED', 'CLOSED'].includes(i.status)).length} sub={`${list.length} stored`} />
        <KPI label="Model calls" value={stats.modelCalls} sub={`${stats.modelFailed} failed → rules fallback`} tone={stats.modelFailed ? 'warn' : 'default'} />
        <KPI label="Blocked by guardrails" value={stats.rejected} sub="refusals, injections, rejected outputs" tone={stats.rejected ? 'warn' : 'default'} />
        <KPI label="Human checkpoints" value={stats.human} tone="human" sub="approvals, decisions, take-overs" />
        <KPI label="Waiting on the level" value={actions.filter(({ inc, a }) => verdict(inc, a, killSwitch ? 'L0' : autonomy, killSwitch).text.startsWith('held')).length} sub="actions held by AutonomyGuard" />
      </KPIStrip>

      <div className="grid grid-cols-12 gap-3 items-start">
        <Panel
          title="Control"
          className="col-span-12 xl:col-span-4"
          footer="Lowering the level or the kill switch takes effect at the agent's next step. No model output can raise the level."
        >
          <div className="space-y-3">
            <div>
              <div className="eyebrow mb-1">Autonomy level</div>
              <div className="flex gap-1" role="group" aria-label="Autonomy level">
                {AUTONOMY_LEVELS.map((l) => (
                  <Button
                    key={l}
                    size="sm"
                    variant={!killSwitch && autonomy === l ? 'primary' : 'secondary'}
                    disabled={!operate || killSwitch || setLevel.isPending}
                    disabledReason={!operate ? 'Only SRE on-call or Platform can change autonomy' : killSwitch ? 'Kill switch is on' : undefined}
                    onClick={() => change(l)}
                    data-testid={`agent-level-${l}`}
                  >
                    {l}
                  </Button>
                ))}
              </div>
              <p className="type-sm text-muted mt-1">L0 observe · L1 suggest · L2 act with approval · L3 act within guardrails</p>
            </div>
            <div>
              <div className="eyebrow mb-1">Kill switch</div>
              <Button
                variant={killSwitch ? 'dangerSolid' : 'danger'}
                size="sm"
                disabled={!operate || kill.isPending}
                disabledReason={!operate ? 'Only SRE on-call or Platform can press the kill switch' : undefined}
                onClick={() => {
                  const on = !killSwitch
                  kill.mutate(on, {
                    onSuccess: () => {
                      setKillSwitch(on)
                      toastOk(on ? 'Kill switch ON · autonomy forced to L0' : 'Kill switch OFF', 'POST /kill-switch')
                    },
                    onError: (e) => toastError(e),
                  })
                }}
              >
                <Power /> {killSwitch ? 'Release kill switch' : 'Stop every agent (L0)'}
              </Button>
            </div>
            {budgets.length > 0 && (
              <div>
                <div className="eyebrow mb-1">Budgets per incident</div>
                <dl className="grid grid-cols-[1fr_auto] gap-y-0.5 type-sm">
                  {budgets.map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-muted font-mono">{k}</dt>
                      <dd className="font-mono tnum text-right">{Number(v).toLocaleString('en-US')}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            )}
          </div>
        </Panel>

        <Panel title={`Autonomy per action · at ${killSwitch ? 'L0' : autonomy}`} className="col-span-12 xl:col-span-8" bodyClassName="p-0" footer="The same action changes from held to needs approval to agent runs it as the level rises. Guards other than autonomy still hold it at every level.">
          {actions.length === 0 ? (
            <EmptyState icon={Bot}>No proposed actions are waiting.</EmptyState>
          ) : (
            <table className="w-full type-sm" data-testid="autonomy-per-action">
              <thead className="text-muted">
                <tr className="border-b border-line">
                  <th className="text-left font-medium px-3 py-1.5">Incident</th>
                  <th className="text-left font-medium px-3 py-1.5">Action</th>
                  <th className="text-left font-medium px-3 py-1.5">Needs</th>
                  {AUTONOMY_LEVELS.map((l) => (
                    <th key={l} className={cn('text-left font-medium px-3 py-1.5', !killSwitch && l === autonomy && 'text-fg')}>
                      at {l}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {actions.map(({ inc, a }) => (
                  <tr key={`${inc.id}${a.id}`} className="border-b border-line last:border-0">
                    <td className="px-3 py-1.5">
                      <Link to={`/incidents/${inc.id}`} className="font-mono text-human hover:underline">
                        {inc.scenario ?? inc.id}
                      </Link>
                    </td>
                    <td className="px-3 py-1.5 font-mono">
                      {a.action} <span className="text-faint">{a.state}</span>
                    </td>
                    <td className="px-3 py-1.5 font-mono">{String(a.autonomy_required)}</td>
                    {AUTONOMY_LEVELS.map((l) => {
                      const v = verdict(inc, a, l, killSwitch)
                      return (
                        <td key={l} className={cn('px-3 py-1.5', !killSwitch && l === autonomy && 'bg-raised')}>
                          <span className={cn('type-sm', { crit: 'text-crit', warn: 'text-warn', human: 'text-human', ok: 'text-ok', neutral: 'text-muted' }[v.tone])}>{v.text}</span>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>

      <div className="grid grid-cols-12 gap-3 items-start">
        <Panel title="Runs" className="col-span-12 xl:col-span-4" bodyClassName="p-0">
          {incidents.isLoading ? (
            <div className="p-3">
              <SkeletonRows rows={6} />
            </div>
          ) : incidents.error ? (
            <div className="p-3">
              <ErrorState error={incidents.error} />
            </div>
          ) : list.length === 0 ? (
            <EmptyState>No incidents yet. Inject one from the Scenario Lab.</EmptyState>
          ) : (
            <ul>
              {list.map((inc, n) => {
                const h = histories[n]?.data ?? []
                const calls = h.filter((e) => /^reasoning_/.test(e.type)).length
                return (
                  <li key={inc.id}>
                    <button
                      type="button"
                      onClick={() => setSel(inc.id)}
                      className={cn('w-full text-left px-3 py-2 border-b border-line hover:bg-raised', selected?.id === inc.id && 'bg-raised')}
                      data-testid="agent-run"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-fg">{inc.scenario ?? '—'}</span>
                        <SevBadge severity={inc.severity} />
                        <LifecycleStatus status={inc.status} />
                        {inc.agent?.takeover && <StatusChip tone="human" icon={null}>taken over</StatusChip>}
                      </div>
                      <div className="mt-1 flex items-center gap-2 type-sm text-muted">
                        <span className="font-mono">{inc.id}</span>
                        <span>· {h.length} events · {calls} model calls</span>
                        <span className="ml-auto">{inc.attribution?.ai && <AiAdapterBadge adapter={inc.attribution.ai.adapter} />}</span>
                      </div>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </Panel>
        <div className="col-span-12 xl:col-span-8 space-y-3">
          {selected && (
            <>
              <div className="flex items-center gap-2">
                <span className="type-title truncate">{selected.title}</span>
                <span className="ml-auto flex items-center gap-2">
                  <RunAgentButton inc={selected} />
          <TakeoverButton inc={selected} />
                  <Link to={`/incidents/${selected.id}`}>
                    <Button size="sm" variant="ghost">
                      <ExternalLink /> Open incident
                    </Button>
                  </Link>
                </span>
              </div>
              <TrajectoryPanel inc={selected} />
            </>
          )}
        </div>
      </div>
      <SkillsPanel />
    </Page>
  )
}

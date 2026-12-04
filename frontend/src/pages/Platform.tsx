import { isReasoningFallback, useAgentConfig, usePlatformStatus, useReadiness } from '@/api/hooks'
import { Page } from '@/components/layout/Page'
import { Table, THead, Td, Th, Tr } from '@/components/ops/DataTable'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { ErrorState, SkeletonRows } from '@/components/ops/states'
import { StatusChip } from '@/components/ops/StatusChip'
import { useOps } from '@/state/ops'

/** S6 Platform: the platform watching itself (R13/R17) from /readyz, /platform/status and /config/agent. */
export function PlatformPage() {
  const ready = useReadiness()
  const st = usePlatformStatus()
  const agent = useAgentConfig()
  const { autonomy, killSwitch } = useOps()
  const s = st.data
  const r = s?.reasoning
  const fallback = isReasoningFallback(r)
  const isReady = ready.data?.status === 'ready'
  const a = agent.data
  return (
    <Page title="Platform" hint={['R13 · R17 · 14C', 'The platform watching itself: readiness, the instance answering, audit store health (writes fail closed), reasoning adapter and breaker, autonomy per action, budgets and the tool allowlist.']}>
      {st.error ? (
        <ErrorState error={st.error} />
      ) : (
        <KPIStrip className="grid-cols-6">
          <KPI label="Readiness" value={ready.data ? (isReady ? 'ready' : 'not ready') : '—'} tone={ready.data && !isReady ? 'crit' : 'default'} sub="GET /readyz" />
          <KPI label="API instance" value={<span className="font-mono text-[18px]">{s?.instance ?? '—'}</span>} sub={s?.version ? `version ${s.version}` : undefined} />
          <KPI label="Audit store" value={<span className="font-mono text-[18px]">{s?.store?.adapter ?? '—'}</span>} tone={s?.store && !s.store.ok ? 'crit' : 'default'} sub={s?.store ? (s.store.ok ? 'writable' : 'NOT writable: execution refused') : undefined} />
          <KPI label="Reasoning" value={<span className="font-mono text-[18px]">{r?.active ?? '—'}</span>} tone={fallback || (r?.breaker && r.breaker !== 'closed') ? 'warn' : 'default'} sub={r ? `configured ${r.configured}${r.breaker ? ` · breaker ${r.breaker.replace('_', '-')}` : fallback ? ' · fallback' : ''}` : undefined} />
          <KPI label="Telemetry" value={<span className="font-mono text-[18px]">{(s?.telemetry as { adapter?: string } | undefined)?.adapter ?? '—'}</span>} sub={s?.reading ? `reading ${s.reading}` : undefined} />
          <KPI label="Incidents stored" value={s?.incidents ?? '—'} sub={`autonomy ${autonomy}${killSwitch ? ' · kill switch ON' : ''}`} tone={killSwitch ? 'crit' : 'default'} />
        </KPIStrip>
      )}

      <div className="grid grid-cols-12 gap-3 items-start">
        <Panel title="Autonomy required per action" className="col-span-4" bodyClassName="p-0">
          {agent.isLoading ? (
            <div className="p-3">
              <SkeletonRows rows={6} />
            </div>
          ) : (
            <Table>
              <THead>
                <tr>
                  <Th>Action</Th>
                  <Th>Requires</Th>
                  <Th>At {autonomy}</Th>
                </tr>
              </THead>
              <tbody>
                {Object.entries(a?.autonomy?.per_action ?? {}).map(([action, lvl]) => {
                  const allowed = !killSwitch && Number(autonomy.slice(1)) >= Number(String(lvl).slice(1))
                  return (
                    <Tr key={action}>
                      <Td mono>{action}</Td>
                      <Td mono>{lvl}</Td>
                      <Td>
                        {!allowed ? (
                          <StatusChip tone="human">held</StatusChip>
                        ) : autonomy === 'L3' ? (
                          <StatusChip tone="ok">agent runs it</StatusChip>
                        ) : (
                          <StatusChip tone="neutral">needs approval</StatusChip>
                        )}
                      </Td>
                    </Tr>
                  )
                })}
              </tbody>
            </Table>
          )}
        </Panel>

        <Panel title="Agent budgets and approvals" className="col-span-4">
          <dl className="grid grid-cols-[1fr_auto] gap-y-1 type-sm">
            {Object.entries(a?.budgets ?? {}).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted font-mono">{k}</dt>
                <dd className="font-mono tnum text-right">{v.toLocaleString('en-US')}</dd>
              </div>
            ))}
            {a?.approvals && (
              <>
                <dt className="text-muted font-mono">approval timeout</dt>
                <dd className="font-mono text-right">
                  {a.approvals.timeout_minutes} min → {a.approvals.on_timeout}
                </dd>
              </>
            )}
            {a?.reasoning?.breaker && (
              <>
                <dt className="text-muted font-mono">LLM breaker</dt>
                <dd className="font-mono text-right">
                  opens after {a.reasoning.breaker.failure_threshold} failures, retries in {a.reasoning.breaker.reset_after_seconds}s
                </dd>
              </>
            )}
          </dl>
        </Panel>

        <Panel title="Agent tool allowlist" className="col-span-4">
          <div className="space-y-2">
            {Object.entries(a?.tools ?? {}).map(([kind, tools]) => (
              <div key={kind}>
                <div className="eyebrow text-[10px]">{kind}</div>
                <div className="mt-1 flex flex-wrap gap-1">
                  {tools.map((t) => (
                    <span key={t} className={`font-mono text-[12px] rounded-sm border px-1.5 ${kind === 'write' ? 'border-warn/60 text-warn' : 'border-line text-muted'}`}>
                      {t}
                    </span>
                  ))}
                </div>
              </div>
            ))}
            <p className="type-sm text-faint">The agent can call only these tools. Write tools still pass the 8-guard safety chain; there is no tool to close an incident.</p>
          </div>
        </Panel>
      </div>
    </Page>
  )
}

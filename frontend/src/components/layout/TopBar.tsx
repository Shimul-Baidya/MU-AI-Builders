import { Power } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { useAgentConfig, useAutonomy, useKillSwitch, useReadiness, useReasoningFallback, useSloConfig } from '@/api/hooks'
import { isReadOnly } from '@/lib/roles'
import { useDataSource } from '@/api/connection'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { toastError, toastOk } from '@/components/ops/toast'
import { bstTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { AUTONOMY_LEVELS, ROLES, useOps, type RoleId } from '@/state/ops'

const SECTION: Record<string, string> = {
  '': 'Overview',
  incidents: 'Incidents',
  services: 'Services',
  changes: 'Changes',
  agent: 'Agent Activity',
  history: 'Audit History',
  lab: 'Scenario Lab',
  slo: 'SLO Lab',
  config: 'Configuration',
  platform: 'Platform',
  learn: 'Learn',
  dev: 'Dev',
}

function Breadcrumb() {
  const { pathname } = useLocation()
  const parts = pathname.split('/').filter(Boolean)
  const head = SECTION[parts[0] ?? ''] ?? parts[0]
  return (
    <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 min-w-0 text-[13px]">
      {parts.length > 1 ? (
        <Link to={`/${parts[0]}`} className="text-muted hover:text-fg">
          {head}
        </Link>
      ) : (
        <span className="text-fg">{head}</span>
      )}
      {parts.slice(1).map((p) => (
        <span key={p} className="flex items-center gap-1.5 min-w-0">
          <span className="text-faint">/</span>
          <span className="font-mono text-[12px] text-fg truncate">{decodeURIComponent(p)}</span>
        </span>
      ))}
    </nav>
  )
}

function Clock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(t)
  }, [])
  return <span className="font-mono text-[12px] text-muted tnum">{bstTime(now.toISOString())}</span>
}

function HealthDot() {
  const { source } = useDataSource()
  const s =
    source === 'api'
      ? { dot: 'bg-ok', label: 'API ok' }
      : source === 'mock'
        ? { dot: 'bg-warn', label: 'API down · mocks' }
        : { dot: 'bg-neutral', label: 'API …' }
  return (
    <span className="flex items-center gap-1.5 type-sm text-muted" title={`Data source: ${source}`}>
      <span className={cn('size-2 rounded-full', s.dot)} aria-hidden />
      {s.label}
    </span>
  )
}

function StatusBadges() {
  const ready = useReadiness()
  const { fallback, configured, active, breaker } = useReasoningFallback()
  const { role } = useOps()
  const notReady = ready.data && ready.data.status !== 'ready'
  const badge = (cls: string, text: string, title: string) => (
    <span className={cn('inline-flex h-6 items-center rounded-sm border px-1.5 font-mono text-[11px] font-semibold', cls)} title={title}>
      {text}
    </span>
  )
  return (
    <>
      {notReady && badge('border-crit text-crit', 'DEGRADED', `GET /readyz: ${JSON.stringify(ready.data)}`)}
      {fallback && badge('border-warn text-warn', 'LLM FALLBACK · RULES', `reasoning configured ${configured}, active ${active}${breaker ? `, breaker ${breaker}` : ''}`)}
      {breaker === 'open' && badge('border-warn text-warn', 'LLM BREAKER OPEN', 'Too many model failures: the rules adapter answers until the breaker half-opens')}
      {breaker === 'half_open' && badge('border-line-strong text-muted', 'LLM BREAKER HALF-OPEN', 'Trying the model again with one call')}
      {isReadOnly(role) && badge('border-line-strong text-muted', 'READ-ONLY', 'Eng manager: view only')}
    </>
  )
}

function KillSwitch() {
  const { killSwitch, setKillSwitch } = useOps()
  const [confirming, setConfirming] = useState(false)
  const m = useKillSwitch()
  const flip = (on: boolean) =>
    m.mutate(on, {
      onSuccess: () => {
        setKillSwitch(on)
        setConfirming(false)
        toastOk(on ? 'Kill switch ON · autonomy forced to L0' : 'Kill switch OFF', 'POST /kill-switch')
      },
      onError: (e) => toastError(e),
    })
  if (killSwitch)
    return (
      <Button variant="dangerSolid" size="sm" loading={m.isPending} onClick={() => flip(false)} title="Turn kill switch off">
        <Power /> KILL SWITCH ON · L0
      </Button>
    )
  if (confirming)
    return (
      <div className="flex items-center gap-1">
        <span className="type-sm text-crit">Stop all agent actions?</span>
        <Button variant="dangerSolid" size="sm" loading={m.isPending} onClick={() => flip(true)}>
          Confirm
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
          Cancel
        </Button>
      </div>
    )
  return (
    <Button variant="danger" size="sm" onClick={() => setConfirming(true)}>
      <Power /> KILL SWITCH
    </Button>
  )
}

/** Autonomy and kill switch live on the server (config/agent.yaml): show the server's values, not a local default. */
function useServerAutonomy() {
  const agent = useAgentConfig()
  const { setAutonomy, setKillSwitch } = useOps()
  const level = agent.data?.autonomy?.default
  const kill = agent.data?.autonomy?.kill_switch
  useEffect(() => {
    if (level) setAutonomy(level)
  }, [level, setAutonomy])
  useEffect(() => {
    if (typeof kill === 'boolean') setKillSwitch(kill)
  }, [kill, setKillSwitch])
}

export function TopBar() {
  useServerAutonomy()
  const { role, setRole, autonomy, setAutonomy, killSwitch } = useOps()
  const { source } = useDataSource()
  const cfg = useSloConfig()
  const setLevel = useAutonomy()
  const reading = cfg.data?.reading
  return (
    <header className="h-11 shrink-0 bg-sidebar border-b border-line px-3 flex items-center gap-3">
      <Breadcrumb />
      <div className="ml-auto flex items-center gap-3">
        <StatusBadges />
        <span className="inline-flex h-6 items-center gap-1 rounded-sm border border-line px-1.5 font-mono text-[11px] text-muted">
          {source === 'mock' ? 'mock' : 'fixtures'}
          {reading && <span className="text-faint">· reading: {reading}</span>}
        </span>
        <label className="flex items-center gap-1.5">
          <span className="eyebrow text-[10px]">Role</span>
          <Select value={role} onChange={(e) => setRole(e.target.value as RoleId)} className="h-7 text-[12px]" aria-label="Role">
            {ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="eyebrow text-[10px]">Autonomy</span>
          <Select
            value={autonomy}
            disabled={killSwitch || setLevel.isPending}
            title={killSwitch ? 'Kill switch is on: autonomy locked to L0' : undefined}
            onChange={(e) => {
              const level = e.target.value
              setLevel.mutate(level, {
                onSuccess: () => {
                  setAutonomy(level)
                  toastOk(`Autonomy set to ${level}`, 'POST /autonomy')
                },
                onError: (err) => toastError(err),
              })
            }}
            className="h-7 font-mono text-[12px]"
            aria-label="Autonomy level"
          >
            {AUTONOMY_LEVELS.map((l) => (
              <option key={l} value={l}>
                {l}
              </option>
            ))}
          </Select>
        </label>
        <HealthDot />
        <Clock />
        <KillSwitch />
      </div>
    </header>
  )
}

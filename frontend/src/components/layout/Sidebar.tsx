import { Activity, Bot, Eye, FlaskConical, GitCommitHorizontal, GraduationCap, History, LayoutDashboard, LineChart, Network, Server, Settings2, Siren, type LucideIcon } from 'lucide-react'
import { NavLink } from 'react-router'
import { useIncidents } from '@/api/hooks'
import { useDataSource, useSimulated } from '@/api/connection'
import { SimulationSwitch } from './SimulationSwitch'
import { cn } from '@/lib/utils'
import { setHints, useHints } from '@/state/hints'

interface Item {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
  count?: number
}

function NavItem({ item }: { item: Item }) {
  const Icon = item.icon
  return (
    <NavLink
      to={item.to}
      end={item.end}
      className={({ isActive }) =>
        cn(
          'relative flex h-8 items-center gap-2 rounded px-2 text-[13px] text-muted hover:text-fg hover:bg-raised',
          isActive && 'bg-raised text-fg before:absolute before:left-0 before:top-1 before:bottom-1 before:w-0.5 before:bg-accent',
        )
      }
    >
      <Icon className="size-4 stroke-[1.75] shrink-0" aria-hidden />
      <span className="truncate">{item.label}</span>
      {item.count != null && item.count > 0 && <span className="ml-auto font-mono text-[11px] text-muted tnum">{item.count}</span>}
    </NavLink>
  )
}

export function Sidebar() {
  const { data: incidents } = useIncidents()
  const { source } = useDataSource()
  const sim = useSimulated()
  const open = incidents?.filter((i) => i.status !== 'RESOLVED').length

  const operate: Item[] = [
    { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
    { to: '/incidents', label: 'Incidents', icon: Siren, count: open },
    { to: '/services', label: 'Services', icon: Network },
    { to: '/changes', label: 'Changes', icon: GitCommitHorizontal },
    { to: '/agent', label: 'Agent Activity', icon: Bot },
    { to: '/history', label: 'Audit History', icon: History },
  ]
  const tools: Item[] = [
    { to: '/lab', label: 'Scenario Lab', icon: FlaskConical },
    { to: '/slo', label: 'SLO Lab', icon: LineChart },
    { to: '/config', label: 'Configuration', icon: Settings2 },
    { to: '/platform', label: 'Platform', icon: Server },
    { to: '/learn', label: 'Learn', icon: GraduationCap },
  ]

  const sys = sim
    ? { cls: 'text-agent', label: 'Simulated backend' }
    : source === 'api'
      ? { cls: 'text-ok', label: 'Operational' }
      : source === 'mock'
        ? { cls: 'text-warn', label: 'API unreachable' }
        : { cls: 'text-neutral', label: 'Connecting' }

  return (
    <aside className="w-56 shrink-0 bg-sidebar border-r border-line flex flex-col">
      <div className="h-11 px-3 flex items-center gap-2 border-b border-line">
        <span className="size-4 rounded-sm bg-accent grid place-items-center" aria-hidden>
          <span className="size-2 bg-bg" />
        </span>
        <div className="leading-tight">
          <div className="text-[13px] font-semibold tracking-wide">CHA-BAGAN</div>
          <div className="eyebrow text-[9px] leading-3">Ops control platform</div>
        </div>
      </div>
      <div className="px-3 py-2 border-b border-line">
        <div className="eyebrow text-[10px]">Platform</div>
        <div className={cn('flex items-center gap-1.5 type-sm', sys.cls)}>
          <Activity className="size-3.5" aria-hidden />
          {sys.label}
        </div>
      </div>
      <nav className="flex-1 overflow-y-auto p-2 space-y-4" aria-label="Main">
        <div className="space-y-0.5">
          <div className="eyebrow text-[10px] px-2 mb-1">Operate</div>
          {operate.map((i) => (
            <NavItem key={i.to} item={i} />
          ))}
        </div>
        <div className="space-y-0.5">
          <div className="eyebrow text-[10px] px-2 mb-1">Tools</div>
          {tools.map((i) => (
            <NavItem key={i.to} item={i} />
          ))}
        </div>
      </nav>
      <HintsToggle />
      <SimulationSwitch />
    </aside>
  )
}

function HintsToggle() {
  const on = useHints()
  return (
    <button
      type="button"
      onClick={() => setHints(!on)}
      className="mx-2 mb-1 flex items-center justify-between rounded px-2 h-7 type-sm text-muted hover:text-fg hover:bg-raised"
      title="Shift H toggles · ? lists keyboard shortcuts"
      data-testid="hints-toggle"
    >
      <span className="flex items-center gap-1.5">
        <Eye className="size-3.5" aria-hidden /> Judge hints
      </span>
      <span className={cn('font-mono text-[11px]', on ? 'text-human' : 'text-faint')}>{on ? 'ON' : 'off'}</span>
    </button>
  )
}

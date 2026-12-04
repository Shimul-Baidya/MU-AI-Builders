import { FlaskRound, OctagonX, TriangleAlert } from 'lucide-react'
import { Outlet } from 'react-router'
import { useDataSource, useSimulated } from '@/api/connection'
import { useOps } from '@/state/ops'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'

function Banner({ tone, children }: { tone: 'warn' | 'crit' | 'agent'; children: React.ReactNode }) {
  const cls = tone === 'crit' ? 'bg-crit/12 text-crit border-crit/40' : tone === 'agent' ? 'bg-agent/12 text-agent border-agent/40' : 'bg-warn/12 text-warn border-warn/40'
  const Icon = tone === 'crit' ? OctagonX : tone === 'agent' ? FlaskRound : TriangleAlert
  return (
    <div role="status" className={`h-7 shrink-0 px-3 flex items-center gap-2 border-b type-sm ${cls}`}>
      <Icon className="size-3.5" aria-hidden />
      {children}
    </div>
  )
}

export function AppShell() {
  const { killSwitch } = useOps()
  const { source } = useDataSource()
  const sim = useSimulated()
  return (
    <div className="h-screen flex overflow-hidden">
      <Sidebar />
      <div className="flex-1 min-w-0 flex flex-col">
        <TopBar />
        {killSwitch && <Banner tone="crit">KILL SWITCH ON · all autonomy forced to L0 · running agents stop at the next step</Banner>}
        {sim ? (
          <Banner tone="agent">SIMULATED BACKEND · in-browser lifecycle simulator (scenarios A, B, E, F, G, H) · nothing reaches the real API · switch off in the sidebar</Banner>
        ) : (
          source === 'mock' && <Banner tone="warn">API unreachable · showing typed mock data (scenarios A, B, E, F, G, H) · actions are not persisted</Banner>
        )}
        <main className="flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

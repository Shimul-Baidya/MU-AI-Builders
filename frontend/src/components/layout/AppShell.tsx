import { OctagonX, TriangleAlert } from 'lucide-react'
import { Outlet } from 'react-router'
import { useDataSource } from '@/api/connection'
import { useOps } from '@/state/ops'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'

function Banner({ tone, children }: { tone: 'warn' | 'crit'; children: React.ReactNode }) {
  const cls = tone === 'crit' ? 'bg-crit/12 text-crit border-crit/40' : 'bg-warn/12 text-warn border-warn/40'
  const Icon = tone === 'crit' ? OctagonX : TriangleAlert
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
  return (
    <div className="h-screen flex overflow-hidden">
      <Sidebar />
      <div className="flex-1 min-w-0 flex flex-col">
        <TopBar />
        {killSwitch && <Banner tone="crit">KILL SWITCH ON · all autonomy forced to L0 · running agents stop at the next step</Banner>}
        {source === 'mock' && (
          <Banner tone="warn">API unreachable · showing typed mock data (MASTER_PLAN §6.1 scenarios A, B, F, G) · actions are not persisted</Banner>
        )}
        <main className="flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

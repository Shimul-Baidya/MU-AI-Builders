import { Route, Routes } from 'react-router'
import { AppShell } from './components/layout/AppShell'
import { DevComponentsPage } from './pages/DevComponents'
import { PlannedPage } from './pages/Planned'

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<PlannedPage title="Overview" task="T1-Z1" scope="command center." />} />
        <Route path="incidents" element={<PlannedPage title="Incidents" task="T1-Z1" scope="incident list." />} />
        <Route path="incidents/:id" element={<PlannedPage title="Incident" task="T1-Z1" scope="incident commander." />} />
        <Route path="lab" element={<PlannedPage title="Scenario Lab" task="T1-Z2" scope="scenario replay." />} />
        <Route path="config" element={<PlannedPage title="Configuration" task="T1-Z1" scope="SLO config and recompute." />} />
        <Route path="services" element={<PlannedPage title="Services" task="T4-Z1" scope="dependency graph with blast radius outline (R3)." />} />
        <Route path="changes" element={<PlannedPage title="Changes" task="T3-Z1" scope="change events from git, gitops, k8s_audit and feature flags (R10)." />} />
        <Route path="agent" element={<PlannedPage title="Agent Activity" task="T3-Z1" scope="agent runs and trajectory replay (R15)." />} />
        <Route path="history" element={<PlannedPage title="Audit History" task="T2-Z1" scope="append-only event timeline with actor and before/after." />} />
        <Route path="history/:entityId" element={<PlannedPage title="Audit History" task="T2-Z1" scope="append-only event timeline with actor and before/after." />} />
        <Route path="slo" element={<PlannedPage title="SLO Lab" task="T3-Z2" scope="72 h tier charts, scrape gaps, counter resets, merchant SLI, export (R8)." />} />
        <Route path="platform" element={<PlannedPage title="Platform" task="T4-Z1" scope="own SLO, alerts, instances, worker heartbeat, LLM breaker (R13, R17)." />} />
        <Route path="learn" element={<PlannedPage title="Learn" task="T4-Z1" scope="calibration, corrections, PIR (R14)." />} />
        <Route path="dev/components" element={<DevComponentsPage />} />
        <Route path="*" element={<PlannedPage title="Not found" task="—" scope="no screen at this route." />} />
      </Route>
    </Routes>
  )
}

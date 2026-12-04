import { Route, Routes } from 'react-router'
import { AppShell } from './components/layout/AppShell'
import { ConfigPage } from './pages/Config'
import { DevComponentsPage } from './pages/DevComponents'
import { IncidentCommanderPage } from './pages/IncidentCommander'
import { IncidentsPage } from './pages/Incidents'
import { OverviewPage } from './pages/Overview'
import { ChangesPage } from './pages/Changes'
import { HistoryPage } from './pages/History'
import { PlatformPage } from './pages/Platform'
import { ServicesPage } from './pages/Services'
import { PlannedPage } from './pages/Planned'
import { ScenarioLabPage } from './pages/ScenarioLab'

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<OverviewPage />} />
        <Route path="incidents" element={<IncidentsPage />} />
        <Route path="incidents/:id" element={<IncidentCommanderPage />} />
        <Route path="lab" element={<ScenarioLabPage />} />
        <Route path="config" element={<ConfigPage />} />
        <Route path="services" element={<ServicesPage />} />
        <Route path="changes" element={<ChangesPage />} />
        <Route path="agent" element={<PlannedPage title="Agent Activity" task="T3-Z1" scope="agent runs and trajectory replay (R15)." />} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="history/:entityId" element={<HistoryPage />} />
        <Route path="slo" element={<PlannedPage title="SLO Lab" task="T3-Z2" scope="72 h tier charts, scrape gaps, counter resets, merchant SLI, export (R8)." />} />
        <Route path="platform" element={<PlatformPage />} />
        <Route path="learn" element={<PlannedPage title="Learn" task="T4-Z1" scope="calibration, corrections, PIR (R14)." />} />
        <Route path="dev/components" element={<DevComponentsPage />} />
        <Route path="*" element={<PlannedPage title="Not found" task="—" scope="no screen at this route." />} />
      </Route>
    </Routes>
  )
}

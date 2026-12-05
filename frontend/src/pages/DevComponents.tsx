import { Page } from '@/components/layout/Page'
import { AgentNote } from '@/components/ops/AgentNote'
import { BurnLadderTable } from '@/components/ops/BurnLadderTable'
import { EvidenceChip, EvidenceProvider } from '@/components/ops/EvidenceDrawer'
import { ExclusionWaterfall } from '@/components/ops/ExclusionWaterfall'
import { GuardChain } from '@/components/ops/GuardChain'
import { HypothesisCard, RuledOutRow } from '@/components/ops/HypothesisCard'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { FieldDiff, IdChip, ObjectRef, UntrustedText } from '@/components/ops/refs'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ops/states'
import { StatusChip } from '@/components/ops/StatusChip'
import { LifecycleStatus, SardarTag, SevBadge, TierChip } from '@/components/ops/badges'
import { toastError, toastInfo, toastOk } from '@/components/ops/toast'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { incidentA, incidentB, incidentF, incidentG } from '@/mocks/incidents'

/** Visual QA page (FRONTEND_DESIGN §10). Uses the typed mocks; not linked from the nav. */
export function DevComponentsPage() {
  const statuses = ['DETECTED', 'ATTRIBUTING', 'ATTRIBUTED', 'NEEDS_REVIEW', 'PLANNING', 'AWAITING_APPROVAL', 'EXECUTING', 'VERIFYING', 'RESOLVED', 'ESCALATED']
  return (
    <EvidenceProvider evidence={incidentA.evidence}>
      <Page title="Component showcase">
        <Panel title="Buttons">
          <div className="flex flex-wrap gap-2">
            <Button variant="primary">Approve revert</Button>
            <Button>Secondary</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="danger">Danger</Button>
            <Button disabled disabledReason="Requires SRE or Platform engineer role">Disabled</Button>
            <Button loading>Loading</Button>
          </div>
        </Panel>
        <Panel title="Chips">
          <div className="flex flex-wrap gap-2 items-center">
            <StatusChip tone="crit">refused</StatusChip>
            <StatusChip tone="warn">degraded</StatusChip>
            <StatusChip tone="human">held</StatusChip>
            <StatusChip tone="ok">pass</StatusChip>
            <StatusChip tone="neutral">n/a</StatusChip>
            {(['FIRING', 'NOT_FIRING', 'INSUFFICIENT_DATA', 'PROJECTED'] as const).map((s) => (
              <TierChip key={s} state={s} />
            ))}
            {(['SEV-1', 'SEV-2', 'SEV-3', 'UNATTRIBUTED'] as const).map((l) => (
              <SevBadge key={l} severity={{ level: l, reason: 'reason text' }} />
            ))}
            <SardarTag adapter="rules" />
          </div>
          <div className="flex flex-wrap gap-2 mt-2">
            {statuses.map((s) => (
              <LifecycleStatus key={s} status={s} />
            ))}
          </div>
          <div className="flex flex-wrap gap-2 mt-2">
            {['MET-A4', 'LOG-A1', 'SPN-A3', 'CFG-014', 'CHG-2207'].map((id) => (
              <EvidenceChip key={id} id={id} />
            ))}
            <IdChip id="INC-0001" />
          </div>
        </Panel>
        <KPIStrip className="grid-cols-4">
          <KPI label="Edge SLI" value="85.80%" tone="crit" sub="objective 99.9%" />
          <KPI label="Burn" value="142× / 142×" tone="crit" sub="threshold 14.4×" />
          <KPI label="Budget left" value="98.36%" sub="1.64% consumed" />
          <KPI label="Awaiting approval" value={1} tone="human" sub="actions held" />
        </KPIStrip>
        <div className="grid grid-cols-2 gap-3">
          <Panel title="Refs">
            <div className="space-y-2">
              <ObjectRef value="DestinationRule/ledger-service" />
              <FieldDiff field="trafficPolicy.connectionPool.tcp.maxConnections" from="200" to="20" />
              <UntrustedText text="hotfix: cap ledger upstream connections during freeze" source="commit a41f9c2" />
            </div>
          </Panel>
          <Panel title="Agent note">
            <AgentNote text={incidentA.attribution.ai!.narrative} adapter="rules" unknowns={incidentA.attribution.ai!.unknowns} />
            <AgentNote text={incidentA.attribution.ai!.narrative} adapter="rules (provider failed: provider failed (gemini-3.5-flash: timeout after 8s; gemini-3.5-flash-lite: timeout after 8s))" unknowns={[]} />
          </Panel>
        </div>
        <Panel title="Guard chains (A held, F held ×2, G refused)">
          <div className="space-y-3">
            <GuardChain safety={incidentA.plan!.actions[0].safety} />
            <GuardChain safety={incidentF.plan!.actions[0].safety} />
            <GuardChain safety={incidentG.plan!.actions[0].safety} compact />
          </div>
        </Panel>
        <Panel title="Hypotheses">
          {incidentA.candidates.map((c, i) => (
            <HypothesisCard key={c.id} rank={i + 1} candidate={c} reason="raised the limit; wrong direction" />
          ))}
          <RuledOutRow rank={3} what="ledger-service down" why="ledger pods 8/8 Ready, no restarts" />
        </Panel>
        <div className="grid grid-cols-2 gap-3">
          <Panel title="Waterfall · A">
            <ExclusionWaterfall indicator={incidentA.indicator} />
          </Panel>
          <Panel title="Waterfall · B">
            <ExclusionWaterfall indicator={incidentB.indicator} />
          </Panel>
        </div>
        <Panel title="Burn ladder · A">
          <BurnLadderTable indicator={incidentA.indicator} />
        </Panel>
        <div className="grid grid-cols-3 gap-3">
          <Panel title="Empty">
            <EmptyState>No incidents. Inject a scenario from Scenario Lab.</EmptyState>
          </Panel>
          <Panel title="Loading">
            <SkeletonRows />
          </Panel>
          <Panel title="Error">
            <ErrorState error={new ApiError(409, { error: 'RECENT_HUMAN_CHANGE', message: 'tanvir.ahmed changed it 22 min ago', detail: { principal: 'tanvir.ahmed' } })} />
          </Panel>
        </div>
        <Panel title="Toasts">
          <div className="flex gap-2">
            <Button onClick={() => toastError(new ApiError(409, { error: 'APPROVAL_REQUIRED', message: 'approval required', detail: { approver_role: 'SRE on-call' } }))}>Error toast</Button>
            <Button onClick={() => toastOk('Approved', 'POST /incidents/INC-0001/approvals')}>OK toast</Button>
            <Button onClick={() => toastInfo('action_replayed · original outcome returned', 'no side effect')}>Info toast</Button>
          </div>
        </Panel>
      </Page>
    </EvidenceProvider>
  )
}

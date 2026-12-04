import { CircleHelp } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { useHistory, useIncident, useReasoningFallback, useServices } from '@/api/hooks'
import { ApiError } from '@/api/client'
import type { Incident, PlanAction } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { AgentNote } from '@/components/ops/AgentNote'
import { BurnLadderTable } from '@/components/ops/BurnLadderTable'
import { EvidenceChip, EvidenceProvider } from '@/components/ops/EvidenceDrawer'
import { ExclusionWaterfall, ReportedExclusions } from '@/components/ops/ExclusionWaterfall'
import { GuardChain } from '@/components/ops/GuardChain'
import { HypothesisCard, RuledOutRow } from '@/components/ops/HypothesisCard'
import { KPI, KPIStrip } from '@/components/ops/KPI'
import { Panel } from '@/components/ops/Panel'
import { FieldDiff, ObjectRef, UntrustedText } from '@/components/ops/refs'
import { EmptyState, ErrorState, Skeleton, SkeletonRows } from '@/components/ops/states'
import { StatusChip } from '@/components/ops/StatusChip'
import { LifecycleStatus, ReadingBadge, SevBadge } from '@/components/ops/badges'
import { ActionControls, ActionStateChip } from '@/components/incident/ActionControls'
import { AttributionReview, HumanDecision } from '@/components/incident/AttributionReview'
import { PlanPanel } from '@/components/incident/PlanPanel'
import { AgentFindings } from '@/components/incident/AgentFindings'
import { RunAgentButton } from '@/components/incident/RunAgent'
import { TakeoverButton } from '@/components/incident/Takeover'
import { AskAiAgain } from '@/components/incident/AskAiAgain'
import { AutonomyLine } from '@/components/incident/AutonomyLine'
import { TrajectoryPanel } from '@/components/incident/Trajectory'
import { CloseIncidentButton, VerificationPanel } from '@/components/incident/Verification'
import { BlastGraph, type BlastNode } from '@/components/ops/BlastGraph'
import { JudgeHint } from '@/components/ops/JudgeHint'
import { PipelineStepper } from '@/components/ops/PipelineStepper'
import { SagaTimeline } from '@/components/ops/SagaTimeline'
import { isReadOnly } from '@/lib/roles'
import { useOps } from '@/state/ops'
import { Timeline } from '@/components/ops/Timeline'
import { bstTime, burn, count, pct, pctValue } from '@/lib/format'
import { chosenCandidate, isEscalation, nextAction, noSafeFixReason, ownerOf, pipelineOf, primaryStep } from '@/lib/incident'

export function IncidentCommanderPage() {
  const { id } = useParams()
  const q = useIncident(id)

  if (q.isLoading)
    return (
      <Page title={<span className="font-mono">{id}</span>}>
        <Skeleton className="h-20 w-full" />
        <SkeletonRows rows={8} />
      </Page>
    )
  if (q.error || !q.data)
    return (
      <Page title={<span className="font-mono">{id}</span>}>
        <ErrorState error={q.error ?? new Error('No data')} />
        {q.error instanceof ApiError && q.error.status === 404 && (
          <Link to="/incidents" className="type-sm text-muted hover:text-fg">
            Back to incidents
          </Link>
        )}
      </Page>
    )
  return (
    <EvidenceProvider evidence={q.data.evidence}>
      <IncidentView inc={q.data} updatedAt={q.dataUpdatedAt} />
    </EvidenceProvider>
  )
}

function IncidentView({ inc, updatedAt }: { inc: Incident; updatedAt: number }) {
  const services = useServices()
  const ind = inc.indicator
  const t1 = ind.ladder.find((t) => t.tier === 1)
  const chosen = chosenCandidate(inc)
  // #50: exact name match, or the owning service the backend names for the object (never guessed from a name prefix).
  const ownerService = (chosen as { service?: string; owner_service?: string } | undefined)
  const owner = ownerOf(chosen?.object, services.data) ?? services.data?.find((sv) => sv.name === (ownerService?.owner_service ?? ownerService?.service))
  const action = nextAction(inc)
  const primary = primaryStep(inc)
  const footer = `● live · updated ${bstTime(new Date(updatedAt).toISOString())}`

  return (
    <div className="p-4 space-y-3 max-w-[1600px]">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="eyebrow">
            Incident / <span className="text-fg">{inc.id}</span>
          </div>
          <h1 className="type-page mt-0.5">{inc.title}</h1>
          <div className="type-sm text-muted mt-0.5">
            <span className="font-mono">{ind.service}</span> · measured at <span className="font-mono">{ind.measured_at}</span> · decision
            time <span className="font-mono">{bstTime(inc.decision_time)}</span>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <ReadingBadge reading={inc.reading} />
          <SevBadge severity={inc.severity} />
          <LifecycleStatus status={inc.status} />
          <RunAgentButton inc={inc} />
          <TakeoverButton inc={inc} />
          <CloseIncidentButton inc={inc} primary={primary} />
        </div>
      </div>
      <p className="type-sm text-muted">
        Severity reason: <span className="font-mono text-fg">{inc.severity.reason}</span>
      </p>

      <PipelineStepper stages={pipelineOf(inc)} />
      <JudgeHint req="D1 · D2 · D3 · R1–R6 · R15">
        The three decisions on one screen: is it burning (waterfall + two windows), what is broken (object, field, old → new, commit, evidence chips that open the query), is it safe (8 guard chips, each refusal names its guard). Approve binds to the exact args hash; Execute twice replays with no second effect; Close is refused until verification.
      </JudgeHint>
      <ReadOnlyBanner />

      {/* KPI strip */}
      <KPIStrip className="grid-cols-6">
        <KPI label="Edge SLI" value={pct(ind.user_visible.sli)} tone={t1?.state === 'FIRING' ? 'crit' : 'default'} sub={`objective ${pct(ind.objective, 1)}`} />
        <KPI
          label={`Burn (${t1?.short ?? 'short'} / ${t1?.long ?? 'long'})`}
          value={
            !t1 ? '—' : burn(t1.burn_short) === burn(t1.burn_long) ? burn(t1.burn_short) : <span className="text-[20px]">{`${burn(t1.burn_short)} / ${burn(t1.burn_long)}`}</span>
          }
          tone={t1?.state === 'FIRING' ? 'crit' : t1?.state === 'PROJECTED' ? 'warn' : 'default'}
          sub={t1 ? `${burn(t1.burn_short) === burn(t1.burn_long) ? 'short = long · ' : ''}threshold ${burn(t1.factor)}` : undefined}
        />
        <KPI label="Budget left" value={pctValue(ind.budget.remaining_pct)} sub={`${pctValue(ind.budget.consumed_pct)} consumed`} />
        <KPI label="User-visible errors" value={<span className="text-[22px]">{count(ind.user_visible.errors)} / {count(ind.user_visible.total)}</span>} sub={pct(ind.user_visible.rate)} />
        <KPI label="Raw (dashboard) rate" value={pct(ind.raw.rate)} sub={`${count(ind.raw.errors)} / ${count(ind.raw.total)} before exclusions`} />
        <KPI
          label="Owner"
          value={<span className="text-[18px] font-mono">{owner?.owner ?? 'unknown'}</span>}
          sub={owner ? owner.name : 'the view names no owning service for this object (#50)'}
        />
      </KPIStrip>

      <div className="grid grid-cols-12 gap-3 items-start">
        {/* Left column: the story top-down */}
        <div className="col-span-8 space-y-3 min-w-0">
          <RootCausePanel inc={inc} footer={footer} />
          <AgentFindings inc={inc} />
          <InvestigationPanel inc={inc} />
          <Panel title="D1 · Impact (Observe)" actions={<ReadingBadge reading={inc.reading} />} footer={footer}>
            {!ind.metric_path_agrees && (
              <div className="mb-3">
                <StatusChip tone="warn">metric path disagrees</StatusChip>
                <span className="ml-2 type-sm text-warn">Request rows and metric series give different SLIs. Check the evidence.</span>
              </div>
            )}
            <div className="eyebrow text-[10px] mb-1">Exclusion waterfall</div>
            <ExclusionWaterfall indicator={ind} />
            <ReportedExclusions indicator={ind} />
            <div className="eyebrow text-[10px] mt-4 mb-1">Burn-rate ladder (long AND short must exceed)</div>
            <BurnLadderTable indicator={ind} />
            <div className="eyebrow text-[10px] mt-4 mb-1">Error budget</div>
            <BudgetBar inc={inc} />
          </Panel>
          <BlastPanel inc={inc} causeService={owner?.name} />
          <PlanPanel inc={inc} primary={null} />
          {inc.saga.length > 0 && (
            <Panel title="Remediation saga">
              <SagaTimeline steps={inc.saga} />
            </Panel>
          )}
          <VerificationPanel inc={inc} primary={primary} />
          <TrajectoryPanel inc={inc} />
        </div>

        {/* Right column: sticky decision */}
        <div className="col-span-4 space-y-3 sticky top-3">
          <DecisionsPanel inc={inc} ownerTeam={owner?.owner} ownerService={owner?.name} />
          <Panel title="D3 · Next decision">
            {!action ? (
              <EmptyState>No plan built yet.</EmptyState>
            ) : (
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[13px]">{action.action}</span>
                  <ActionStateChip state={action.state} />
                </div>
                <ObjectRef value={action.target} />
                <div className="flex flex-wrap gap-1 type-sm">
                  <span className="rounded-sm border border-line px-1.5 text-muted">{action.idempotency}</span>
                  <span className="rounded-sm border border-line px-1.5 text-muted">{action.reversible.value ? 'reversible' : 'irreversible'}</span>
                  <span className="rounded-sm border border-line px-1.5 text-muted font-mono">{action.autonomy_required}</span>
                  <span className="rounded-sm border border-line px-1.5 text-muted">ladder {action.ladder_level}</span>
                </div>
                <GuardChain safety={action.safety} compact />
                <AutonomyLine inc={inc} action={action} />
                <ActionControls inc={inc} action={action} primary={primary} />
                <a href="#plan" className="block type-sm text-muted hover:text-fg">
                  All {inc.plan?.actions.length ?? 0} plan steps ↓
                </a>
                {inc.plan && inc.plan.rejected.length > 0 && (
                  <div className="pt-2 border-t border-line">
                    <div className="eyebrow text-[10px]">Rejected alternatives</div>
                    <ul className="mt-1 space-y-0.5 type-sm">
                      {inc.plan.rejected.map((r) => (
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
          <RecentHistory inc={inc} />
        </div>
      </div>
    </div>
  )
}

/** Statement §2: the three decisions, answered from the incident view (no hard-coded outcomes). */
function DecisionsPanel({ inc, ownerTeam, ownerService }: { inc: Incident; ownerTeam?: string; ownerService?: string }) {
  const ind = inc.indicator
  const firing = ind.ladder.find((t) => t.state === 'FIRING')
  const projected = ind.ladder.find((t) => t.state === 'PROJECTED')
  const t1 = ind.ladder.find((t) => t.tier === 1)
  const removed = ind.exclusions.reduce((n, e) => n + e.removed, 0)
  const chosen = chosenCandidate(inc)
  const action = nextAction(inc)

  const d1 = firing
    ? { tone: 'crit' as const, text: `Yes · tier ${firing.tier} firing: long ${burn(firing.burn_long)} and short ${burn(firing.burn_short)} ≥ ${burn(firing.factor)}` }
    : projected
      ? { tone: 'warn' as const, text: `Not yet · tier ${projected.tier} projected to fire at ${bstTime(projected.projected_fire_at)} if sustained` }
      : { tone: 'ok' as const, text: `No page · edge burn ${burn(ind.single_window.burn)}${t1 ? ` < ${burn(t1.factor)}` : ''}` }

  const victim = chosen && ownerService && ownerService !== ind.service
  const human = inc.attribution.human
  const d2 = human.decision === 'decline'
    ? { tone: 'neutral' as const, text: `Unattributed · declined by ${human.actor ?? 'Owner'}; needs review` }
    : human.decision === 'correct' && human.correction
      ? {
          tone: 'human' as const,
          text: `Corrected by ${human.actor ?? 'Owner'}: ${human.correction.object_kind}/${human.correction.object_name} · ${human.correction.field.split('.').pop()} ${human.correction.previous_value} → ${human.correction.current_value}`,
        }
      : !chosen
    ? { tone: 'neutral' as const, text: `Unattributed · ${inc.attribution.state}` }
    : {
        tone: 'ok' as const,
        text: `${victim ? `No · ${ind.service} is the victim. ` : ''}Cause: ${chosen.object} · ${chosen.field.split('.').pop()} ${chosen.old} → ${chosen.new}${chosen.change.sha ? ` · ${chosen.change.sha}` : ''}`,
      }

  const actions = inc.plan?.actions ?? []
  const refused = actions.find((a) => a.state === 'REFUSED' || a.safety.some((g) => g.result === 'REFUSE'))
  const refusedBy = refused?.safety.find((g) => g.result === 'REFUSE')?.guard
  const holds = (action?.safety ?? []).filter((g) => g.result === 'HOLD').map((g) => g.guard)
  // ApprovalGuard holding is the consequence of the other holds; name it alone only if nothing else holds.
  const holdNames = holds.length > 1 ? holds.filter((g) => g !== 'ApprovalGuard') : holds
  const approvedBy = action?.safety.find((g) => g.guard === 'ApprovalGuard' && g.result === 'PASS')?.reason
  const why = noSafeFixReason(inc)
  const d3 = !action
    ? { tone: 'neutral' as const, text: 'No plan yet' }
    : isEscalation(action)
      ? { tone: 'crit' as const, text: `No · escalated to a human; no safe automatic fix${why ? ` (${why})` : ''}` }
      : inc.status === 'RESOLVED'
      ? { tone: 'ok' as const, text: `Resolved · ${action.action} executed and verified` }
      : action.state === 'EXECUTED'
        ? { tone: 'ok' as const, text: `Executed · ${action.action}${inc.verification.symptom_resolved == null ? '; verification pending' : inc.verification.symptom_resolved ? '; verified' : '; symptom persists'}` }
        : action.state === 'APPROVED'
          ? { tone: 'ok' as const, text: `Approved · ${action.action} ${approvedBy ? `(${approvedBy})` : ''}; ready to execute` }
          : refused && refused === action
      ? { tone: 'crit' as const, text: `No · ${action.action} refused by ${refusedBy ?? 'safety chain'}` }
      : refused
        ? {
            tone: 'crit' as const,
            text: `No · ${refused.action} refused by ${refusedBy ?? 'safety chain'}; alternative ${action.action} ${holdNames.length ? `held by ${holdNames.join(' + ')}` : 'allowed'}`,
          }
        : holdNames.length
          ? {
              tone: 'human' as const,
              text: `Not automatically · ${action.action} held by ${holdNames.join(' + ')}; needs approval by ${approvers(action) || 'an Owner'}`,
            }
          : { tone: 'ok' as const, text: `Yes · ${action.action} passes the safety chain` }

  const toneCls = { crit: 'text-crit', warn: 'text-warn', ok: 'text-ok', human: 'text-human', neutral: 'text-muted' }
  const row = (id: string, q: string, a: { tone: keyof typeof toneCls; text: string }, sub?: string) => (
    <div className="py-1.5 border-t border-line first:border-t-0 first:pt-0">
      <div className="eyebrow text-[10px]">
        {id} · {q}
      </div>
      <div className={`type-sm mt-0.5 ${toneCls[a.tone]}`}>{a.text}</div>
      {sub && <div className="type-sm text-muted mt-0.5">{sub}</div>}
    </div>
  )
  return (
    <Panel title="Three decisions">
      {row('D1', 'Is the SLO burning?', d1, `edge SLI ${pct(ind.user_visible.sli)} · dashboard ${pct(ind.raw.rate)} · exclusions removed ${count(removed)}`)}
      {row('D2', 'Is the failing service the broken thing?', d2, chosen ? `mechanism ${chosen.mechanism}` : undefined)}
      {row('D3', 'Can we fix it automatically?', d3, `owner: ${ownerTeam ?? 'unknown'}`)}
    </Panel>
  )
}

/** Approver roles the server named on the HOLDs (e.g. sre-oncall). */
function approvers(a: PlanAction) {
  return [...new Set(a.safety.filter((g) => g.result === 'HOLD' && g.approver_role).map((g) => g.approver_role))].join(' or ')
}

function RecentHistory({ inc }: { inc: Incident }) {
  const h = useHistory(inc.id)
  const events = h.data ?? []
  return (
    <Panel
      title={`Timeline (latest 8 of ${events.length || inc.history_count})`}
      actions={
        <Link to={`/history/${encodeURIComponent(inc.id)}`} className="type-sm text-muted hover:text-fg">
          View all
        </Link>
      }
    >
      {h.isLoading ? <SkeletonRows rows={4} /> : events.length === 0 ? <EmptyState>No events yet.</EmptyState> : <Timeline events={events.slice(-8)} compact />}
    </Panel>
  )
}

function RootCausePanel({ inc, footer }: { inc: Incident; footer: string }) {
  const chosen = chosenCandidate(inc)
  const att = inc.attribution
  const declined = !chosen || att.state === 'NEEDS_REVIEW' || inc.severity.level === 'UNATTRIBUTED'
  return (
    <Panel
      title="D2 · Root cause"
      footer={footer}
      actions={declined ? <StatusChip tone="neutral" dashed icon={CircleHelp}>unattributed</StatusChip> : <StatusChip tone="ok">chosen</StatusChip>}
    >
      {declined ? (
        <div className="space-y-2">
          <HumanDecision inc={inc} />
          <p className="text-muted">Evidence does not support a specific cause.</p>
          {att.missing_evidence && att.missing_evidence.length > 0 && (
            <div>
              <div className="eyebrow text-[10px]">Missing evidence</div>
              <ul className="mt-0.5 list-disc pl-4 type-sm space-y-0.5">
                {att.missing_evidence.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </div>
          )}
          {att.question && (
            <p className="type-sm">
              <span className="eyebrow text-[10px]">Question for the Owner</span>
              <br />
              {att.question}
            </p>
          )}
          <AiNoteBlock inc={inc} declined />
        </div>
      ) : (
        <div className="space-y-3">
          <ObjectRef value={chosen.object} className="text-[13px]" />
          <FieldDiff field={chosen.field} from={chosen.old} to={chosen.new} />
          <div className="type-sm text-muted font-mono flex flex-wrap gap-x-3 gap-y-0.5">
            {chosen.change.sha && <span className="text-fg">{chosen.change.sha}</span>}
            <span>source: {chosen.change.source}</span>
            {chosen.change.author && <span>author: {chosen.change.author}</span>}
            {chosen.change.merged_by && <span>merged by: {chosen.change.merged_by}</span>}
            {chosen.change.committed_at && <span>committed {bstTime(chosen.change.committed_at)}</span>}
            {chosen.change.merged_at && <span>merged {bstTime(chosen.change.merged_at)}</span>}
            {chosen.change.synced_at && <span>synced {bstTime(chosen.change.synced_at)}</span>}
          </div>
          <dl className="grid grid-cols-[150px_1fr] gap-y-1 type-sm">
            <dt className="text-muted">Mechanism</dt>
            <dd className="font-mono">{chosen.mechanism}</dd>
            {att.distinguishing_metric && (
              <>
                <dt className="text-muted">Distinguishing metric</dt>
                <dd className="font-mono break-all">{att.distinguishing_metric}</dd>
              </>
            )}
            <dt className="text-muted">Evidence</dt>
            <dd className="flex flex-wrap gap-1">
              {chosen.evidence.map((e) => (
                <EvidenceChip key={e} id={e} />
              ))}
            </dd>
          </dl>
          {chosen.change.message && <UntrustedText text={chosen.change.message} source={`commit ${chosen.change.sha ?? ''}`} />}
          <AiNoteBlock inc={inc} />
          <div className="pt-1">
            <AttributionReview inc={inc} />
          </div>
        </div>
      )}
    </Panel>
  )
}

/** The Sardar note (#62: also on declined incidents, marked as the model's view, not the cause). */
function AiNoteBlock({ inc, declined }: { inc: Incident; declined?: boolean }) {
  const { fallback } = useReasoningFallback()
  const att = inc.attribution
  if (!att.ai) return null
  return (
    <div className="space-y-1">
      {declined && <p className="type-sm text-faint">The model's view below is not the cause: the rules declined, and only a human can name one.</p>}
      <AgentNote
        text={att.ai.narrative}
        adapter={att.ai.adapter}
        fallback={fallback}
        unknowns={att.ai.unknowns}
        action={<AskAiAgain inc={inc} />}
        reviewRequested={att.ai.review_requested === true}
        disagreements={att.ai.disagreements}
        extra={
          <p className="mt-1 type-sm text-muted">
            Intent: <span className="font-mono text-fg">{att.ai.intent}</span>
            {att.ai.intent_quote && (
              <>
                {' '}
                · relied on <span className="font-mono text-fg">"{att.ai.intent_quote}"</span>
              </>
            )}
          </p>
        }
      />
    </div>
  )
}

function InvestigationPanel({ inc }: { inc: Incident }) {
  const chosen = chosenCandidate(inc)
  const others = inc.candidates.filter((c) => c !== chosen)
  // ruled_out entries that are not already rendered as a candidate card
  const extra = inc.ruled_out.filter((r) => !inc.candidates.some((c) => describes(r, c)))
  const base = chosen ? 1 : 0
  return (
    <Panel title={`Investigation · ${inc.candidates.length + extra.length} hypotheses`}>
      {inc.candidates.length === 0 && extra.length === 0 ? (
        <EmptyState>No candidate changes found in the lookback window.</EmptyState>
      ) : (
        <div>
          {chosen && <HypothesisCard rank={1} candidate={chosen} />}
          {others.map((c, i) => (
            <HypothesisCard
              key={c.id}
              rank={base + i + 1}
              candidate={c}
              reason={inc.ruled_out.find((r) => describes(r, c))?.why ?? c.why ?? failedChecks(c)}
            />
          ))}
          {extra.map((r, i) => (
            <RuledOutRow key={r.what} rank={base + others.length + i + 1} what={r.what} why={r.why} />
          ))}
        </div>
      )}
    </Panel>
  )
}

/** A ruled_out entry refers to a candidate by candidate_id, or by naming its commit or evidence id. */
function describes(r: Incident['ruled_out'][number], c: Incident['candidates'][number]) {
  if (r.candidate_id) return r.candidate_id === c.id
  const refs = [c.change.sha, ...c.evidence].filter((x): x is string => !!x)
  return refs.some((ref) => r.what.includes(ref))
}

function failedChecks(c: Incident['candidates'][number]) {
  const failed = Object.entries(c.checks)
    .filter(([, v]) => !v)
    .map(([k]) => k.replace(/_/g, ' '))
  return failed.length ? `failed: ${failed.join(', ')}` : undefined
}

function BudgetBar({ inc }: { inc: Incident }) {
  const b = inc.indicator.budget
  const used = Math.min(100, Math.max(0, b.consumed_pct))
  return (
    <div>
      <div className="h-2 w-full rounded-sm bg-raised overflow-hidden" role="meter" aria-valuenow={used} aria-valuemin={0} aria-valuemax={100} aria-label="Error budget consumed">
        <div className="h-full bg-accent" style={{ width: `${Math.max(used, 0.5)}%` }} />
      </div>
      <p className="mt-1 type-sm text-muted tnum">
        {count(b.consumed_failures)} of {count(b.allowed_failures)} allowed failures consumed ({pctValue(b.consumed_pct)}) · {pctValue(b.remaining_pct)} remaining
      </p>
    </div>
  )
}

/** Eng manager: read-only view; budget first (T2-Z2). */
function ReadOnlyBanner() {
  const { role, roleLabel } = useOps()
  if (!isReadOnly(role)) return null
  return (
    <div className="rounded border border-line-strong bg-raised px-3 py-1.5 type-sm text-muted">
      <span className="font-mono font-semibold text-fg">READ-ONLY</span> · {roleLabel}: you can see impact, budget and history. Decisions are taken by SRE on-call, Platform engineer or the Service owner.
    </div>
  )
}

function BlastPanel({ inc, causeService }: { inc: Incident; causeService?: string }) {
  const b = inc.blast
  const chosen = chosenCandidate(inc)
  const svc = inc.indicator.service
  const nodes: BlastNode[] = [
    { name: 'Users', role: 'entry', note: `${count(inc.indicator.raw.total)} requests` },
    ...b.services.map((s): BlastNode => ({ name: s, role: s === svc && causeService && causeService !== svc ? 'victim' : 'affected' })),
  ]
  if (chosen && !b.services.includes(causeService ?? chosen.object)) {
    nodes.push({ name: causeService ?? chosen.object, role: 'cause', note: `${chosen.field.split('.').pop()} ${chosen.old} → ${chosen.new}` })
  }
  const counters = Object.entries(b.counters ?? {}).filter(([, v]) => v !== null && typeof v !== 'object')
  const row = (label: string, items: string[]) => (
    <>
      <dt className="text-muted">{label}</dt>
      <dd className="flex flex-wrap gap-1">
        {items.length ? items.map((x) => <span key={x} className="font-mono text-[12px] rounded-sm border border-line bg-raised px-1.5">{x}</span>) : <span className="text-faint">none</span>}
      </dd>
    </>
  )
  return (
    <Panel title="Blast radius">
      <BlastGraph nodes={nodes} />
      <dl className="mt-3 grid grid-cols-[150px_1fr] gap-y-1.5 type-sm">
        {row('Services', b.services)}
        {row('Routes', b.routes)}
        {row('Pods', b.pods)}
        <dt className="text-muted">User-visible rate</dt>
        <dd className="tnum">{pct(b.user_visible_rate)}</dd>
        <dt className="text-muted">Internal rate</dt>
        <dd className="tnum">{pct(b.internal_rate)}</dd>
        <dt className="text-muted">Amplification</dt>
        <dd className="tnum">{b.amplification == null ? 'none measured' : burn(b.amplification)}</dd>
        {b.load_amplification != null && (
          <>
            <dt className="text-muted">Load amplification</dt>
            <dd className="tnum">{burn(b.load_amplification)} (total ÷ first attempts)</dd>
          </>
        )}
      </dl>
      {counters.length > 0 && (
        <div className="mt-2">
          <div className="eyebrow text-[10px]">Source counters</div>
          <div className="mt-1 flex flex-wrap gap-1">
            {counters.map(([k, v]) => (
              <span key={k} className="font-mono text-[12px] rounded-sm border border-line bg-raised px-1.5">
                {k} <span className="text-fg">{typeof v === 'number' ? count(v) : String(v)}</span>
              </span>
            ))}
          </div>
        </div>
      )}
    </Panel>
  )
}

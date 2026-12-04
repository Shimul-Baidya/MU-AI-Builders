/**
 * R14 Learn, display side (MASTER_PLAN §5.15), used while the backend has no `/calibration` or
 * `/incidents/{id}/pir`. Everything is computed from the stored incident views and their append-only
 * history: the organisers' ground truth is withheld, so "correct" here means "upheld by the operator".
 */
import type { HistoryEvent, Incident } from '@/api/types'
import { bstDateTime, burn, pct } from './format'

export interface CalibrationRow {
  metric: string
  value: number | null
  numerator: number
  denominator: number
  basis: string
}

export interface Calibration {
  rows: CalibrationRow[]
  perIncident: {
    id: string
    scenario?: string
    attributed: boolean
    human: string | null
    citations: number
    validCitations: number
    invalid: string[]
  }[]
}

const decisionOf = (inc: Incident, history: HistoryEvent[] | undefined): string | null => {
  if (inc.attribution?.human?.decision) return inc.attribution.human.decision
  const ev = [...(history ?? [])].reverse().find((e) => /attribution_(confirmed|corrected|declined)|cause_(confirmed|corrected)|correction_recorded/.test(e.type))
  if (!ev) return null
  if (/confirm/.test(ev.type)) return 'confirm'
  if (/correct/.test(ev.type)) return 'correct'
  return 'decline'
}

/** Attribution precision, correct-abstention rate and evidence-path validity over every stored incident. */
export function calibrate(incidents: Incident[], histories: Record<string, HistoryEvent[] | undefined>): Calibration {
  let confirmed = 0
  let corrected = 0
  let abstained = 0
  let abstainUpheld = 0
  let abstainOverturned = 0
  let cited = 0
  let valid = 0
  const perIncident: Calibration['perIncident'] = []
  for (const inc of incidents) {
    const attributed = !!inc.attribution?.candidate_id
    const human = decisionOf(inc, histories[inc.id])
    if (attributed) {
      if (human === 'confirm') confirmed++
      else if (human === 'correct') corrected++
    } else {
      abstained++
      if (human === 'correct') abstainOverturned++
      else if (human === 'confirm' || human === 'decline') abstainUpheld++
    }
    const ids = new Set<string>()
    for (const c of inc.candidates ?? []) for (const e of c.evidence ?? []) ids.add(e)
    const invalid = [...ids].filter((e) => !inc.evidence?.[e] || !inc.evidence[e].query)
    cited += ids.size
    valid += ids.size - invalid.length
    perIncident.push({ id: inc.id, scenario: inc.scenario, attributed, human, citations: ids.size, validCitations: ids.size - invalid.length, invalid })
  }
  const ratio = (n: number, d: number) => (d ? n / d : null)
  return {
    rows: [
      {
        metric: 'Attribution precision',
        value: ratio(confirmed, confirmed + corrected),
        numerator: confirmed,
        denominator: confirmed + corrected,
        basis: 'attributions a human confirmed ÷ attributions a human reviewed (confirmed or corrected)',
      },
      {
        metric: 'Correct-abstention rate',
        value: ratio(abstainUpheld, abstainUpheld + abstainOverturned),
        numerator: abstainUpheld,
        denominator: abstainUpheld + abstainOverturned,
        basis: `declines the operator upheld ÷ declines the operator reviewed (${abstained} declined in total)`,
      },
      {
        metric: 'Evidence-path validity',
        value: ratio(valid, cited),
        numerator: valid,
        denominator: cited,
        basis: 'cited evidence IDs that exist in the store and carry a query ÷ all cited IDs',
      },
    ],
    perIncident,
  }
}

export interface CorrectionRow {
  incident: string
  scenario?: string
  ts: string
  actor?: string
  role?: string
  scope: string
  what: string
  rationale?: string
}

/** Every operator correction (attribution corrections and plan edits), newest first. */
export function corrections(incidents: Incident[], histories: Record<string, HistoryEvent[] | undefined>): CorrectionRow[] {
  const rows: CorrectionRow[] = []
  for (const inc of incidents) {
    const seen = new Set<string>()
    for (const e of histories[inc.id] ?? []) {
      if (!/correction_recorded|plan_edited|attribution_corrected/.test(e.type)) continue
      const d = (e.detail ?? {}) as Record<string, unknown>
      const after = (e.after ?? d.after ?? d.correction ?? {}) as Record<string, unknown>
      const scope =
        (d.scope_key as string | undefined) ??
        (after.object_kind && after.object_name ? `${after.object_kind}/${after.object_name}${after.field ? `/${after.field}` : ''}` : e.type)
      const key = `${e.ts}|${scope}`
      if (seen.has(key)) continue
      seen.add(key)
      rows.push({
        incident: inc.id,
        scenario: inc.scenario,
        ts: e.ts,
        actor: e.actor,
        role: e.role,
        scope,
        what: after.previous_value !== undefined ? `${String(after.previous_value)} → ${String(after.current_value)}${after.change_event ? ` (${String(after.change_event)})` : ''}` : (e.reason ?? e.type),
        rationale: (d.rationale as string | undefined) ?? (e.reason !== undefined && after.previous_value !== undefined ? e.reason : undefined),
      })
    }
    const c = inc.attribution?.human?.correction
    if (c && !rows.some((r) => r.incident === inc.id && r.scope.startsWith(`${c.object_kind}/${c.object_name}`)))
      rows.push({
        incident: inc.id,
        scenario: inc.scenario,
        ts: inc.attribution.human.ts ?? '',
        actor: inc.attribution.human.actor,
        role: inc.attribution.human.role,
        scope: `${c.object_kind}/${c.object_name}/${c.field}`,
        what: `${c.previous_value} → ${c.current_value} (${c.change_event})`,
        rationale: inc.attribution.human.rationale,
      })
  }
  return rows.sort((a, b) => b.ts.localeCompare(a.ts))
}

/** Post-incident review as markdown: a timeline from the event stream plus the analysis (template, no LLM). */
export function pirMarkdown(inc: Incident, history: HistoryEvent[]): string {
  const chosen = inc.candidates?.find((c) => c.id === inc.attribution?.candidate_id)
  const ind = inc.indicator
  const t1 = ind?.ladder?.[0]
  const lines: string[] = []
  lines.push(`# Post-incident review · ${inc.id}`)
  lines.push('')
  lines.push(`_${inc.title}_`)
  lines.push('')
  lines.push(`- **Status:** ${inc.status} · **Severity:** ${inc.severity?.level} (${inc.severity?.reason})`)
  lines.push(`- **Decision time:** ${bstDateTime(inc.decision_time)} · reading: ${inc.reading}${inc.scenario ? ` · scenario ${inc.scenario}` : ''}`)
  lines.push(`- **Generated:** ${bstDateTime(new Date().toISOString())} from the stored view and ${history.length} history events (template, no model)`)
  lines.push('')
  lines.push('## Impact (D1: are users hurt?)')
  if (ind) {
    lines.push(`- Measured at ${ind.measured_at}: ${ind.raw.errors} of ${ind.raw.total} requests failed (${pct(ind.raw.rate)} raw).`)
    for (const x of ind.exclusions.filter((e) => e.removed)) lines.push(`- Excluded \`${x.id}\`: ${x.explain}.`)
    lines.push(`- User-visible: ${ind.user_visible.errors} of ${ind.user_visible.total} (${pct(ind.user_visible.rate)}), SLI ${pct(ind.user_visible.sli, 3)} against ${pct(ind.objective, 1)}.`)
    if (t1) lines.push(`- Tier 1 (${t1.long}/${t1.short}): burn ${burn(t1.burn_long)} / ${burn(t1.burn_short)} → ${t1.state}.`)
    lines.push(`- Error budget consumed: ${pct((ind.budget.consumed_pct ?? 0) / 100, 2)} of ${ind.budget.allowed_failures ? Math.round(ind.budget.allowed_failures) : '—'} allowed failures.`)
  }
  lines.push('')
  lines.push('## Cause (D2: what is broken?)')
  if (chosen) {
    lines.push(`- **${chosen.object}** · \`${chosen.field}\` · ${chosen.old} → ${chosen.new}${chosen.change?.sha ? ` · ${chosen.change.sha}` : ''}${chosen.change?.author ? ` by ${chosen.change.author}` : ''}.`)
    lines.push(`- Mechanism: ${chosen.mechanism}`)
    lines.push(`- Evidence: ${chosen.evidence.join(', ')}`)
  } else {
    lines.push(`- No cause attributed (NEEDS_REVIEW).${inc.attribution?.question ? ` Question asked: ${inc.attribution.question}` : ''}`)
    for (const m of inc.attribution?.missing_evidence ?? []) lines.push(`- Missing: ${m}`)
  }
  for (const r of inc.ruled_out ?? []) lines.push(`- Ruled out: ${r.what}: ${r.why}`)
  if (inc.attribution?.ai?.narrative) {
    lines.push('')
    lines.push(`> AI narrative (${inc.attribution.ai.adapter}): ${inc.attribution.ai.narrative}`)
    for (const u of inc.attribution.ai.unknowns ?? []) lines.push(`> - still unknown: ${u}`)
  }
  const h = inc.attribution?.human
  if (h?.decision) lines.push(`- Human decision: **${h.decision}** by ${h.actor ?? '—'} (${h.role ?? '—'}) ${h.ts ? bstDateTime(h.ts) : ''}${h.rationale ? `: "${h.rationale}"` : ''}`)
  lines.push('')
  lines.push('## Remediation (D3: is it safe?)')
  for (const a of inc.plan?.actions ?? []) {
    const blocked = a.safety.filter((s) => s.result !== 'PASS')
    lines.push(`- ${a.action} on ${a.target}: **${a.state}**${blocked.length ? ` · ${blocked.map((s) => `${s.guard} ${s.result}: ${s.reason}`).join('; ')}` : ' · all guards pass'}`)
  }
  for (const r of inc.plan?.rejected ?? []) lines.push(`- Not proposed: ${r.action}: ${r.why}`)
  if (inc.saga?.length) lines.push(`- Saga: ${inc.saga.map((s) => `${s.step} (${s.state})`).join(' → ')}`)
  lines.push('')
  lines.push('## Verification')
  lines.push(`- Cause removed: ${fmtBool(inc.verification?.cause_removed)} · Symptom resolved: ${fmtBool(inc.verification?.symptom_resolved)}`)
  lines.push('')
  lines.push('## Timeline (BST)')
  lines.push('')
  lines.push('| Time | Event | Who | Detail |')
  lines.push('|---|---|---|---|')
  for (const e of history)
    lines.push(`| ${bstDateTime(e.ts)} | ${e.type} | ${[e.actor, e.role].filter(Boolean).join(' · ') || '—'} | ${(e.reason ?? '').replace(/\|/g, '\\|').replace(/\n/g, ' ').slice(0, 160)} |`)
  lines.push('')
  lines.push('## What we learn')
  lines.push(h?.decision === 'correct' ? '- The operator corrected the attribution; the correction is stored with its scope key and reused on later attributions.' : '- No correction recorded on this incident.')
  lines.push('- Every step above is an append-only event; nothing in this review was edited by hand.')
  return lines.join('\n')
}

function fmtBool(v: boolean | null | undefined) {
  return v === true ? 'yes' : v === false ? 'no' : 'not recorded'
}

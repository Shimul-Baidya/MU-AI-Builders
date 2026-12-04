# CHA-BAGAN OPS AI — Frontend Design System

**Owner:** Ziad. **Scope:** visual design, layout, components, copy, interaction for `frontend/**`.
**Precedence:** This file **replaces only the "Design language" paragraph of `docs/MASTER_PLAN.md` §3** (the tea-green theme). Everything else in MASTER_PLAN stays in force: screens S1–S8, routes, the API contract (§4.5, §6.1), and features per checkpoint. If this file and the API contract disagree, the API contract wins.

**Direction in one line:** professional infrastructure software that happens to have an investigation agent inside it. Think Datadog's operational density, Grafana's overview, Honeycomb's evidence exploration and Rootly's incident workflow, unified into one consistent product. **It must not look like an "AI product".**

---

## 1. Principles

1. **Evidence over assertion.** Every conclusion on screen (cause, severity, refusal) shows *why*, and every ID is clickable down to the raw log, span, metric, commit or query. The operator never has to trust the agent blindly.
2. **Density with order.** Compact, multi-panel, tabular. Separate panels with 1px low-contrast borders and small 3–4px corners, Grafana-style. Whitespace is for grouping, not decoration.
3. **One primary action per screen.** Only the single most important action (for example **Approve revert**) gets the filled accent button. Everything else is secondary/ghost. (Grafana's refreshed theme uses the same rule for its primary colour.)
4. **Status = text + icon + colour.** Never colour alone. `HELD` is a chip with a pause icon and the word HELD.
5. **Machine vs human is always visible.** Anything the agent produced carries a small `SARDAR` tag. Anything a person decided carries `OWNER · <name> · <role>`. Refusals name the guard that refused.
6. **Honest data.** Every number comes from the API. No placeholder metrics, no fake sparklines, no "illustrative" values in the running app. Loading and empty states are designed, not skipped.
7. **Calm.** Minimal motion (≤150 ms fades/slides only), no pulsing except one live dot, no celebration animations.

---

## 2. Anti-slop rules (hard bans)

Reject any generated UI that has:
- Gradients (backgrounds, text or buttons), glows, neon, glassmorphism, blurred blobs, noise textures.
- ✨ sparkles, 🤖 robots, brains, magic wands, emojis anywhere in the UI.
- Phrases like "AI-powered", "Ask AI", "magic", "smart insights", or "Hi! I'm your assistant". There is **no chat box** (the statement says a chatbot does not count).
- Purple/indigo SaaS default theme, or untouched shadcn/ui default styling.
- Cards with `rounded-2xl`, big drop shadows, or `p-8` padding everywhere. Oversized hero headers, centred marketing text.
- A giant AI summary paragraph at the top. The narrative is ≤ 3 lines with an expander.
- Icon-in-a-circle feature grids, testimonial-style blocks, "Welcome back!" banners.
- Random decorative charts without axes or units.
- Inconsistent spacing, mixed corner radii, more than 2 font families.
- Lorem ipsum, made-up numbers, or "Illustrative data" labels in the shipped app.

---

## 3. Design tokens

### 3.1 Colour (dark industrial)
| Token | Hex | Use |
|---|---|---|
| `--bg` | `#111820` | App background |
| `--bg-sidebar` | `#151E28` | Sidebar, top bar |
| `--panel` | `#1B2632` | Panels, tables, drawers |
| `--panel-raised` | `#212E3B` | Hover rows, popovers, selected tab |
| `--border` | `#303D49` | All 1px borders and dividers |
| `--border-strong` | `#3E4D5B` | Focused inputs, active panel |
| `--text` | `#E6EDF3` | Primary text |
| `--text-muted` | `#93A1AE` | Labels, secondary text, axes |
| `--text-faint` | `#64727F` | Disabled, placeholders, timestamps in tables |
| `--accent` | `#D69B45` | Muted amber: brand mark, the one primary button, active nav marker, focus ring, selected chart series |
| `--accent-fg` | `#111820` | Text on accent |

**Semantic status colours.** Use them for chip text and border at 100%, and for chip background at 12% alpha:

| Token | Hex | Meaning (always with label + icon) |
|---|---|---|
| `--crit` | `#E5534B` | SEV-1, FIRING, REFUSED, ERROR, symptom persists |
| `--warn` | `#D69B45` | SEV-2, DEGRADED, warning, projected-to-fire |
| `--human` | `#539BF5` | HELD / AWAITING APPROVAL / needs Owner input (blue = "a human must decide") |
| `--ok` | `#4CAF7A` | PASS, healthy, RESOLVED, cause removed, recovered |
| `--neutral` | `#6E7B88` | SEV-3, INSUFFICIENT DATA, not evaluated, skipped |
| `--agent` | `#A48BD6` | Used **only** as the 2px left rule and text of the `SARDAR` tag on agent-produced content. Never as a fill. |

**Chart palette** (in this order): `#D69B45`, `#539BF5`, `#4CAF7A`, `#A48BD6`, `#E5534B`, `#6FC1C9`.
- Objective/target line: `--text-muted`, dashed `4 4`.
- Threshold line: `--crit`, dashed.
- Excluded traffic: `--neutral` with 40% opacity hatching.

### 3.2 Typography
- **Inter** for UI and **JetBrains Mono** for anything machine-ish: IDs (`INC-0042`, `MET-A4`), commit SHAs, field paths, object refs, queries, label sets, raw log lines, JSON. Install with `@fontsource-variable/inter` and `@fontsource/jetbrains-mono`.
- All numbers use `font-variant-numeric: tabular-nums`.

| Style | Size / line-height / weight | Use |
|---|---|---|
| `eyebrow` | 11 / 16 / 600, mono, uppercase, letter-spacing 0.08em, `--text-muted` | Panel titles, section labels ("ROOT CAUSE", "EVIDENCE") |
| `body` | 13 / 20 / 400 | Default |
| `body-sm` | 12 / 16 / 400 | Tables, chips, meta |
| `title` | 15 / 22 / 600 | Panel headings |
| `page` | 18 / 26 / 600 | Page title / incident title |
| `kpi` | 28 / 32 / 600, tabular | KPI values (99.30%, 142×, 08m) |
| `mono` | 12 / 18 / 450 | Code, IDs, queries |

### 3.3 Shape, space, elevation
- 4px spacing grid (Tailwind default). Panel padding 12px; table cell `px-3 py-1.5`; row height 32px (28px for dense tables).
- Radius: **4px** for panels, inputs and buttons; **3px** for chips. Nothing larger.
- Borders: 1px `--border` everywhere. No shadows except popovers/drawers (`0 8px 24px rgba(0,0,0,.4)`).
- Icons: Lucide, 14px in tables/chips and 16px in buttons/nav, `stroke-width 1.75`.

### 3.4 Tailwind + shadcn wiring (do this once in T0-3)
`src/styles/tokens.css`:
```css
:root{
  --bg:#111820;--bg-sidebar:#151E28;--panel:#1B2632;--panel-raised:#212E3B;
  --border:#303D49;--border-strong:#3E4D5B;--text:#E6EDF3;--text-muted:#93A1AE;--text-faint:#64727F;
  --accent:#D69B45;--accent-fg:#111820;
  --crit:#E5534B;--warn:#D69B45;--human:#539BF5;--ok:#4CAF7A;--neutral:#6E7B88;--agent:#A48BD6;
  /* shadcn variables mapped to ours (HSL not required if using hex in tailwind config) */
  --radius:4px;
}
html,body{background:var(--bg);color:var(--text);font:400 13px/20px "Inter Variable",system-ui,sans-serif;}
.mono{font-family:"JetBrains Mono",ui-monospace,monospace;}
.tnum{font-variant-numeric:tabular-nums;}
```
`tailwind.config.ts` → `theme.extend.colors`: `bg, sidebar, panel, raised, line (border), line-strong, fg (text), muted, faint, accent, crit, warn, human, ok, neutral, agent`, each mapped to `var(--…)`. Set `borderRadius: { DEFAULT:'4px', sm:'3px' }` and `fontFamily: { sans:['Inter Variable',...], mono:['JetBrains Mono',...] }`. Override every shadcn component's classes to use these tokens. Remove shadcn's default `rounded-lg`, `shadow-sm` and `ring-offset` styling.

---

## 4. App shell and navigation

```
┌──────────────┬────────────────────────────────────────────────────────────────────────────┐
│ ▣ CHA-BAGAN   │ Incidents / INC-0042           [fixtures · part1]  Role ▾  Autonomy L1 ▾  ● API ok  02:05:00 BST  [ KILL SWITCH ] │
│ OPS CONTROL   ├────────────────────────────────────────────────────────────────────────────┤
│ PLATFORM      │                                                                            │
│ ● Operational │                              page content                                  │
│               │                                                                            │
│ OPERATE       │                                                                            │
│  Overview     │                                                                            │
│  Incidents  3 │                                                                            │
│  Services     │                                                                            │
│  Changes      │                                                                            │
│  Agent Activity│                                                                           │
│  Audit History│                                                                            │
│ TOOLS         │                                                                            │
│  Scenario Lab │                                                                            │
│  SLO Lab      │                                                                            │
│  Configuration│                                                                            │
│  Platform     │                                                                            │
│  Learn        │                                                                            │
└──────────────┴────────────────────────────────────────────────────────────────────────────┘
```
- **Sidebar:** 224px wide (collapses to 56px icons). Brand block: a small square amber mark + "CHA-BAGAN" (title, 600) + "OPS CONTROL PLATFORM" (eyebrow). Under it, a system state line ("● Operational" / "● Degraded" / "● Read-only") in the matching semantic colour.
- **Active nav item:** `--panel-raised` background + 2px amber left bar. Count badges are mono, muted.
- **Top bar (44px):**
  - Breadcrumb.
  - Environment pill (`fixtures` | `live` + `reading: part1|corrected`).
  - Role switcher (SRE on-call · Platform engineer · Service owner · Eng manager).
  - Autonomy select (L0–L3).
  - API/worker health dot.
  - BST clock.
  - **KILL SWITCH**: an outlined `--crit` button. When ON it is filled red, says "KILL SWITCH ON · L0", and a 28px red banner appears under the top bar.
- **Degraded banner** (28px, under the top bar): `--warn` for "AI unavailable — rules fallback active" and "Telemetry backup path in use"; `--crit` for "Read-only: audit store unreachable, actions disabled".

### Route map (compatible with MASTER_PLAN §3)
| Nav item | Route | MASTER_PLAN screen |
|---|---|---|
| Overview | `/` | S1 Command Center |
| Incidents | `/incidents`, `/incidents/:id` | S2 Incident Commander |
| Services | `/services` | new (blast radius / dependency graph; R3) |
| Changes | `/changes` | new (four change sources, revisions; R10) |
| Agent Activity | `/agent` (+ `/incidents/:id#trajectory`) | trajectory views (R15) |
| Audit History | `/history`, `/history/:entityId` | S8 |
| Scenario Lab | `/lab` | S3 |
| SLO Lab | `/slo` | S5 |
| Configuration | `/config` | S4 |
| Platform | `/platform` | S6 |
| Learn | `/learn` | S7 |

---

## 5. Core components (`src/components/ops/*`)

Build these once and use them everywhere.

| Component | Spec |
|---|---|
| `Panel` | `bg-panel border border-line rounded`. 32px header with eyebrow title on the left and actions (ghost icon buttons) on the right. Body `p-3`. Optional `footer` with muted meta ("Query: … · 2 s ago"). |
| `StatusChip` | Height 20px, `px-1.5`, 3px radius, 12% tinted bg, 100% border/text, Lucide icon 12px + UPPERCASE label 11px/600. Variants: `crit warn human ok neutral`. Icons: crit `octagon-x`, warn `triangle-alert`, human `pause-circle`, ok `check`, neutral `minus`. |
| `SevBadge` | `SEV-1` crit, `SEV-2` warn, `SEV-3` neutral, `UNATTRIBUTED` neutral dashed border. Hover shows `severity.reason`. |
| `LifecycleStatus` | One of the 10 statuses from §9 of the statement, mono, with semantic colour (AWAITING_APPROVAL = human, ESCALATED = crit, RESOLVED = ok, others neutral). |
| `KPI` | eyebrow label, `kpi` value, a delta/subtext line in `body-sm` muted ("objective 99.90% · 5m window"). No sparkline unless real data exists. |
| `IdChip` | Mono 12px, `--panel-raised` bg, click → opens `EvidenceDrawer` or navigates. Prefix colour dot by kind: MET amber, LOG blue, SPN green, CFG violet, CHG neutral. |
| `ObjectRef` | Mono `DestinationRule/ledger-service` with a copy button on hover. |
| `FieldDiff` | Mono block: `trafficPolicy.connectionPool.tcp.maxConnections` on line 1, then `− 200` in crit-tinted bg and `+ 20` in ok-tinted bg (git-diff style). |
| `EvidenceDrawer` | Right drawer, 560px. Header: IdChip + kind + source adapter (`fixture` / `prometheus`). Sections: **Query** (mono, copy, "Open in Grafana" when live), **Result** (table/series/raw JSON), **Why it matters** (one line), **Linked** (other IDs joined by trace_id/request_id), **Gaps** (failed joins). |
| `GuardChain` | Horizontal row of 8 small chips in the fixed order (Human recency → Emergency → Self-heal owner → Sync window → Idempotency → Blast radius → Autonomy → Approval). States: PASS ok, HOLD human, REFUSE crit, n/a neutral. The first non-pass guard is expanded below: "HumanRecencyGuard · HOLD · farhana.akter changed this 10 min ago (< 30 min)". |
| `StageStepper` | The 8 stages Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn as a thin segmented bar. Each segment shows done (ok), active (accent), ended-here (crit or human, with reason in a tooltip), or not reached (faint). |
| `BurnLadderTable` | Columns: Tier, Long, Short, Threshold, Burn long, Burn short, State. State chip: FIRING crit / not firing ok / INSUFFICIENT DATA neutral / PROJECTED warn ("fires 02:06:05 if sustained"). Below it, a single line "Single 5m window: 142× (not used for paging)". |
| `ExclusionWaterfall` | Horizontal waterfall bar (Recharts) raw → −canary → −rate-limited → −retries → user-visible, with counts. Below it, a table: Rule · Removed · SLI without this rule · Explain (mono). |
| `HypothesisCard` | Compact row card: rank number, ObjectRef + field, mechanism chip, 4 check marks (mechanism / direction / before onset / binding), evidence IdChips, and a verdict chip (CHOSEN ok / RULED OUT neutral, with the reason inline). |
| `AgentNote` | 2px `--agent` left rule, a `SARDAR` mono tag (agent colour), text ≤ 3 lines + "Show reasoning". Includes **Still unknown** bullets. Never presents a confidence percentage. |
| `HumanStamp` | `OWNER · Ziad · SRE on-call · 02:09:14 BST · "rationale…"`. |
| `ActionRow` | Ladder level number, action name (mono), target ObjectRef, badges (idempotent / reversible / blast radius / L-level), GuardChain, state chip, buttons (Approve = primary only if it's the page's main action; Edit, Reject = ghost). Disabled buttons show the reason in a tooltip ("Requires SRE or Platform engineer role"). |
| `SagaTimeline` | Vertical steps: Open PR → CI → Approval → Merge → Sync confirmed → Verify. Each step has a status dot, a timestamp (mono) and a link (PR id, sync revision). Compensation steps show indented in crit with an "undo" icon. |
| `VerifyChart` | Indicator line vs objective (dashed) with the hold period shaded `--panel-raised`. Two big ticks above it: **Cause removed** ✓/✗ and **Symptom resolved** ✓/✗. |
| `TrajectoryStep` | Row: step #, tool (mono), args (collapsed JSON), result digest, guardrail chips (Input/Tool/Output/Policy/Budget: pass ok or REJECTED crit with layer name), tokens, duration (ms). Rejected model output shows the raw text in mono with crit left rule. |
| `Timeline` | Audit events: time (mono), event type (mono), actor (SARDAR tag or HumanStamp), note/before→after. |
| `DataTable` | Sticky header (`--panel-raised`, eyebrow text), 32px rows, hover raised, numeric columns right-aligned tnum, mono for IDs. Sort + filter in the header. No zebra stripes. |
| `EmptyState` | Small muted icon + one sentence + one action ("No incidents. Inject a scenario from Scenario Lab."). |
| `ErrorToast` | Shows the API `error` code in mono + `message` + `detail` (e.g. `RECENT_HUMAN_CHANGE · tanvir.ahmed changed it 22 min ago · incident left in AWAITING_APPROVAL`). |

---

## 6. Screen layouts

### 6.1 Overview `/` (S1)
- **Row 1, KPI strip (6):** Edge availability (SLI) · Error budget remaining · Burn (short/long) · Active incidents (by severity) · Actions awaiting approval · Agent status (autonomy, kill switch).
- **Row 2:** left 8 cols **Services** DataTable (Service · Owner · Edge path · SLI · Budget left · Burn 5m/1h · Tier state · Open incidents). Right 4 cols **Alerts** panel (the 3 platform alerts + SLO alerts, fire/clear times).
- **Row 3:** **Active incidents** table (ID · Title · SEV · Status · Service · Age · Next step), with a row click to the incident.

### 6.2 Incident investigation `/incidents/:id` (S2) — the defining screen
```
INCIDENT / INC-0042                                                        [SEV-1] [AWAITING_APPROVAL]
Ledger connection overflow                                      payments-api · edge · opened 02:05 BST
[Collect]━[Observe]━[Correlate]━[Attribute]━[Decide]━[Remediate]●[Verify]○[Learn]○
┌ EDGE SLI ────┬ BURN (5m / 1h) ┬ BUDGET LEFT ┬ USER-VISIBLE ERR ┬ DURATION ┬ OWNER ────────────┐
│ 85.80%       │ 142× / 142×     │ 98.36%      │ 4,260 / 30,000    │ 08m      │ TEAM-LEDGER      │
└──────────────┴────────────────┴─────────────┴──────────────────┴──────────┴──────────────────┘
┌───────────── left 8 cols ─────────────────────────────┐ ┌──── right 4 cols (sticky) ─────────┐
│ ROOT CAUSE                                    CHOSEN  │ │ NEXT DECISION                      │
│ DestinationRule/ledger-service                        │ │ Revert connection-pool change      │
│ trafficPolicy.connectionPool.tcp.maxConnections       │ │ GuardChain: ✓ ⏸ ✓ ✓ ✓ ✓ ✓ ⏸        │
│ − 200                                                  │ │ HOLD · HumanRecencyGuard           │
│ + 20                                                   │ │ farhana.akter · 10 min ago         │
│ a41f9c2 · farhana.akter · committed 01:55 · synced 01:56│ │ [ Approve revert ]  Edit  Reject  │
│ Mechanism: upstream overflow (UO @ source)            │ ├────────────────────────────────────┤
│ Distinguishing metric: upstream_rq_pending_overflow   │ │ WHAT IS BURNING  edge SLI 85.8%    │
│ Evidence: [MET-A4] [LOG-A1] [SPN-A3] [CFG-014]        │ │ WHAT IS BROKEN   DR/ledger-service │
│ SARDAR │ "hotfix … during freeze" reads as possibly    │ │ WHAT TO DO       revert via PR     │
│        │ deliberate. Still unknown: whether ledger…    │ │ WHO OWNS IT      TEAM-LEDGER       │
│ [Confirm] [Correct] [Decline]                         │ ├────────────────────────────────────┤
├───────────────────────────────────────────────────────┤ │ TIMELINE (latest 8)                │
│ INVESTIGATION (hypotheses)                             │ │ 02:05 incident_detected  SARDAR    │
│ 1 DR/ledger-service maxConnections 200→20   CHOSEN    │ │ 02:05 cause_attributed   SARDAR    │
│ 2 DR/ledger-service maxConnections 100→200  RULED OUT │ │ 02:06 approval_requested SARDAR    │
│   raised the limit (wrong direction)                  │ │ …   view all →                     │
│ 3 ledger-service down                       RULED OUT │ └────────────────────────────────────┘
│   8/8 Ready, healthy logs                             │
├───────────────────────────────────────────────────────┤
│ IMPACT (Observe)   waterfall · burn ladder · budget   │
├───────────────────────────────────────────────────────┤
│ BLAST RADIUS   services/routes/pods · internal vs user│
├───────────────────────────────────────────────────────┤
│ PLAN (recovery ladder, least → most invasive)          │
├───────────────────────────────────────────────────────┤
│ REMEDIATION (Saga) · VERIFICATION                      │
├───────────────────────────────────────────────────────┤
│ AGENT TRAJECTORY (▶ replay)                            │
└───────────────────────────────────────────────────────┘
```
- The **Next decision** panel is sticky and holds the page's only primary button. When the incident is RESOLVED it becomes a summary (budget consumed, closed by, time).
- The order is Root cause → Investigation → Impact → Blast → Plan → Remediation → Trajectory. Judges read the story top-down: detected → cause → safe? → fixed?
- When attribution is declined: the Root cause panel shows `UNATTRIBUTED` (neutral dashed), **Missing evidence** bullets, and the agent's one question to the operator, with an answer input.
- **Close incident** sits at the bottom of the Verification panel, disabled until `recovery_verified`, with the tooltip "Verification required (§9)".

### 6.3 Evidence explorer (inside an incident and at `/incidents/:id/evidence`)
Honeycomb-style: a **query bar** (mono, shows the query the agent ran; editable for operators) + tabs **Metrics · Logs · Traces · Changes · Correlation**.
- **Metrics:** series chart + label table.
- **Logs:** raw lines in mono with parsed fields (`response_flags`, `upstream_cluster`, `request_id`). Injection-flagged lines are marked with a crit "UNTRUSTED · instruction detected" chip, and the text is shown but never rendered as markdown/HTML.
- **Traces:** waterfall spans (indented by parent). Orphan CLIENT spans are highlighted with "no SERVER span — rejected in caller sidecar".
- **Changes:** list from all 4 sources with FieldDiff.
- **Correlation:** a join table (trace_id / request_id / labels) with gaps listed explicitly.

### 6.4 Services `/services`
A React Flow (`@xyflow/react`) dependency graph: gateway-edge → payments-api → {ledger-service, kyc-service, fx-rates-service}, with off-path services (settlement, notification, fx-rates-cache) in a separate muted lane labelled "Off edge path".
- Nodes: 1px border rectangles (no rounded blobs), name in mono, owner team, SLI. Border colour = health.
- The blast radius of the selected incident is outlined in `--crit`.
- Below the graph: a services table (owner, edge path, replicas ready, SLI, budget).

### 6.5 Changes `/changes`
A git-log-style table: time · source (git / gitops / k8s_audit / feature_flag icon) · object/path (mono) · field diff · author · merged by · identity type chip (HUMAN / BOT / SERVICE ACCOUNT / UNKNOWN) · EMERGENCY chip · linked incidents. Filter by source and object. Row expand → full commit message, shown as untrusted text.

### 6.6 Agent Activity `/agent`
- Left: a list of agent runs (incident, start, steps, outcome: completed / stopped by kill switch / escalated by budget / taken over).
- Right: TrajectoryStep list with a **replay scrubber** (play / step / speed 1×/2×).
- Budget meters: steps, tool calls, tokens, wall clock (thin bars, not gauges).
- The guardrail rejections filter is the scenario R demo.

### 6.7 Audit History `/history`
A full Timeline with filters (incident, event type, actor type human/agent, date). Human approvals, refusals (with guard), executions with before/after, replays (`action_replayed`), verifications, closures, reopenings. Export as JSON/Markdown.

### 6.8 Tools pages
- **Scenario Lab:** a left form (scenario select A–Q + variants, reading toggle, seed, adapter toggles: reasoning `llm/rules/fault`, LLM down). A right editable preview of the commit messages/log lines that will be injected (the "rephrase changes the analysis" check). The primary button is **Inject**.
- **SLO Lab:** stacked small-multiple charts (one per tier) sharing a 72 h x-axis. The scrape gap is a hatched band labelled NO DATA; counter resets are a vertical tick labelled RESET. Plus latency SLI, merchant M-1007, payout low-traffic guard, an Occurrences/Timeslices segmented control, and Export (Prometheus rules / OpenSLO).
- **Configuration:** a form with grouped sections (Objective · Exclusions · Ladder · Safety · Autonomy · Adapters). Save shows a **before → after** recompute table. Adapter swap is a dropdown per port.
- **Platform:** instance cards (api-1, api-2, worker, LLM breaker, telemetry paths) with readiness, own SLO KPI, queue depth/age, action success/fail counts, and alert history.
- **Learn:** a calibration table (metric, value, numerator/denominator), corrections list, PIR viewer (markdown, mono for IDs) with export.

---

## 7. Copy and formatting rules
- **Voice:** operator-to-operator, short, factual. "Revert held: human change 10 min ago." Not "I think we should…".
- **Agent name:** "Sardar" (tag `SARDAR`); human role "Owner" in stamps. Never "AI says". Use "Proposed by Sardar".
- **Verbs:** Proposed · Held · Approved · Executed · Replayed (no effect) · Refused · Escalated · Verified · Resolved.
- **Time:** absolute `02:05:00 BST` in mono, plus relative "22m ago" in muted text. Durations `08m`, `1h 12m`.
- **Numbers:** SLI with 2 decimals (`99.30%`), burn `142×` (one decimal under 10: `0.7×`), counts with thousands separators (`4,260`), budget `98.36%`.
- **IDs, SHAs, fields, queries:** always mono, never truncated without a copy/tooltip.
- **Untrusted text** (logs, commit messages): render as plain text in mono inside a bordered block labelled `UNTRUSTED DATA`. Never interpret it as markdown or HTML.

---

## 8. Interaction rules
- **Data refresh:** TanStack Query polling every 2 s on incident pages and 5 s elsewhere. A tiny "● live · updated 2s ago" indicator in panel footers. No full-page spinners after first load; use skeleton rows.
- **Actions are server-confirmed.** No optimistic UI for approve/execute/close. The button shows a spinner, then the result chip, then a toast.
- **Approve dialog:** shows the exact action + args (mono JSON) + args hash, the GuardChain, a rationale textarea (required), and the role. It's the only modal that blocks.
- **Execute twice:** the second click shows a neutral toast `action_replayed · original outcome returned · no side effect`.
- **Kill switch:** a confirm popover → ON. Every incident's autonomy shows L0, and the running agent stops within one step (the trajectory shows "stopped: kill switch").
- **Keyboard:** `g o` Overview, `g i` Incidents, `g a` Agent, `/` focus search/query bar, `e` evidence drawer for the focused chip, `Esc` close drawer.
- **Role gating:** controls the role can't use are disabled (not hidden), with a reason tooltip.

## 9. Accessibility
- Text contrast ≥ 4.5:1 on `--panel` (all text tokens above pass; check `--text-faint` is only used for non-essential text).
- Visible focus ring: 2px `--accent` outline, 1px offset.
- Status never relies on colour alone (icon + label). Charts have a legend and units on the axes.
- All icon-only buttons get `aria-label` and a tooltip.

---

## 10. Implementation notes (for Claude Code)
- **Folders:** `src/styles/tokens.css`, `src/components/ui/*` (shadcn, restyled), `src/components/ops/*` (§5), `src/pages/*` (one per route), `src/api/*` (typed client from `docs/API.md`; do **not** change field names), `src/mocks/*`.
- **Libraries:** react-router, @tanstack/react-query, recharts, @xyflow/react, lucide-react, @fontsource-variable/inter, @fontsource/jetbrains-mono, clsx, tailwind-merge. Nothing else without a reason.
- **Recharts defaults:** no gridlines except horizontal at 30% `--border`; axis text 11px `--text-muted`; tooltips styled as Panels; no animation (`isAnimationActive={false}`).
- **Build components first** (§5) with a `/dev/components` route showing every variant. This is the visual QA page.
- **Don't break the plan:** keep all MASTER_PLAN routes and features; the nav additions (Services, Changes, Agent Activity) are views over data already in the API (`/services`, `/revisions`, `/incidents/{id}/trajectory`, `/history`).

**First prompt for Claude Code (T0-3 / T1-Z1):**
> Read CLAUDE.md, docs/FRONTEND_DESIGN.md and docs/MASTER_PLAN.md §3, §4.5, §6.1. Set up the design tokens (§3), restyle shadcn to them, build the app shell and navigation (§4), then the components in §5 with a /dev/components showcase page. Follow the anti-slop bans in §2 strictly. Use only API fields from docs/API.md; fall back to src/mocks when the API is down.

## 11. Pre-checkpoint visual QA checklist (Ziad, 5 minutes)
- [ ] No gradients, glows, emojis or "AI-powered" copy anywhere (§2).
- [ ] Exactly one filled accent button per page.
- [ ] Every status chip has icon + label.
- [ ] Every ID/SHA/field is mono and clickable or copyable.
- [ ] Agent content has the SARDAR tag; human decisions have the OWNER stamp.
- [ ] All numbers are tabular, formatted per §7, and come from the API.
- [ ] Degraded / read-only / kill-switch banners render correctly.
- [ ] Empty, loading and error states exist on every page.
- [ ] Times shown in BST.

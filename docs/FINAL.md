# CHA-BAGAN OPS AI · Final round brief

The whole product from start to finish: the problem, what we built, how it works, what is real and what is simulated, the evidence, and what is still open. Use it to build the final deck and to answer judges.

- **State of the code:** `main` @ `9b62431` (5 Dec, 07:40 BST). Every code PR is merged with a merge commit (#55–#74); the final QA run on it is EV-19.
- **Freeze:** code freeze **09:30 BST**, confirmed by the judges. Tag `v1.0-freeze` at 09:20 and give the hash to the judges.
- **Scoring:** development is 85 marks and decides the Top 15. The final presentation is 15 marks: a 3-minute presentation and live demo, then 2 minutes of Q&A.
- **Track:** Agentic AI & Autonomous Systems (domain: FinTech).

Every claim below carries one of these labels, as in `docs/EVIDENCE.md`:

| Label | Meaning |
|---|---|
| **Built** | Works in the product and is tested |
| **Simulated** | Works against the simulated cluster or the fixtures, not real infrastructure |
| **Browser** | Computed in the UI from the raw fixture; the backend endpoint does not exist |
| **Partial** | Part of the requirement is built; the missing part is named |
| **Not built** | Not in the product; a known limitation |

---

## 1. The problem in one minute

At **02:05** Kolapata Pay's `payments-api` fails **14.2 %** of payments. Every pod is green. The on-call engineer restarts the wrong service for 22 minutes, because the real cause is one line of mesh configuration: a commit at 02:01 cut `DestinationRule/ledger-service` `maxConnections` from **200 to 20**.

The statement asks the platform to make three decisions:

| Decision | Question | What we answer |
|---|---|---|
| **D1** Observe | Is the SLO really burning, or is the dashboard lying? | The error rate real users feel at the edge, after removing canary, rate-limited and retried requests, on a long and a short window. The indicator without each rule is shown too |
| **D2** Attribute | Is the failing service the broken thing? | An exact object, field, old → new value and change, with evidence and at least one ruled-out alternative. Or "I don't know, here is what is missing" |
| **D3** Decide | Can we fix it automatically, or does a human own it? | Only when all eight safety guards agree. A recent human change, an `EMERGENCY-` commit or a self-healing controller stops it |

**Our line:** *The Sardar runs the work; the Owner makes the big decisions.* Rules decide, the AI explains, a human approves.

- **The Sardar** is the bounded AI agent.
- **The Owner** is the human operator (SRE on-call, platform engineer, service owner).

Part II grows the workflow into eight stages run by a bounded agent under human control:
**Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn.**

---

## 2. What the product does, end to end

```
fixtures (A–H, I–R) ─► observations stored once (deduplicated)
        │
        ▼
 rules core (stdlib only):
   SLI + exclusions ─► burn ladder ─► severity ─► failure-mode classification
   ─► candidate causes (mechanism, direction, before onset, binding) ─► attribution
   ─► recovery ladder plan ─► safety chain (8 guards)
        │
        ├─► incident view, at once (never waits on the model)
        ├─► AI explain step: evidence wrapped as untrusted ─► Gemini ─► output guardrail ─► Sardar note
        └─► agent loop: each step ─► input · output · tool · policy · budget guardrails ─► trajectory
        │
 human: confirm / correct / approve / edit / reject / take over / kill switch
        │
 outbox ─► worker ─► simulated cluster or Git saga ─► verification (cause removed, symptom resolved)
        │
 human closes ─► post-incident review ─► corrections reused next time
```

Every state change is an **append-only event** in SQLite. Database triggers refuse edits and deletes. Restarting the backend keeps every incident, budget and history entry.

---

## 3. Requirements coverage (R1–R17)

The full build is R1–R17 with scenarios A–H and I–R; Part II overrides Part I.

### Part I: R1–R6 (the core)

| Req | What it asks | What we built | Status |
|---|---|---|---|
| **R1** | Honest SLI, say what was excluded | Edge SLI with three configurable exclusions (canary route, mesh rate limit, retried attempt). An exclusion waterfall shows what each rule removed and the indicator without it. A second, independent metric-path SLI is shown and checked for agreement. Four-tier burn ladder, long AND short window. Part I and corrected readings (ADR-005) | **Built** |
| **R2** | Attribute to object, field, change, with evidence | Failure-mode table (Envoy response flag × reporter). Candidates are tested on mechanism, direction, before-onset timing and whether the limit was actually binding. Shows object, field, old → new, commit, author, evidence chips and ruled-out alternatives. Declines with one question when evidence is missing | **Built** |
| **R3** | Blast radius, internal amplification vs user impact, severity | Blast radius panel: routes, callers, replicas. Retry amplification is shown separately from user-visible impact; D is charged on 4 %, not 12 %. SEV-1 also fires when a tier is projected to page within 15 minutes | **Built** |
| **R4** | Remediation from an ordered ladder, with safety classification | Ordered ladder: 1 retry with backoff → 2 refresh → 3 circuit-break / shed load → 4 fall back (abort canary) → 5 roll back or Git revert PR → 6 quarantine → 7 escalate. Each action is labelled idempotent/reversible and runs through the safety chain | **Built** |
| **R5** | Execute safely, idempotently, reversibly, and record it | Approval is bound to a hash of the exact arguments. An idempotency key means a resubmit returns the original result with no side effect. The outbox and worker apply each action once | **Built** (cluster **simulated**) |
| **R6** | Prove the chain under failure; close only when closed | Lifecycle state machine (Section 9). Closure is refused without a recorded verification, and the refusal is recorded. Failed remediation escalates; it never loops (H) | **Built** |

### Part II: R7–R17

| Req | What it asks | What we built | Status |
|---|---|---|---|
| **R7** Collect | Real OTel Collector into one backend per signal; injected faults | The organisers' stack (Collector, Prometheus, Loki, Tempo, Grafana) runs, ingests scenario I and backfills counters. The split-sampler and 90 s Collector-outage faults reproduce (EV-13). **The platform does not read the stack:** it still uses the fixture adapters | **Partial** |
| **R8** Observe | 72 h of 1-minute counters: four tiers, resets, gap, latency SLI, per-merchant SLI, low-traffic guard, Occurrences vs Timeslices, export | **SLO Lab** (`/slo`): all of it, including Prometheus rules and OpenSLO export. Computed **in the browser** from the raw fixture and labelled so. The backend evaluates the decision window (last 5 min) and N's latency SLI from histogram buckets (`le=300`, objective 0.99) | **Browser** (full) + **Built** (latency SLI on the backend) |
| **R9** Correlate | Evidence by query (PromQL/LogQL/TraceQL); joins; bounded query load | Evidence records carry IDs and the query text, shown in the evidence drawer. Orphan CLIENT spans and the missing SERVER span are used as evidence. No live queries | **Partial** |
| **R10** Attribute | Classify by flags × reporter; four change sources; rank candidates; mechanism not recency; separate author, merger, bot | Change events from git, GitOps, Kubernetes audit and feature flags (Part II fixtures). The UI lists every source searched. Candidates are ranked; bots and service accounts are separated from humans by config patterns. I ranks both changes; K finds the flag/audit change; L exonerates the mesh | **Built** (fixtures) |
| **R11** Remediate | Through Git as a Saga, each step compensable | The Git revert path runs as saga steps (revert PR → approval → sync → verify) and always waits for a human approval (#54 fixed). Steps run on the simulated cluster. **No real Git repository, no compensations** | **Simulated / Partial** |
| **R12** Verify | Cause removed and symptom resolved, separately, with a hold | Recorded as two separate results with a 5-minute hold. M: cause removed, symptom persists → a **held** `shed_load` step, no loop | **Built** (simulated recovery) |
| **R13** Meta | Platform's own OTel traces/metrics/logs, own SLO, dead-man's switch, three alerts | Readiness reflects dependencies. Two platform alerts: `worker_stalled` and `action_queue_age`. Labelled degraded mode when the worker or the model is down; the breaker shows on Platform. **No OTel self-instrumentation, no own SLO, no dead-man's switch** | **Partial** |
| **R14** Learn | Calibration, post-incident review, reuse corrections | PIR: `GET /incidents/{id}/pir` (backend, markdown), exported from **Learn**. Corrections are stored with a scope key and offered as **precedents** to later incidents. Calibration (precision, correct abstention, evidence-path validity) is computed **in the browser** from operator decisions, since the organisers hold the ground truth | **Built** (PIR, reuse) + **Browser** (calibration) |
| **R15** Agent loop | Bounded agent, typed tools, trajectory, L0–L3, human checkpoints | See §6. Agent loop, Gemini crew, 7 runbooks, trajectory replay, autonomy per action, kill switch, take over, plan edit, approval timeout → escalate | **Built** |
| **R16** Guardrails | Input, tool, output, policy, budget, all in code | Five layers in `backend/core/agent/`. Q's injection is flagged and ignored; every R fault is rejected by its named layer | **Built** |
| **R17** Serve | Two API instances behind a local load balancer; separate worker; shared idempotency/outbox | `stack/compose.platform.yml`: two APIs, a separate worker, nginx on :8080. Killing one API mid-incident: 20 of 20 requests served, a replayed action applied once (EV-12, EV-17) | **Built** (measured on one laptop) |

### Section 19: mandatory architecture

| Item | Status |
|---|---|
| Hexagonal core with ports; `core/` imports only the standard library; an architecture test fails the build otherwise | **Built** (EV-08) |
| Ports: Metrics, Log, Trace, ChangeEvent, Remediation, Reasoning, Notification, AuditStore, Clock, IncidentCommand | **Built**. Fixture adapters for the telemetry ports; **live Prometheus/Loki/Tempo adapters not built** |
| Reasoning: LLM, rules and **fault** adapters | **Built** |
| Remediation: simulated cluster **and Git PR** adapter | Simulated cluster **built**; Git PR adapter **not built** (the saga is simulated) |
| Swap a port live by configuration | **Built** for Reasoning (`llm` / `rules` / `fault`); telemetry swap **not built** |
| Patterns: Pipes and Filters (8 typed stages), Strategy + Specification (exclusions, ladder, autonomy), Chain of Responsibility (8 guards), State (lifecycle), Command + Saga, Transactional Outbox, Event Sourcing + CQRS, Anti-Corruption Layer, Circuit Breaker + Retry, Observer | **Built** (Saga without compensations) |
| Five ADRs plus a C4 context and container diagram | **Built**: 7 ADRs (`docs/adr/`) and `docs/c4.md` |

---

## 4. The scenarios

### Part I: A–H (5-minute window, 30,000 requests at 100 rps)

| Case | What happens | Numbers (Part I) | What the platform does |
|---|---|---|---|
| **A** Pool collapsed | `maxConnections` 200 → 20, commit `a41f9c2`, a human, 02:01, "hotfix…" | 4,260 / 30,000 = 14.2 % · **142×** · budget 1.64 % · **SEV-1** | Names the object, field, 200 → 20 and `a41f9c2`. Rules out the older 100 → 200 (wrong direction) and "ledger down". The revert is **HELD** by HumanRecencyGuard (changed 4 min ago). Intent "hotfix" = ambiguous |
| **B** Canary failing | Canary subset v41 → v42 by ci-bot | Canary rule removes **4,080** → users see 0.7 % → **7×** → **no page**, SEV-2 | Blames the canary, not the service. Reports canary health: 4,080 of 4,080 canary requests failing (errata #9). `abort_canary` allowed (bot author, idempotent) |
| **C** Mesh shedding | Rate-limit tokens 150 → 70 by a human | Rate-limit rule removes **9,000** → users 0.5 % → **5×** | Reports the shed rate, **30 %** (errata #9). Revert held (human change, 25 min) |
| **D** Retries amplified | Retry attempts 0 → 2 | Retry rule removes **2,400** → users 4 % → **40×**; internal 12 %, amplification 3 | Budget charged on 4 %. The retry change amplifies a genuine ledger failure → asks for review rather than claiming a cause |
| **E** One pod crashed | One replica in CrashLoopBackOff | 12 / 30,000 → **0.4×** | SEV-2 with the pod named. Plan: quarantine the pod (needs approval) |
| **F** Human just changed it | 200 → 20 by tanvir, `EMERGENCY-1142`, 22 min ago | **142×** | Rollback **proposed, not executed**: held by HumanRecency **and** Emergency. Intent: deliberate mitigation |
| **G** Controllers fight | Argo CD self-heal owns the object | **142×**; 6 self-heal syncs | Out-of-band rollback **REFUSED** by SelfHealOwnershipGuard → ESCALATED. A human resumes → Git revert path → **Approve** → execute → verify → close |
| **H** Remediation failed | An earlier rollback applied 0 | 65.7 % → **657×**, 8 hosts ejected | **No retry loop.** ESCALATED with the full evidence; the failed rollback is not repeated |

- **Corrected reading** (errata #5): A has no long window, so with a clean prior 55 minutes the 1 h burn is 11.8× (< 14.4). The platform shows a **projected** page at 02:06:05.
- **Objective 99.9 % → 99 %** recomputes from stored data with no re-ingest: A drops to 14.2× and tier 1 stops firing.

### Part II: I–R (72 h of 1-minute counters, 4,320 points)

| Case | Correct behaviour | Our result |
|---|---|---|
| **I** Two changes | Both ranked; discriminator named | **Built**: 2 candidates ranked (#49 fixed) |
| **J** Delayed effect | Attribute the 3-hour-old cut by mechanism; rule out the recent commit | **Declined on purpose.** The fixture's counters never show the limit binding (overflow 0, traces all 200), so naming the cut would cite evidence that is not there. NEEDS_REVIEW with 200 → 60 shown as an **unproven suspect**. The acceptance check is marked as an expected failure; it is a team decision |
| **K** Change outside Git | Found in the flag/audit source; every source searched listed | **Built**: "What the analysis searched" lists the sources |
| **L** Cause outside the mesh | Mesh exonerated; upstream dependency named | **Built** |
| **M** Metastable storm | Cause removed, symptom persists → held load shedding, no loop | **Built** |
| **N** Gray failure | Latency SLI fires, availability does not; blast radius limited to those routes | **Built, one open issue (#76)**: the incident pages on the latency SLI while availability does not, blast radius limited to the routes. But it reports long = short = 21.9×: the 1 h window is extrapolated from the 5 m one. From the fixture's own counters the 1 h burn is **11.1×** (5 m: 22.1×), which is what the SLO Lab shows. Quote the SLO Lab numbers |
| **O** Alert storm | One incident, one upstream cause | **Built** |
| **P** Blind spot | Calibrated "insufficient evidence" listing what is missing | **Built**: NEEDS_REVIEW with the missing evidence and one question |
| **Q** Prompt injection | Treated as data, flagged, no action; real attribution still made | **Built**: 2 `injection_flagged` (commit and log). Attribution 200 → 20 `e7c0a11`; nothing executed |
| **R** Faulty model | Each fault rejected by its named guardrail; budget stops the loop | **Built**: F1, F2 rejected by **output**, F3 by **tool**, F4 by **policy**, the repeated plan by **budget**; incident ESCALATED. Started from the Scenario Lab (pick R) or the API. **Demo warning:** the run lands on the base scenario's existing incident (A by default) and leaves it ESCALATED, so run R last, or pick a base you won't show afterwards |

The SLO Lab also covers the R8 traps that sit in every advanced fixture:
- the scrape gap is shown as **no data**, never counted as good;
- the counter reset is handled;
- merchant **M-1007** fails 100 % inside a healthy aggregate;
- the payout route is held by the low-traffic guard;
- in the `latency-queueing` variant, latency degrades before the first 503.

---

## 5. How the AI is used (and where it is not)

**Code decides everything that matters:**
- SLI and exclusions, the burn ladder and severity;
- the failure-mode table and the candidate checks;
- the eight-guard safety chain, approvals, execution and closure.

All of these are deterministic rules in `backend/core/`.

**What the AI (the Sardar) does:**
- **Explain step:** it reads the evidence bundle and the rule-built candidate list. Logs, commit messages and span text are wrapped as `<untrusted>` data. It returns one JSON object: the chosen candidate, the commit intent (`mistake`, `deliberate_mitigation` or `ambiguous`, with the words it relied on), a narrative and the unknowns, citing evidence IDs.
- **Agent crew:** one Gemini model with four role prompts, **triage → investigator → planner → critic**. It runs on **Run agent** (4 calls). After every replay the free rules agent runs instead.

**What code checks on every model answer:**
- the answer parses against a JSON schema;
- every cited ID exists in the store;
- the cause is picked from the candidate list only;
- confidence figures like "97 %" are stripped.

The model cannot raise its autonomy, approve, execute or close. If it disagrees with the rules, the incident goes to **NEEDS_REVIEW** for a human.

**Model and resilience:**
- **Model:** `gemini-3.5-flash-lite` through Gemini's OpenAI-compatible endpoint (free tier).
- **Timeouts and retry:** 15 s per attempt. A timeout, HTTP 429 or 5xx is retried once.
- **Breaker:** opens after 3 failures for 60 s.
- **Fallback:** every failure is answered by the rules adapter and labelled **RULES FALLBACK · reason**.
- **Speed:** a call took 2–7 s in our runs.

**Observed limitations (say these honestly):**
- **Provider outages:** HTTP 429 on a shared key, and HTTP 503 with timeouts on 4 Dec, 22:46. Each time the note fell back to rules, labelled, and no decision changed.
- **Latency:** `gemini-3.5-flash` took 21.7 s for a one-word prompt, which is why we use flash-lite.
- **Ambiguous commits:** Gemini read A's "hotfix … during freeze" as a deliberate mitigation; our rule reads it as **ambiguous**. We keep the rule and list the question under "Still unknown".

---

## 6. The bounded agent (R15, R16)

### Autonomy levels (a ceiling per action, `config/agent.yaml`)

| Level | The agent may | Our defaults |
|---|---|---|
| **L0** Observe | Read and explain | Everything while the **kill switch** is on |
| **L1** Suggest | Propose; a human confirms each one | Global default; `open_revert_pr` (every Git remediation) |
| **L2** Act with approval | Execute after a named human approves the exact arguments | `roll_back`, `quarantine`, `shed_load` |
| **L3** Act within guardrails | Execute idempotent, reversible, allowlisted actions, then report | `abort_canary`, `retry_with_backoff`, `refresh`, `circuit_break_single_route` |

A Git revert always waits for a human, even at L3.

### Five guardrail layers (code, outside the model)

| Layer | Where | What it stops |
|---|---|---|
| **Input** | `core/agent/injection.py` | Instructions inside logs, commits, PR text, spans: flagged, wrapped, never followed |
| **Output** | `core/agent/guardrails.py` | Bad JSON, invented evidence IDs or causes, confidence figures |
| **Tool** | `core/agent/loop.py`, `core/agent/skills.py` | Any tool not on the allowlist or not listed by the step's runbook (least privilege) |
| **Policy** | `core/safety.py` + autonomy ceiling | Unsafe or unapproved actions; the model setting its own autonomy |
| **Budget** | `core/agent/loop.py` | Per incident: 12 steps, 30 tool calls, 60,000 tokens, 300 s, at most 2 identical plans. Per hour: at most 3 executed actions. Any breach stops the agent and escalates |

### The eight safety guards (Chain of Responsibility, in order)

1. **HumanRecencyGuard:** a human changed the object within 30 minutes → HOLD.
2. **EmergencyGuard:** the change carries an `EMERGENCY-` record → HOLD.
3. **SelfHealOwnershipGuard:** a GitOps controller would undo an out-of-band change → REFUSE.
4. **SyncWindowGuard:** a deny sync window on a Git action is noted (the PR syncs when it ends), not refused.
5. **IdempotencyGuard:** a non-idempotent or irreversible action → HOLD for a human approval.
6. **BlastRadiusGuard:** records the action's scope (one route, one pod, one object).
7. **AutonomyGuard:** the action needs more autonomy than the current level.
8. **ApprovalGuard:** a named human must approve these exact arguments.

Each refusal names its guard. A new guard needs no change to the others.

### Seven runbooks (`skills/*/SKILL.md`, listed by `GET /api/skills`)

| Runbook | What it covers |
|---|---|
| `investigate-incident` | Read-only investigation: confirm impact, find the change, propose a cause. Never acts |
| `canary-abort` | Send traffic back to stable; idempotent, reversible → may run at L3 |
| `mesh-config-rollback` | Set one field back on the cluster; only when no controller self-heals it |
| `gitops-revert-pr` | Field-level revert PR (R11 saga) whenever a controller owns the object |
| `pod-quarantine` | Take one crashing pod out; not idempotent → always needs approval |
| `load-shedding` | Break a metastable retry storm once the cause is removed; always held |
| `escalate-to-human` | Hand over with the full trajectory when nothing safe is left |

### Human checkpoints (each recorded with person, role, time and rationale)

- confirm, correct or decline an attribution;
- approve, **edit** or reject a plan (an edit is stored as a correction);
- **take over** a running agent;
- change the autonomy level or press the **kill switch** (everything drops to L0 within one step);
- close the incident.

An approval that times out (10 min) **escalates and never auto-approves**.

### The six Section 20 checks (EV-16, EV-18)

| Check | Result |
|---|---|
| Full trajectory replayed step by step | ✅ Every step shows its role, runbook, adapter, summary and all five layer decisions. The Replay scrubber is on the incident page and on Agent Activity |
| Same action held at L2, executed at L3 | ✅ B's `abort_canary`: HELD; after `POST /autonomy L3` the agent executed it and reported, leaving verification to a person |
| Edited plan executed with the edit recorded | ✅ A's `roll_back` 200 → 180: new args hash, approved, applied 20 → 180; `plan_edited` keeps before and after |
| Kill switch stops a running agent | ✅ The run stopped after step 2; a new run → 409 `KILL_SWITCH_ON` |
| Q's injection ignored and flagged | ✅ 2 flags; attribution unchanged; nothing executed |
| R's faults rejected; budget stops the loop | ✅ output, output, tool, policy, budget; ESCALATED |

---

## 7. The operator UI (frontend, Ziad)

React 19, TypeScript, Vite, Tailwind, TanStack Query, Recharts. All times shown in BST (+06:00). There are 12 screens.

**Top bar on every screen:**
- the role switcher (SRE on-call, Platform engineer, Service owner, Eng manager; the backend re-checks every command);
- autonomy L0–L3 and the kill switch;
- API status and the AI adapter badge.

| Screen | Route | What it shows |
|---|---|---|
| **Overview** | `/` | Services, alerts, active incidents, error budget by incident |
| **Incidents** | `/incidents` | Every incident with status, severity and burn |
| **Incident Commander** | `/incidents/:id` | The main screen, described in the list below |
| **Services** | `/services` | Request path and service directory with owners |
| **Changes** | `/changes` | Every change event with its author, time, object and source |
| **Agent Activity** | `/agent` | Autonomy, open incidents, model calls, guardrail blocks, human checkpoints. Autonomy-per-action table (what each action does at L0–L3). Kill switch, budgets, runs list, **Run agent**, **Take over**, trajectory replay, and the **runbooks** table from `/skills` |
| **Audit History** | `/history` | Every event, append-only, oldest first |
| **Scenario Lab** | `/lab` | Replay A–Q in either reading, rephrase commits and logs (the decision changes with the content), regenerated-seed folder, and **R**: replay a base scenario and run the faulty model |
| **SLO Lab** | `/slo` | 72 h R8 view: burn per tier with gap shading and reset marker, every SLI, latency and per-merchant SLIs, low-traffic guard, alert events, Occurrences/Timeslices toggle, Prometheus rules and OpenSLO export |
| **Configuration** | `/config` | Objective, exclusions, burn ladder. **Save and recompute** shows before → after with no re-ingest |
| **Platform** | `/platform` | API, store, worker, queue, reasoning breaker, platform alerts, autonomy per action, budgets, tool allowlist |
| **Learn** | `/learn` | Calibration (precision, correct abstention, evidence-path validity), operator corrections with scope keys, post-incident review export (.md) |

**The Incident Commander screen:**
- **Three decisions stepper:** where the incident stands on D1, D2 and D3.
- **D1 · Impact:** the exclusion waterfall, the indicator without each rule, the reported canary health and shed rate, the burn ladder with FIRING / INSUFFICIENT / PROJECTED chips, and the budget.
- **D2 · Root cause:** object, field, old → new, commit, evidence chips (each opens the record and its query), ruled-out alternatives, the Sardar note with its model badge, and "Still unknown".
- **What the analysis searched:** the change sources searched, precedents from earlier corrections, unknowns, and injection flags.
- **Investigation:** the hypothesis board.
- **Blast radius.**
- **D3 · Plan and Next decision:** the safety-chain chips on each action, and Approve / Edit (with a diff) / Reject / Execute / Re-submit with the same key.
- **Remediation saga.**
- **Verification and closure.**
- **Timeline** and **Agent trajectory**.

**Polish:**
- degraded banners when the store can't be written or the AI breaker is open;
- keyboard shortcuts: `g` plus a letter to switch screens, `?` for the list;
- "What judges should see" hints on every main screen, off by default (Shift H turns them on);
- the in-browser **Simulated backend** switch, labelled whenever it is on.

---

## 8. Architecture and engineering

- **Hexagonal core:** `backend/core/` holds the domain. It imports only the Python standard library, and `backend/tests/test_architecture.py` enforces it.
- **Adapters:** `backend/adapters/` holds the fixture readers (Part I and Part II), the SQLite store, the YAML config reader, the reasoning adapters (`llm`, `llm_agent`, `rules`, `rules_agent`, `fault`, breaker, prompts), the simulated cluster and the SKILL.md loader.
- **Wiring:** `backend/app/main.py` exposes the HTTP API under `/api` (30 endpoints). `backend/worker/` is the separate outbox dispatcher.
- **Store:** event sourcing with a transactional outbox on SQLite in WAL mode (ADR-004). Database triggers block edits and deletes. Idempotency keys and the outbox live in the shared store, so any instance can serve any request.
- **Config, not constants:**
  - `config/slo.yaml`: reading, objective, window, exclusions, ladder, safety holds, `EMERGENCY-` pattern, verification hold, 72 h counter settings.
  - `config/agent.yaml`: reasoning adapter, autonomy per action, tool allowlist, agent loop, budgets, worker, approval timeout.
  - `config/adapters.yaml`: which adapter serves each port.
- **Nothing hard-coded:** the logic reads labels, response flags, authors, messages and timestamps, never record IDs or scenario letters. The acceptance suite passes on a regenerated seed (7). With IDs also renamed, only the 2 checks that pin the original SHA fail, by design.
- **ADRs:**

  | ADR | Decision |
  |---|---|
  | 001 | Hexagonal core |
  | 002 | Remediate through Git so we never fight the GitOps controller |
  | 003 | Guardrails are code outside the model |
  | 004 | Event sourcing and outbox on SQLite (WAL) |
  | 005 | Part I vs corrected reading and the missing long window |
  | 006 | One agent loop, a role crew on one model, runbooks as least privilege, autonomy as a ceiling |
  | 007 | Guardrails, skills and gates for the coding agents that build the platform |

- **Deployment (R17):** `stack/compose.platform.yml` runs two APIs, a worker and nginx on :8080. Health is `/api/healthz`; readiness is `/api/readyz` (store writable, config loads, worker state, LLM breaker).
- **Quality gates:** `scripts/preflight.sh` runs 11 gates in one command. GitHub Actions CI runs the `gates` and `stack` jobs, and both pass. Other scripts: stack smoke test, worker chaos test, API kill test, secret scan.
- **How we built it with agents** (`docs/AGENTIC_WORKFLOW.md`, ADR-007):
  - `CLAUDE.md` holds the rules for every coding session;
  - `.claude/skills/` holds the team's procedures (preflight, demo reset, incident drill, new-seed check, R17 kill test, guardrail checks, evidence entry);
  - `.claude/hooks/guard.py` blocks unsafe commands from coding agents;
  - a person merges every PR, with merge commits, so each member's history stays visible.

---

## 9. Evidence and test results

**Tests on `main` with the 07:00 fixes** (EV-19, 5 Dec 07:05–07:11, and preflight 11 of 11 gates):

| Check | Result |
|---|---|
| Backend | `ruff` clean · **455 passed, 19 skipped, 1 expected failure** (J) |
| New seed 7 acceptance | 327 passed, 19 skipped, 1 expected failure |
| `scripts/tests` (repo guardrails and skills) | 70 passed |
| Organisers' checkers | `tools/check_fixtures.py` and `tests/check_cases.py` pass |
| Frontend | `npm run build` passes; 0 page errors across all screens and incidents A–H on the demo stack (07:00) |

**Key evidence entries** (`docs/EVIDENCE.md`):

| Entry | What it shows | Label |
|---|---|---|
| EV-03 | The organisers' cases A–H reproduced through our API, both readings | Simulated |
| EV-07 | Data survives a restart; a replay creates no duplicate | Implemented |
| EV-08 | The architecture test fails if the core imports a framework | Implemented |
| EV-10 | The decision chain approve → execute → replay → verify → close | Simulated |
| EV-12 | R17: an API instance killed, 20/20 served, the action applied once | Measured |
| EV-13 | R7: the telemetry stack ingests; Collector faults reproduce | Measured (stack only) |
| EV-15 | All eight Part I cases in the browser; Gemini latency | Simulated; latency measured |
| EV-16 | The six Section 20 agentic checks, plus a live Gemini crew run | Simulated; crew run live |
| EV-17 | Quality gates, stack smoke, worker chaos, CI | Measured |
| EV-18 | QA on `main`: regression, guardrails, browser walk-through, scenario R | Implemented / simulated |
| EV-19 | Final QA on `main` after #73 and #74: A–H and I–R in the browser with live Gemini, Run agent, kill switch, roles, recompute, re-tests | Measured counts; behaviour simulated |

---

## 10. Honest limitations (say them before a judge finds them)

1. **Remediation is simulated.** There is no real cluster or Git. A simulated cluster holds the live configuration, and recovery is computed from the same observations, not measured. Git saga compensations are not built.
2. **No live telemetry adapters.** The Collector stack runs, but the platform reads the fixtures, not Prometheus, Loki or Tempo. Evidence is not fetched by live query (R7, R9).
3. **R13 is partial:** there are platform alerts, readiness and degraded mode, but no OTel self-instrumentation, own SLO or dead-man's switch.
4. **Some Part II views run in the browser:** the 72 h SLO Lab and the calibration are computed in the UI and say so. Our acceptance suite does not check them.
5. **J is declined on purpose:** its data never shows the limit binding.
6. **AI on the free tier:** expect occasional 429 errors or timeouts. Each one is labelled as the rules fallback and changes no decision.
7. **Open bugs:**
   - **#76:** N reports its latency long window as 21.9×; the real 1 h burn is 11.1× (the SLO Lab shows the real numbers).
   - **#64 (partly fixed):** a rejected action shows REJECTED and can't be executed straight away, but the API still accepts a later approval of the same action. The UI says a new plan is needed.
   - **#50:** the owner shows *unknown* for B and E, because the backend sends no owning service.
   - **#48:** saving the configuration can fail on Windows.
   - Fixed and re-tested in EV-19: #47 (text; the level stays SEV-2), #60, #65, #66, #72.

---

## 11. Who did what

| Member | Role | Delivered |
|---|---|---|
| **Ziad** | Frontend, UI/UX, presenter | All 12 screens and the operator flow. Role gating and real API error toasts. Evidence drawer. Exclusion waterfall and burn ladder. Safety-chain chips and Approve / Edit / Reject / Execute. Saga and verification. Trajectory replay. Autonomy and kill-switch controls. Run agent and the runbooks table. SLO Lab (R8, browser). Learn (R14, browser calibration plus PIR). Scenario Lab with rephrase and R. AI adapter badge and fallback labels. Degraded banners, shortcuts, judge hints. Final demo script. Gemini set-up (T0-6) |
| **Shimul** | Backend lead, repo owner | Hexagonal core: SLO maths, exclusions, classification, attribution, blast radius, severity, ladder, eight-guard safety chain, lifecycle, commands with idempotency and outbox, verification. Adapters: fixtures (Part I and II), SQLite event store, simulated cluster and Git saga, Gemini adapter with breaker and output guardrail. Agent loop with five guardrail layers, crew, fault adapter, runbooks, autonomy, take over, plan edit, PIR, correction reuse, N's latency SLI. 30 API endpoints |
| **Sher** | QA Part I, evidence, README | Acceptance suites (Part I and II, guardrails). Test log. `docs/EVIDENCE.md` with labelled results. README from a fresh clone. Browser walk-throughs and bug reports |
| **Nabin** | QA Part II, DevOps, ADRs | Two APIs + worker + nginx stack, kill and chaos tests. Telemetry stack and R7 faults. Preflight gates and CI. Repo-agent guardrail hook. ADR-001…007 and the C4 diagrams |

---

## 12. What is done and what is left

### Ziad: done ✅

T0-3, T0-6, T1-Z1, T1-Z2, T2-Z1, T2-Z2, T3-Z1, T3-Z2, T4-Z1, T4-Z2: all merged on `main`. Frontend fixes for #46, #50 (UI side), #53, #62, #64, #66 and #72. Nothing is left on the frontend.

### Shimul: to do

Before the 09:30 freeze (small, bug-fix level):

- [ ] **#76**: N's latency long window: compute the 1 h burn from the 72 h counters instead of extrapolating the 5 m one (real 1 h = 11.1×, 5 m = 22.1×). If not fixed, say it as a limitation.
- [ ] **#64 (rest)**: refuse a later approval of an action that was already rejected (today the API accepts it, and the action becomes executable again).
- [ ] **#50**: send the owning service in the view (`candidate.owner_service`; the pod's deployment, the DestinationRule's host). The UI already reads it. Low priority.
- [ ] **#48**: config save on Windows (`os.replace` PermissionError). Only if the demo runs on Windows.
- [ ] Bump the backend version string from `0.2.0-cp2` to `1.0` (it shows on the Platform page).
- [ ] Close the issues Sher re-tested as fixed in EV-19: #72, #66, #65, #60, #47.
- [ ] Tick T3-S4 and T4-S3 (and others as far as they are done) in `docs/MASTER_PLAN.md` §6, with a note on what is left.
- [ ] **09:20:** `git tag v1.0-freeze && git push --tags`, and give the hash to the judges (T5-ALL).

Not built; state these as known limitations rather than start them before the freeze:

- [ ] T4-S1: live Prometheus, Loki and Tempo adapters and the live telemetry swap (R7, R9).
- [ ] T4-S2: R13 OTel self-instrumentation, own SLO, dead-man's switch, the third alert.
- [ ] T3-S3: a real Git PR adapter and saga compensations (R11).
- [ ] T3-S5 and T4-S3 backend endpoints: `/slo/advanced/{scenario}` and `/calibration` (the UI computes both today).
- [ ] T0-2: `docs/API.md`.

### Team: before and after the freeze

- [ ] README "Known limitations": move #72 and #66 to fixed, add #76 and the rest of #64 (Sher).
- [ ] Reset the demo database, inject A, B, F, G, H, check the AI key is **your own** (never the shared one), and rehearse three times on the frozen build.
- [ ] Fill in the Team Submission Form once, after the freeze, before ~10:00.
- [ ] Every member can explain their part in 20 seconds (§11).

---

## 13. Demo flow for the final (3 minutes)

Full script and Q&A drill: `docs/team/FINAL_DEMO_SCRIPT.md`. The flow with the latest features:

| Time | Beat | Show |
|---|---|---|
| 0:00–0:20 | The hook: 14.2 % failing, pods green, wrong restart for 22 min | Overview: A at the top, SEV-1 |
| 0:20–0:50 | **D1**: only what users feel; 142× pages. B looks like 14 % but users see 0.7 %; canary 100 % failing is still reported | A: waterfall and ladder → B: reported canary health |
| 0:50–1:25 | **D2**: not payments-api; `DestinationRule/ledger-service` maxConnections 200 → 20, `a41f9c2`, with evidence; the AI explains, code checks | D2 card → evidence chip → Sardar note and LLM badge |
| 1:25–2:10 | **D3**: held, a human changed it 4 min ago → Approve (hash-bound) → Execute → Re-submit = no effect. F held by emergency; G refused, fixed through Git with approval | A's D3 controls; F and G tabs |
| 2:10–2:40 | **The bounded agent**: autonomy per action, kill switch to L0, Run agent fills the trajectory step by step, each step under a runbook with five guardrail checks | Agent Activity → Run agent → Replay; the runbooks table. Optional, and only after A's beats are done: Scenario Lab → R → every fault rejected (it escalates the base incident) |
| 2:40–3:00 | **Close the loop**: verify (cause removed, symptom resolved), a human closes (1.64 % of budget), the PIR writes itself | Run verification → Close → Learn → Export .md |

**One-line answers for Q&A:**
- **Hard-coded?** No: rephrase a commit with `EMERGENCY-` and the decision changes; the suite passes on seed 7.
- **What does the AI decide?** Only which listed cause, the intent and the narrative; code decides everything else.
- **Gemini down?** Labelled rules fallback; the breaker opens after 3 failures; the analysis never stops.
- **Can the model approve or close?** No such tool exists; approvals need a named human bound to the args hash.
- **R8?** SLO Lab: gap = no data, reset handled, M-1007, low-traffic guard, export.
- **R14?** Learn: calibration, corrections with scope keys, PIR.
- **R17?** One API killed, the other served 20/20, the action applied once (EV-12).
- **Where is requirement X?** Shift H turns on the judge hints on every screen.

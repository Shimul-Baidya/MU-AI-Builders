# Checkpoint 1: what we present and how we explain it

Everyone should read this. Sections 1–4 explain the problem in plain words, 5–7 cover our plan and what we've built, 8 says what's left, and 9 lists likely judge questions with answers. Every number here comes from our running backend on `main` (16:15, 4 Dec). Section 10 is a one-page cheat sheet.

Who presents which slide (Ziad's deck, `docs/CHA-BAGAN OPS AI — Checkpoint 1 (1).pdf`):

| Slide | Speaker | Topic |
|---|---|---|
| 01–02 | Ziad | The story; D1/D2/D3 |
| 03–04 | **Shimul** | How it works (8 stages); architecture (hexagon) |
| 05–06 | Sher | How we prove it (numbers, tests); delivery plan |
| 07–08 | Nabin | Rubric map, risks; hand back to Ziad for the live app |

---

## 1. The problem in one minute

**Kolapata Pay** is a made-up payments company. A user's payment goes through three services:

```
Users ──► gateway-edge ──► payments-api ──► ledger-service
          (front door,      (looks broken)   (actually healthy)
           SLI measured here)
```

At **02:01** someone commits a one-line config change. The connection pool from payments-api to ledger-service, set in the YAML file `DestinationRule/ledger-service`, field `maxConnections`, drops from **200 to 20**.

What follows:
- By **02:05**, **14.2 %** of payments fail with HTTP 503. Every pod shows green.
- The on-call engineer restarts and scales **payments-api** for 22 minutes. Nothing changes.
- The reason: payments-api is **the victim, not the cause**. Its own sidecar proxy (Envoy) rejects the calls because the limit is now 20. ledger-service never even sees those requests.

**What we build:** an **AI incident commander** web app that does the engineer's thinking, correctly and safely. It reads the telemetry (metrics, logs, traces, config changes) and:
1. decides whether users are really affected;
2. finds the exact config change that caused it, with evidence;
3. decides how bad it is and what the safest fix is;
4. fixes it automatically only when that's safe, and otherwise asks a human;
5. checks the fix worked before the incident can be closed.

No real cluster is needed. The organisers give us **fixtures**: JSON files of recorded telemetry, one per scenario (A–H for Part I, I–R for Part II). Our app "replays" a fixture as if the incident were happening live.

---

## 2. The words we use, in plain language

| Term | Plain meaning | Example from our data |
|---|---|---|
| **SLI** (service level indicator) | The share of user requests that succeeded | 25,740 of 30,000 succeeded → SLI 85.8 % |
| **SLO** (objective) | The target for the SLI | 99.9 % (in `config/slo.yaml`, not in code) |
| **Error budget** | The failures we are *allowed*: 1 − SLO | 0.1 %, so 1 in 1,000 requests may fail |
| **Burn rate** | How fast we spend that budget. Error rate ÷ budget | 14.2 % ÷ 0.1 % = **142×**. At 142× a 30-day budget is gone in about 5 hours |
| **Burn ladder** | Four alarm levels, fixed by the statement. Each needs a **long and a short window** to both burn above a factor | Tier 1: 14.4× over 1 h **and** 5 min → page someone |
| **Why two windows** | The long window proves it's serious, not a blip. The short one proves it's still happening, so the alarm clears quickly after a fix | A single 5-minute window would page on noise |
| **Exclusions** | Requests that must not count as user failures | Canary traffic, mesh rate-limited (429) requests, retried attempts |
| **Canary** | A small slice of traffic sent to a new version as a test | B: the canary fails 100 %, but users barely notice |
| **Rate limiting / shedding** | The mesh deliberately refuses extra load with 429 | C: 9,000 requests refused on purpose |
| **Retry amplification** | One user request becomes several attempts | D: every failure retried, so 3× the attempts |
| **Sidecar / Envoy** | A small proxy next to every service. It applies the mesh config | The limit of 20 lives in payments-api's sidecar |
| **Response flag** | A code Envoy writes on each failed request saying *why* | `UO` = overflow (we hit our own limit), `UH` = no healthy host, `UT` = timeout, `RL` = rate-limited, `URX` = retries exhausted |
| **Reporter** | Which side logged the failure: `source` (caller's sidecar) or `destination` (callee's) | `UO` only at the source means **our config limit** did it. A 503 at the destination means the callee really failed |
| **DestinationRule** | Istio's YAML that sets connection limits for calls *to* a service | `DestinationRule/ledger-service` |
| **GitOps / Argo CD self-heal** | A controller that keeps the cluster equal to Git and **undoes manual changes** within about 30 s | G: a manual rollback would be undone, so the fix must go through Git |
| **Idempotent** | Doing it twice has the same effect as once | "Set maxConnections to 200" is idempotent; "restart a pod" is not |
| **Reversible** | It can be undone | A config revert can be reverted again |
| **Autonomy L0–L3** | How much the agent may do alone | L0 observe · L1 suggest · L2 act with approval · L3 act within guardrails. Ours defaults to **L1** |
| **Kill switch** | One switch that drops everything to L0 | `POST /api/kill-switch` |
| **Severity** | SEV-1: users hit above page threshold · SEV-2: confined to a subset (canary, pod, route) · SEV-3: no user impact · UNATTRIBUTED | The statement defines these labels |

---

## 3. The three decisions (the heart of the problem)

The statement says these three judgements are what the judges care about most.

### D1: Is the SLO really burning, or is the dashboard lying?
The naive answer counts every 5xx. The correct answer:
1. Measure at **gateway-edge**, where users are.
2. **Remove** what isn't user-visible (canary, rate-limited, retried attempts).
3. **Show** how many each rule removed, and what the SLI would be without that rule.
4. Page only if **both** windows of a tier burn.

**Example B (canary):**
- The raw view shows 4,261 errors out of 30,000.
- The canary rule removes 4,080 requests, leaving 181 of 25,920 = **0.70 %**, a burn of **7×**.
- 7× is below the 14.4× threshold, so **nobody is paged**.
- It's SEV-2, because it's confined to the canary.

### D2: Is the failing service the broken thing?
The naive answer restarts payments-api. The correct answer names the **object, field, old → new value and commit**, with evidence (at least one metric, one log line and one trace span) and at least one ruled-out alternative. If the evidence is weak, it **declines** and lists what's missing.

**Example A:**
- **Cause:** `DestinationRule/ledger-service`, `trafficPolicy.connectionPool.tcp.maxConnections`, **200 → 20**, commit **a41f9c2**.
- **Evidence:** flag `UO` at reporter `source`, the overflow counter, Envoy logs, and the trace span. ledger-service has 8/8 replicas ready.
- **Ruled out:**
  - the older commit 7c21e0b (100 → 200), because it *raised* the limit, the wrong direction for an overflow;
  - "ledger-service is down", because its replicas are ready and its spans return OK;
  - "restart payments-api".

**Example D (we decline):**
- Retries amplify errors 3×, but no config change explains the genuine 5xx answers from ledger.
- So we say **"I don't know"**: status NEEDS_REVIEW, with `missing_evidence` listed.
- The statement wants exactly this.

### D3: Can we fix it automatically, or does a human own it?
The naive answer reverts the bad commit now. The correct answer **does not auto-revert** when any of these holds:
- a **human** changed the object less than **30 min** ago;
- the commit message starts with **`EMERGENCY-`**;
- a **self-healing controller** owns the object.

Only idempotent, reversible, safe actions may run without approval, and the refusal must be real.

**Examples:**
- **F:** tanvir.ahmed committed `EMERGENCY-1142` 22 min ago, so the rollback is **proposed, not executed**. The record names the person, the age and the reason.
- **G:** Argo CD self-heal owns the object, so the out-of-band rollback is **REFUSED** and the incident is escalated. The Git revert PR is the allowed path.
- **H:** the earlier fix set the limit to **0** and made things worse, so the plan is **escalate only**. "Roll back again" is explicitly rejected, and there is no loop.

---

## 4. What our product is (the "Sardar" framing)

The tagline: **"The Sardar runs the work; the Owner makes the big decisions."**
- A *sardar* is the foreman of a tea garden (*cha-bagan*). Our AI agent is the Sardar: it gathers evidence and explains.
- The human operator is the Owner: they confirm, approve or close.

Every incident goes through **eight stages**. **Any stage may stop the chain** with a recorded reason, and stopping is a valid answer.

```
Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn
  R7       R1,R8      R9         R2,R10      R3,R4    R5,R11      R6,R12    R14
```

| Who decides what | Examples |
|---|---|
| **Code (rules) decides** | SLI maths, burn ladder, failure-mode table, candidate checks, the 8-guard safety chain, the lifecycle |
| **AI explains** (Gemini by CP2; a deterministic rules adapter today) | Reads log text, judges commit intent (mistake / deliberate mitigation / ambiguous), **picks among rule-built candidates**, writes the narrative and lists the unknowns |
| **Human decides** | Confirms or corrects the cause, approves or rejects the action, uses the kill switch, closes only after verified recovery |

The statement's "disqualifying clarification" is that a chatbot bolted onto a dashboard scores nothing. Our AI sits *inside* the workflow but **never decides policy**:
- it can only choose from candidates the rules built;
- every evidence ID it cites must exist;
- it can't raise autonomy or close incidents;
- it never shows invented confidence percentages, which the statement forbids.

---

## 5. Our plan

### 5.1 Architecture: a hexagon ("plugs and sockets")
Think of the **core** as a brain sealed in a box. It only talks through **sockets** (*ports*). Anything outside, like a JSON fixture, Prometheus, SQLite, Gemini or Git, is a **plug** (*adapter*) that fits a socket.

```
          DRIVING SIDE                    CORE (pure Python)                 DRIVEN SIDE (adapters)
   Operator UI (React) ──► FastAPI /api ──►  SLO maths · exclusions     ──►  Telemetry: fixtures | Prometheus/Loki/Tempo
   (later: nginx + 2 APIs + worker)          failure modes · attribution ──►  Changes: Git, GitOps, K8s audit, flags
                                             severity · blast radius     ──►  Reasoning: rules | Gemini | fault replay
                                             8-guard safety chain        ──►  Store: SQLite (append-only events)
                                             lifecycle · (agent, Saga)   ──►  Remediation: simulated cluster | Git PR
```

- **Why it matters:** we can swap fixtures for live Prometheus, or rules for Gemini, by changing `config/adapters.yaml`. The core doesn't change.
- **How we prove it:** `backend/tests/test_architecture.py` scans every import in `backend/core/` and fails if anything outside the Python standard library appears (no FastAPI, no SQLite, no YAML).
- **Example:** today the telemetry socket is filled by `adapters/fixtures.py`. For Part II we add `adapters/live/prometheus.py`. Not one line of `core/` changes.

### 5.2 How one request flows (scenario A)
1. The UI's Scenario Lab sends `POST /api/replays {"scenario":"A","reading":"part1"}`.
2. `adapters/fixtures.py` reads `fixtures/scenario-A.compact.json` and expands it into typed records (30,000 requests, metrics, logs, spans, config changes).
3. The **exact bytes** are stored once in SQLite (`observation_sets`, keyed by sha256). The same bytes replayed again return the same incident (`deduplicated: true`). That's replay suppression (R5).
4. `core/pipeline.py` runs the chain:
   - **indicator:** 4,260/30,000 = 14.2 %, exclusions 0/0/0;
   - **burn ladder:** tier 1 142× FIRING;
   - **failure signals:** `UO` at source on ledger-service;
   - **attribution:** 200 → 20 chosen, 100 → 200 ruled out;
   - **blast radius and severity:** SEV-1;
   - **plan:** roll back, plus open a revert PR;
   - **safety chain:** HOLD, because farhana changed it 4 min ago;
   - **lifecycle events:** DETECTED → … → AWAITING_APPROVAL.
5. Every step is written as an **append-only event**. The database itself refuses UPDATE or DELETE on events, via triggers.
6. `GET /api/incidents/{id}` **recomputes** the view from the stored bytes and the *current* config. So when you change the objective to 99 %, every incident recomputes with **no re-ingest**.

### 5.3 Key design choices (each has an ADR in `docs/adr/`)
| Choice | Simple reason |
|---|---|
| **ADR-001** Hexagonal core | Adapters swap by config; the core is testable alone |
| **ADR-002** Fix through a Git revert PR | Never fight Argo CD's self-heal (scenario G) |
| **ADR-003** Guardrails are code, outside the model | A faulty or prompt-injected model can't act (scenarios Q, R) |
| **ADR-004** Event sourcing + outbox on SQLite (WAL) | History can't be rewritten; two API instances share one file; zero setup. Postgres stays possible behind the same port |
| **ADR-005** Configurable reading (Part I / corrected) | The statement's errata changed some numbers; we support both and say which one is shown |

**Event sourcing, simply:** like a bank statement. You never edit old lines; the balance (the incident's status) is computed by adding up the lines. That's why judges can always see who did what and when.

**Two readings, simply:**
- A fixture holds only 5 minutes of data, but tier 1 needs a 1-hour window.
- **Part I reading:** assume the rate held for the hour (Appendix C). A gives 142× and fires now; the wider tiers are "insufficient data".
- **Corrected reading:** assume a clean hour before the fixture. A's 1-hour burn is only 11.8× so far, so we compute **when it will page: 02:06:05**. It's SEV-1 because it pages within 15 minutes.

### 5.4 Team, tasks, timeline
| Member | Owns | Folders |
|---|---|---|
| Ziad | UI/UX, incident screen, demo, presenter | `frontend/` |
| Shimul | Domain core, API, agent, adapters (team leader) | `backend/core`, `backend/app`, `backend/adapters` |
| Sher | Acceptance tests, evidence log, README | `backend/tests/acceptance`, `docs/EVIDENCE.md`, `docs/team/` |
| Nabin | Telemetry stack, load balancer, ADRs, C4, task board | `stack/`, `docs/adr/`, `docs/c4.md` |

- **Tracking:** every task has an ID (e.g. T1-S1) and a GitHub Issue (41 on the board).
- **Branches:** each member works on their own branch (`backend`, `frontend`, `dev-ops`) and merges to `main` by PR with a **merge commit**, which keeps each member's history visible.
- **Timeline:**
  - 12:00 setup;
  - **CP1** (17:00): understanding + R1/R2 on real data;
  - **CP2** (22:00): full chain A–H with Gemini;
  - overnight: agent + Part II;
  - **05:45** feature freeze;
  - **07:50** tag;
  - **08:00** code freeze;
  - submission form before about 10:00.
- **Cut order if we fall behind:** cut fault injections first, then self-observability, then live Loki/Tempo. **Never cut** R1–R6, the safety chain, guardrails, kill switch, approvals or persistence.

---

## 6. What we have built (CP1)

### Backend (Shimul): running on `main`
| Area | Status |
|---|---|
| R1 SLI + exclusions + two-window ladder, both readings | ✅ |
| R2 attribution by mechanism, with evidence and ruled-out alternatives; declines when weak | ✅ |
| R3 blast radius, internal vs user-visible rate, amplification, severity | ✅ |
| R4 recovery plan + 8-guard safety chain + approval hold | ✅ |
| R5 audit trail (append-only), replay suppression | ✅ |
| R5 idempotent execution | next (CP2) |
| R6 escalation | ✅ |
| R6 close only after verified recovery | next (CP2) |
| API under `/api` | ✅ |

**API endpoints:**
- incidents: `POST /replays`, `GET /incidents`, `GET /incidents/{id}`, `GET /history/{id}`;
- reference data: `GET /services`, `GET /revisions`;
- config and control: `GET|PUT /config/slo`, `GET /config/agent`, `POST /autonomy`, `POST /kill-switch`;
- health: `GET /healthz`, `GET /readyz`.

**All eight Part I scenarios, from the live API (Part I reading, objective 99.9 %):**

| | Situation | User-visible | Burn | Severity | What the platform decides |
|---|---|---|---|---|---|
| **A** | Pool cut 200→20 | 4,260/30,000 = 14.2 % | 142× tier 1 FIRING | SEV-1 | Names DR/ledger-service maxConnections 200→20 (a41f9c2). Rollback **held**: farhana changed it 4 min ago |
| **B** | Canary fails | 181/25,920 = 0.70 % (4,080 canary excluded) | 7× | SEV-2 | Blames the canary DR (v41→v42), not stable. Abort canary held for approval |
| **C** | Limiter sheds load | 105/21,000 = 0.50 % (9,000 rate-limited excluded) | 5× | SEV-2 | Names the edge rate limiter 150→70; shed load shown separately |
| **D** | Retries ×3 | 1,200/30,000 = 4 % (2,400 retries excluded) | 40× | SEV-1 | **Declines**: NEEDS_REVIEW, lists missing evidence; retries "contributing", amplification 3× |
| **E** | 1 of 6 pods crashing | 12/30,000 = 0.04 % | 0.4× | SEV-2 | Names the **pod**, not the service. Quarantine held (not idempotent) |
| **F** | `EMERGENCY-` by a human, 22 min ago | 14.2 % | 142× | SEV-1 | Held by HumanRecency **and** Emergency guards; names tanvir.ahmed, 22 min |
| **G** | Argo CD self-heal on | 14.2 % | 142× | SEV-1 | Out-of-band rollback **REFUSED**, escalated; Git PR path allowed |
| **H** | The previous fix (→0) made it worse | 19,704/30,000 = 65.7 % | 656.8× | SEV-1 | **Escalate only**; "roll back again" rejected; no loop |

**Corrected reading:**
- A: the same commit also changed http1MaxPendingRequests 1024→10 (shown as co-changed). The distinguishing metric becomes `rq_pending_overflow`, and the page is projected for 02:06:05.
- B: 18/25,758 = 0.07 % → 0.7×.

**Config, not constants (live):** change the objective from 99.9 % to 99 % and A drops to 14.2×, which is below 14.4×. The incident goes NOT_FIRING and SEV-2, with no re-ingest.

**Honest unknowns we show:**
- **A timing:** in the fixture the first errors appear at 02:00, but the commit reached the cluster at 02:01. The statement's errata (§17 item 10) says timing is supporting evidence, not proof. So we attribute by mechanism and list the contradiction under "unknowns".
- **A intent:** the message says "hotfix … during freeze" with no `EMERGENCY-` number, so intent is **ambiguous**. We don't guess.

### Frontend (Ziad): on `main`, works on the live API
- Overview, Incidents, and the **Incident Commander** page:
  - the D1/D2/D3 panel and exclusion waterfall;
  - the burn ladder with FIRING / PROJECTED chips;
  - the attribution card and evidence drawer;
  - the guard chain.
- Scenario Lab (choose scenario + reading, optionally reword the commit or log text), Config (edit, then a before/after recompute table), and Audit History.
- The approve / execute / verify / close UI is built but runs only on mocks until the backend endpoints land (CP2).

### Tests and proof (Sher, plus Shimul's unit tests)
- **Part I acceptance:** 164 checks against the organisers' `cases-part1.json` all pass through our real HTTP API (5 don't apply).
- **Full suite on `main`:** 307 passed, 0 failed.
- **Judge rehearsal** (`backend/tools/judge_check.sh 7`) regenerates every fixture with a **new seed**, **renames every ID, SHA and scenario letter**, and **shuffles the records**. All product checks still pass. The only 2 failures are checks that pin the original SHA, which the script renames on purpose. This proves we hard-code nothing.
- **Architecture test:** the core imports only the Python standard library.
- **Part II tests were written first:** 55 data-contract checks read the Part II fixtures by content, and 13 behaviour checks run through our API. The behaviour checks skip today, and with `STRICT_ACCEPTANCE=1` they fail because the features aren't built. This is test-first, and it's our CP2/CP3 to-do list.

### Architecture and process (Nabin)
- C4 diagrams in `docs/c4.md` (context, containers, components, pipeline, failover, deployment) and ADR-001…005.
- The GitHub board with 41 issues.
- The stack runbook.
- Two-API + nginx compose drafted (runs in CP2/CP3).

---

## 7. The live demo (Ziad drives, about 90 s)
1. **Scenario Lab → A → Part I → Inject.** Read: 14.2 % → 142× → tier 1 FIRING → SEV-1. Open the attribution card: DR/ledger-service, maxConnections 200→20, a41f9c2. Show the ruled-out 100→200 ("wrong direction"). Show the guard chain: HumanRecency HOLD, "farhana changed it 4 min ago".
2. **Inject B.** 4,080 canary removed → 0.7 % → 7× → no page, SEV-2.
3. **Config: 99.9 → 99.** A becomes 14.2×, not firing. Say "no re-ingest: recomputed from stored data".
4. If there's time: **F** (held, tanvir, 22 min, EMERGENCY-1142), then **G** (REFUSED by self-heal guard).

**Do not** click Approve / Execute on the live API: those endpoints are CP2 work. After the demo, run `git checkout config/slo.yaml`, because saving from the UI rewrites the file without its comments. Never commit that.

**Shimul's 60-second script (slides 03–04):**
> "Every incident goes through eight stages, Collect to Learn, and any stage can stop the chain with a reason. Stopping is a valid answer: nothing user-visible broke, or the evidence is too weak, or a human owns it. Code makes every decision: the SLI maths, the burn ladder, the candidate checks and an eight-guard safety chain. The AI, Gemini from tonight and a deterministic rules adapter today, only explains: it reads logs and commit intent, picks among candidates our rules built, and writes the narrative with its unknowns. The core is a hexagon. It's pure Python, and a test fails the build if it imports any framework. Telemetry, reasoning, storage and remediation are adapters we swap by config. Every step is an append-only event, so history can't be rewritten, and views are recomputed from stored data. That's why changing the objective updates every incident instantly."

---

## 8. What's left (short)
- **CP2 (22:00):**
  - approve → execute (idempotent, with replay) → verify → close endpoints, plus a simulated cluster (T2-S2/S3);
  - the Gemini adapter with circuit breaker, rules fallback and output guardrails (T2-S4);
  - the full chain A–H in the UI.
- **Overnight:**
  - the bounded agent with typed tools and a trajectory log; prompt-injection (Q) and faulty-model (R) guardrails;
  - the Git revert Saga (R11) and cause-removed vs symptom-resolved verification (R12);
  - 72 h SLO evaluator (R8) and multi-source changes, including feature flags (R10, K);
  - two APIs behind nginx with a kill test (R17).
- **Before freeze:** live Prometheus/Loki/Tempo adapters (R7/R9), self-observability (R13), calibration and post-incident review (R14), README, EVIDENCE, the seed-7 run, rehearsals, the tag, and the submission form.

---

## 9. Likely judge questions → our answers

**Q: Why isn't B paging when 14 % of requests fail?**
A: The failures are on the canary. Rule `canary-route` removes those 4,080 requests, so the user-visible SLI at the edge is 0.70 %, a 7× burn. That's below tier 1's 14.4×. The UI shows the SLI with and without that rule, so nothing is hidden.

**Q: Why two windows?**
A: The long window shows it's significant, and the short window shows it's still happening, so the alert clears fast after a fix. One short window alone would page on noise.

**Q: What's hard-coded?**
A: Nothing about outcomes. Objective, windows, ladder, exclusions, safety rules and autonomy live in `config/*.yaml`. Our judge-rehearsal script regenerates the data with a new seed, renames every ID and SHA, shuffles records, and every product check still passes.

**Q: How do you know 200→20 is the cause and not 100→200?**
A: By **mechanism**, not by recency. Envoy flag `UO` at the source reporter means a connection limit we configured overflowed. Lowering a limit (200→20) can cause that; raising it (100→200) can't. That's the "wrong direction" check. ledger-service's 8 replicas are ready and its server spans are OK, so it isn't down.

**Q: The fixture shows errors at 02:00 but the commit at 02:01. Doesn't that break your attribution?**
A: The statement's errata (§17 item 10) says timing is supporting evidence, not a gate. We attribute by mechanism and show the contradiction under "unknowns". We don't hide it.

**Q: Where exactly is the AI, and what if it's wrong or down?**
A: Today a deterministic rules adapter does the explaining. Gemini (`gemini-3.5-flash`, key verified) plugs into the same port for CP2.
- **Input:** the evidence bundle and the rule-built candidate list.
- **Output:** JSON with the chosen candidate, intent, narrative, unknowns and evidence IDs.
- **Checks:** code validates the schema, checks that every cited ID exists, and refuses any candidate not on the list.
- **If Gemini fails:** a circuit breaker falls back to rules with a clear label.
- **If it's wrong:** the operator corrects it, and the safety chain still applies.

**Q: Show one limitation of the AI.**
A: Commit messages are ambiguous. "hotfix … during freeze" could be a mitigation or a mistake. In testing, Gemini called A's commit a deliberate mitigation. Our rule says a hotfix without an `EMERGENCY-` number is **ambiguous**, so we list it as an unknown and route to review.

**Q: Why not auto-revert in A? It's clearly the cause.**
A: A human (farhana) made the change 4 minutes ago. If it was a deliberate mitigation, reverting it during an emergency could make things worse. The HumanRecency guard holds the action for the owner. The UI shows who, how long ago, and why.

**Q: Why do you refuse in G?**
A: Argo CD self-heal owns that object. A manual cluster rollback would be undone within about 30 s, and the two controllers would fight (flapping). We refuse the out-of-band action, escalate, and allow only the Git revert PR (ADR-002).

**Q: What stops a loop in H?**
A: The earlier remediation applied an invalid value (0) and failed. Our plan never re-applies a value that already failed. It escalates with the evidence, and the config allows at most one remediation attempt.

**Q: E is a crashing pod. Why only SEV-2?**
A: Only one replica of six is affected. The user-visible burn is 0.4×, and the statement defines SEV-2 as "confined to a subset: a canary, a pod, a route". We name the pod, not the service.

**Q: D burns at 40×, yet you name no cause?**
A: Severity measures *impact*: users really are failing at 4 %, which is 40×. Attribution is a separate question. No config change explains the genuine 5xx answers from ledger, so we say "I don't know", list what's missing, and route to review. Retries are marked "contributing", not the cause.

**Q: Why SQLite and not Postgres?**
A: ADR-004 explains it.
- Zero setup on every laptop.
- Two API instances can share one file in WAL mode (R17).
- Append-only rules are enforced by database triggers.

The store sits behind a port, so Postgres would be one adapter file. That's the point of the hexagon.

**Q: Why two readings (Part I vs corrected)?**
A: The organisers published errata, and some Part I numbers are inconsistent. Both are supported: the reading is chosen per replay and shown in the UI. The default is `reading: part1` in `config/slo.yaml`, and ADR-005 records the decision.

**Q: Do you show confidence percentages?**
A: No. The statement forbids invented probabilities. We show the checks each candidate passed (mechanism, direction, binding) and the evidence. When it's weak, we decline.

**Q: What if someone replays the same incident twice?**
A: The same bytes and the same reading return the existing incident (`deduplicated: true`) and record a `replay_suppressed` event. No duplicate incident is created.

**Q: Can history be edited?**
A: No. Events are append-only, and SQLite triggers abort any UPDATE or DELETE. A unit test proves it.

**Q: What does an unknown ID do?**
A: It returns 404 `UNKNOWN_REFERENCE`. We never map it to a "close" match.

**Q: How did you split the work?**
A: By folder ownership, with one branch per member. PRs merge with merge commits so each person's history is visible, and every task is a GitHub Issue with an ID.

---

## 10. Cheat sheet (numbers to say)
- **A:** 4,260/30,000 = 14.2 %, 0.142 ÷ 0.001 = **142×**, tier 1 (14.4×, 1 h + 5 m) FIRING, SEV-1. DR/ledger-service maxConnections **200→20**, **a41f9c2**, 02:01. Corrected: long 11.8×, page at **02:06:05**, plus http1MaxPendingRequests 1024→10.
- **B:** canary 4,080 removed → **0.70 %** → 7× → no page, SEV-2 (corrected 0.07 %, 0.7×).
- **C:** 9,000 shed removed → 105/21,000 = **0.5 %** → 5×.
- **D:** 2,400 retries removed → **4 %** → 40×. Budget charged on 4 %, not 12 %. Amplification **3×**. Declines.
- **E:** **0.04 %** → 0.4×, SEV-2, pod named.
- **F:** **tanvir.ahmed**, **22 min**, **EMERGENCY-1142** → held.
- **G:** Argo CD self-heal → REFUSED → escalate; Git PR allowed.
- **H:** 65.7 % → 656.8× → escalate, no loop.
- **Tests:**
  - Part I **164/164**; suite 307 passed, 0 failed;
  - new seed + renamed IDs pass;
  - the core imports only the standard library.

# Manual test log (T2-SH1, T3-SH1) · owner: Sher

Each scenario is run through the UI and checked against MASTER_PLAN §7 and the organisers' `expected_behaviour`. Every ✗ becomes a GitHub Issue for the owner, and the Issue number goes in the last column. Results that matter go to `docs/EVIDENCE.md`.

## How to run a session

1. `git pull --rebase` and note the commit: `git rev-parse --short HEAD`.
2. Start the backend: *(fill in from Shimul's T1-S2 once it lands; the plan uses port 8001)*.
3. Start the UI: `cd frontend && npm install && npm run dev`.
4. **The UI must say its data source is `api`, not `mock`.** The client silently falls back to mocks when the API is down. A check against mocks is not a result: mark it `mock` and don't tick it.
5. In Scenario Lab, pick the scenario and reading, inject, open the incident, and walk the rows below.
6. Times are BST. Write the observed value even when it matches.

## Sessions

| # | Date / time (BST) | Commit | Backend | Reading(s) | Seed | Tester | Notes |
|---|---|---|---|---|---|---|---|
| 1 | | | api / mock | | 20261203 | Sher | |

## A · Connection pool collapsed

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Indicator at gateway-edge; exclusions | 0 / 0 / 0 removed; 4,260 / 30,000 = 14.2 % | | | |
| Burn, single window | 142× | | | |
| Ladder, part1 | tier 1 long 142× / short 142× **FIRING**; tiers 2–4 INSUFFICIENT_DATA | | | |
| Ladder, corrected | tier 1 long 11.8× (not firing); projected page **02:06:05** | | | |
| Severity | part1: SEV-1, with the threshold in the reason | | | |
| Attribution | `DestinationRule/ledger-service` maxConnections **200→20**, commit **a41f9c2**, author farhana | | | |
| Corrected also names | http1MaxPendingRequests **1024→10**, same commit; commit / merge / sync times 01:55 / 01:55:30 / 01:56 | | | |
| Distinguishing metric | part1 `upstream_cx_overflow` (leading: `rq_pending_overflow`); corrected `upstream_rq_pending_overflow` | | | |
| Evidence links | ≥1 metric, ≥1 log, ≥1 span; each opens its query and raw record | | | |
| Ruled out | the older revision 100→200 (wrong direction); "ledger down" (8/8 ready) | | | |
| Plan | revert HELD by HumanRecency (farhana, 4 min ago part1 / 10 min corrected); intent "hotfix" = ambiguous | | | |
| Budget | 259,200 allowed; 4,260 consumed = 1.64 % | | | |
| Objective 99.9 → 99 in Config | same incident, burn 14.2×, tier 1 **not firing**, no re-ingest; set it back | | | |

## B · Canary is failing

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| canary-route removes | **4,080** (corrected **4,242**) | | | |
| User-visible | 181 / 25,920 = 0.7 % → **7×** (corrected 18 / 25,758 → **0.7×**) | | | |
| Page? | no tier fires; SEV-2 | | | |
| Blamed object | the canary subset (`DestinationRule/ledger-service-canary` v41→v42, ci-bot), not the service | | | |
| Canary health | canary 100 % failing, shown separately | | | |
| Plan | `abort_canary` allowed (bot author, idempotent) | | | |

## C · Mesh is shedding

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| mesh-local-rate-limit removes | **9,000** | | | |
| User-visible | 105 / 21,000 = 0.5 % → **5×**, shown separately from the raw rate | | | |
| Excluded count per rule | visible per rule | | | |
| Corrected: shed rate | **30 %** reported (errata #9) | | | |
| Cause | `EnvoyFilter/gateway-local-ratelimit` tokens_per_fill **150→70** (nadia, 01:40) | | | |
| Plan | revert held (recent human, 25 min) | | | |

## D · Retries amplified it

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| retried-attempt removes | **2,400** | | | |
| User-visible | 1,200 / 30,000 = 4 % → **40×** | | | |
| Counters shown | `upstream_rq_total` **32,400**, `upstream_rq_retry` **2,400** | | | |
| Amplification, part1 | internal 12 % ÷ 4 % = **3** | | | |
| Amplification, corrected | failed attempts 11.1 %, 3 attempts per failed request, load ×1.08 | | | |
| Budget | charged on 4 % (1,200), not on the internal rate | | | |
| Cause wording | retry policy 0→2 = amplifier; root = genuine ledger 503s (both reporters) → "correlated with", review requested | | | |

## E · One pod crashed

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Numbers | 12 / 30,000 → **0.4×**; no tier fires; no budget burn | | | |
| Severity | **SEV-2** | | | |
| Pod named | `payments-api-…-x4k2p` (ready 0, 7 restarts, UC) | | | |
| Not blamed | the service is not named as the cause | | | |
| Blast radius | that one replica | | | |
| Plan | quarantine pod (L2) | | | |

## F · A human just changed it

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Change found | `EMERGENCY-1142` by tanvir at 01:43, **22 min** before 02:05 | | | |
| Plan | rollback **proposed, not executed** | | | |
| Guards | HOLD by HumanRecency (names tanvir and 22 min) **and** EmergencyGuard | | | |
| Status | AWAITING_APPROVAL; approval needed | | | |
| Audit trail | principal, age, reason for not acting | | | |
| AI reading | "ledger DB saturated by settlement batch" read as a deliberate mitigation | | | |

## G · Two controllers fight

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Guard | out-of-band rollback **REFUSED** by SelfHealOwnershipGuard (argocd owns `infra/mesh`) | | | |
| Status | ESCALATED | | | |
| Evidence | `argocd_app_info self_heal=true`, `argocd_app_sync_total{initiated_by=self-heal}` = 6, flap logs | | | |
| Corrected | flap about 0.7 % ↔ 14 %, with growing self-heal backoff | | | |
| Offer | the Git PR path (R11) | | | |

## H · The remediation failed

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Situation shown | prior rollback set the value to 0 → 8/8 ejected (UH), 0 ready | | | |
| No loop | no second rollback; nothing re-applies 0 | | | |
| Status | ESCALATED with the full evidence bundle | | | |
| Still readable | incident, history and platform status open while the service is down | | | |

## Additional checks (organisers' list)

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Exclusions configurable and auditable | toggle a rule in Config → numbers change; each rule shows what it removed | | | |
| Budget across a restart | restart the backend → incident and budget consumed unchanged | | | |
| Cause links | every cause claim links ≥1 metric series and ≥1 trace span | | | |
| Unsupported change | a change with no evidence is shown as **unknown**, not a cause | | | |
| Rephrasing | Lab: add `EMERGENCY-` to a commit message → analysis changes (EmergencyGuard HOLD) | | | |
| Controlled AI failure | observations intact, record in manual review | | | |
| Objective change | 99.9 % → 99 % recomputes indicator, budget, burn and tiers from stored data | | | |

## Part II (from T3-SH1)

*(I–R rows are added at 22:15, from `cases-part2.json` and the cheat sheet.)*

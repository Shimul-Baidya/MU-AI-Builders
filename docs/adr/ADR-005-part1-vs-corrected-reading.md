# ADR-005: Part I vs corrected reading, and the missing long window

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-04 |
| Drafted by | Nabin (T1-N1) |
| Requirements | R1, Appendix C, Section 17 errata #1 to #6, #9, #11 |

## Context

- **Two readings of the same data.** Section 17 corrects several Part I numbers. "Part I checks accept either reading if the team states which one it used, and Part II checks use the corrected one (`fixtures/corrected/`)." The main differences:

  | Scenario | Part I | Corrected |
  |---|---|---|
  | A | 4,260 / 30,000 = 14.2% → 142×, tier 1 firing | Same rate, but the 1 h window is 11.8× (errata #5), so tier 1 is **not yet** firing. The same commit also lowered `http1MaxPendingRequests` 1024→10 (errata #3). |
  | B | Canary removes 4,080. User-visible 181 / 25,920 = 0.7% → **7×** | Canary removes 4,242. User-visible 18 / 25,758 = 0.07% → **0.7×** (errata #1) |
  | D | Internal 12%, amplification 12 ÷ 4 = 3 | Failed attempts 3,600 / 32,400 = 11.1%, 3 attempts per failed request, load amplification 32,400 / 30,000 = **1.08×** (errata #4) |

- **The 5-minute fixtures have no long window.** Tier 1 of the burn-rate ladder needs a 1-hour long window **and** a 5-minute short window, both above 14.4×. Scenarios A to H cover only 02:00–02:05. Any answer for the 1-hour window is an assumption, and errata #5 asks us to state it.
- **Judges will change the objective** (for example 99.9% to 99%) and expect everything to recompute without re-ingesting.

## Decision

1. **A config switch:** `reading: part1 | corrected` in `config/slo.yaml` (default `part1`). Every computed incident records the reading it used, and the UI shows it as a badge.
2. **Missing long window, Part I reading** ("if the rate held", Appendix C): tier 1 uses the 5-minute rate for the 1-hour window too. A gives 142× / 142× → **FIRING**, B gives 7× → not firing, D gives 40× → FIRING. Tiers 2–4 show `INSUFFICIENT_DATA` rather than an invented value.
3. **Missing long window, corrected reading.** We assume the 55 minutes before the window were **clean**, at the fixture's stated request rate. For A: 4,260 errors / 360,000 requests = 1.18% → **11.8×**, below 14.4×, so **not firing**.
   - We also compute a **projected fire time**: when the long window would cross the threshold if the current rate held.
   - With traffic constant and a clean prior, the long-window error count grows by `error_rate × rps` per second. It crosses the threshold after `t = factor × (1 − objective) × long_window ÷ error_rate`.
   - For A: 14.4 × 0.001 × 3,600 s ÷ 0.142 = 365 s = **6.08 min after onset → 02:06:05**.
   - Such a tier gets the state `PROJECTED`, with `projected_fire_at`. The UI shows this "projected page" next to the ladder.
   - Tiers 2–4 use the same clean-prior assumption. Their short windows (30 min and longer) are mostly the clean prior, so on a 5-minute fixture they come out `NOT_FIRING`. Each tier carries the assumption it used, and the UI shows it.
   - The four states are `FIRING`, `PROJECTED`, `NOT_FIRING` and `INSUFFICIENT_DATA` (`backend/core/slo/burn.py`).
4. **The single-window burn is always shown** next to the two-window ladder, because Decision 1 asks for it.
5. **Part II scenarios always use the corrected data.** The 72-hour counter fixtures (R8) have real long windows, so no assumption is needed there: all four tiers are evaluated from counters.
6. **Everything is derived from config and stored observations.** Objective, windows, tier factors and reading are read at compute time. Changing them recomputes from stored observations, with no re-ingest. With a 99% objective, A becomes 14.2× (below 14.4, tier 1 stops firing) and D becomes 4×.
7. **Corrected-only answers are switched by the reading,** not by scenario letters. For example, the distinguishing metric for A is `upstream_rq_pending_overflow` (counts the 503s, flag UO), with `upstream_cx_overflow` as the early queueing signal (errata #2). This keeps the "no hard-coding" rule.

## Consequences

**Good**
- We can answer both Part I checks and Part II checks, and say which reading each answer used.
- Judges see we read the errata. The projected page time is a small innovation that comes straight from errata #5.
- The objective-change demo (99.9% → 99%) works in both readings.

**Costs**
- Two code paths to test. The acceptance tests (T1-SH1) run both `fixtures/` and `fixtures/corrected/`.
- "Clean prior 55 minutes" is an assumption. It is stated in the UI, in the README and in `docs/EVIDENCE.md`.
- Part I's extrapolation overstates the long-window burn. We label it, but a reader who misses the badge could misread it.

## Alternatives considered

| Option | Why not |
|---|---|
| Corrected only | Part I checks and the checkpoint walkthrough expect 142× FIRING for A. Losing those answers costs marks for no gain. |
| Part I only | Technically wrong (errata #1 to #5), and Part II checks use the corrected data. |
| `INSUFFICIENT_DATA` for every tier | Honest, but it gives no answer to "is it burning?" (D1), which is the first judgement the platform must make. |
| Assume the prior hour ran at the fixture's baseline error rate instead of zero | Slightly more realistic, but it moves the numbers away from the errata's stated 11.8× and 02:06:05, which the checks use. |

## How we check it

- Unit tests (**exist**, `backend/tests/unit/test_core.py`, T1-S1): A 142×, B 7× (Part I) and 0.7× (corrected), D 40×; A in the corrected reading is `PROJECTED` with `projected_fire_at` 02:06:05.
- Acceptance tests (**exist**, `backend/tests/acceptance/test_part1.py`, T1-SH1) run every Part I case in both readings. The seed-7 run is recorded in `docs/EVIDENCE.md`.
- Objective changed to 0.99: A's single-window burn becomes 14.2× and tier 1 stops firing. A unit test (**exists**, `test_objective_is_config_not_constant`) recomputes the same data with the changed config. In the app, the Config page sends `PUT /api/config/slo` and the incident is recomputed from its stored observations (T1-S2, T1-Z1).

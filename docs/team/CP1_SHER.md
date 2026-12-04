# Checkpoint 1 (16:00) · Sher's notes

My slot is **Quality, 30 seconds**, after Ziad and Shimul (MASTER_PLAN §8.1). At the 15:20 rehearsal everyone also explains D1–D3 and one scenario.

## Before speaking (15:50)

In Git Bash, from the repo root. The backend is on the `backend` branch until its pull request is merged; read this page before switching, because that branch holds an older copy.

```bash
git switch backend && git pull --rebase
(cd backend && .venv/Scripts/python.exe -m pytest tests/acceptance -q -rs)          # default seed
PYTHON="$PWD/backend/.venv/Scripts/python.exe" bash scripts/new_seed_check.sh 7      # seed 7
git switch main
```

**Result at 15:41 (`c7d3c6b`): both runs 279 passed, 32 skipped.** 19 skips are checks that don't apply to a case; 13 are Part II checks for features not built yet. **Use the first script.** Never say "green" if a Part I check was skipped as not built.

## The 30 seconds

**If the app checks ran and passed:**
> "Quality. Our acceptance suite takes the organisers' cases A to H and runs every one through our real API in both readings, Part I and the Section 17 corrected one. It checks the numbers, the ladder, severity, attribution and the safety guards. It's green on the default seed, and green on seed 7, which we regenerate with the organisers' own generator. We also renamed every ID and commit hash, and the product checks still pass. Nothing in the tests is typed in: names, SHAs and ages are read from the fixture, so a renamed ID can't fool it. From Checkpoint 2 we run it in strict mode, so a missing feature fails instead of skipping."

**If the backend wasn't ready (app checks skipped):**
> "Quality. Our acceptance suite is in the repo. Sixty data checks recompute every organiser number from the raw fixtures, and they're green on the default seed and on seed 7. Another hundred and eighty checks run cases A to H through our API in both readings. They're written and tested against hand-built right and wrong answers, and they turn on the moment the backend endpoint lands. Nothing is hard-coded: values come from the fixture, so it survives a new seed."

## If asked

- **How do you know the tests themselves are right?** Two independent sources must agree: the organisers' `cases-part1.json` and our own recomputation from the fixture rows. I also fed the behaviour tests deliberately wrong answers (wrong SHA, executed rollback, retry to the failed value, blaming the service instead of the pod), and every one was caught.
- **What does a new seed change?** Which rows fail gets reshuffled. Totals, SHAs and names stay. Judges may also rename IDs, which is why we select cases by content and read every value from the fixture.
- **What's not automated yet?** C's shed rate and G's flap range under the corrected reading, the budget surviving a restart, rephrasing in the Lab, and a controlled AI failure. Those go in the manual test log from 16:15. Part II (I–R) checks are written and turn on as those features land tonight.
- **Which reading do you use?** Both are tested. `config/slo.yaml` sets the default, `reading: part1`. Part I extrapolates the 1 h window, so A pages at 142×. Corrected assumes a clean prior hour: A's long window is 11.8×, so it doesn't page yet and we show a projected page at 02:06:05.

## D1–D3 in my words (rehearsal)

- **D1, is it burning?** Measure at the gateway edge, after removing canary, rate-limited (429) and retried requests, and show what each rule removed. Page only if the long and the short window both burn past the tier's factor. A: 14.2 % is 142×, so tier 1 fires. B: the canary is removed, 0.7 % is 7×, so no page.
- **D2, which thing is broken?** payments-api is the victim. The 503s carry flag UO at the source sidecar, which is upstream overflow. The cause is `DestinationRule/ledger-service` maxConnections 200→20 (plus http1MaxPendingRequests 1024→10 in the corrected data), commit a41f9c2.
- **D3, can we auto-fix?** Not if a human changed it less than 30 minutes ago, not if the message starts with `EMERGENCY-`, and not out-of-band when Argo CD self-heal owns the path. Then we propose a fix, hold it for approval, or go through a Git PR.

## My scenario: D, "Retries amplified it"

> 32,400 attempts reach the ledger, but only 30,000 are user requests. The other 2,400 are retries. The `retried-attempt` rule removes them, so users see 1,200 failures out of 30,000: 4 %, a 40× burn. Inside the mesh the error rate is 12 %, 3× worse than what users see. That's the amplification, and the counters `upstream_rq_total` and `upstream_rq_retry` prove it. The budget is charged on the 4 %, never the 12 %. The retry policy (0→2 attempts) is the amplifier, not the root: the ledger's own 503s show at both reporters. So we say "correlated with" and ask for review. Corrected reading: 11.1 % of attempts failed, 3 attempts per failed request, 1.08× extra load.

## My 20-second contribution (final review)

> "I built the acceptance suite and the new-seed check. Every organiser case runs through our real API in both readings, on the default seed and a regenerated one. I also own the evidence file, the manual test log and the README, so a judge can check every claim and start the app from scratch."

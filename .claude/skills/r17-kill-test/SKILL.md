---
name: r17-kill-test
description: Run the R17 kill test. Two API instances behind nginx plus a separate worker; kill one instance mid-incident and prove the UI keeps working and a replayed action is applied once. Produces timestamped evidence for docs/EVIDENCE.md.
---
# R17 kill test (two instances, one killed)

The source of truth is `docs/team/STACK_RUNBOOK.md` §2–§3. This skill is the short path.

## Run
```bash
cd "$(git rev-parse --show-toplevel)" && docker compose -f stack/compose.platform.yml up -d --build
bash scripts/kill_one_api.sh                 # kill instance 1, 20 probes through :8080
bash scripts/kill_one_api.sh --restore       # bring it back and probe again
```
For the replayed-action check, point it at an approved action:
```bash
INCIDENT_ID=… PLAN_ID=… ACTION_ID=… bash scripts/kill_one_api.sh
```

## Pass criteria (statement §18 R17)
- The killed instance stops answering. Probes through the balancer keep succeeding, served by the other instance (`x-served-by`).
- The same idempotency key, sent before and after the kill: the second answer is 200 `replayed`. History has exactly one `action_executed`.
- Worker killed: actions wait in the outbox, `/api/readyz` says **degraded**, `worker_stalled` fires; on restart each action is applied once.

## Guardrails
- Never kill the database or delete `data/*.db` during the test; the store is shared state.
- Paste the script's UTC/BST output and the commit hash into `docs/EVIDENCE.md`. Label each line measured or simulated.

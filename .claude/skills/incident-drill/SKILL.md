---
name: incident-drill
description: Drive one incident end to end against a running CHA-BAGAN OPS AI backend (replay, agent run, trajectory, approve, execute, verify, close) and read every guardrail decision. Use to rehearse a demo or to check an agent change.
---
# Incident drill (the platform's own agent loop)

**Guardrails for this drill:**
- Use a scratch database, never the demo one: `DB_PATH=/tmp/drill.db`.
- Never print `.env`.
- Tests never call Gemini. Only this drill does, with `"adapter": "llm"`, which costs 4 calls.

## 1. Start a scratch backend
```bash
cd "$(git rev-parse --show-toplevel)/backend" && DB_PATH=/tmp/drill.db .venv/bin/uvicorn app.main:app --port 8011
```

## 2. Replay and watch the agent investigate (auto-run: rules)
```bash
API=http://localhost:8011/api
IID=$(curl -s -X POST $API/replays -H 'content-type: application/json' -d '{"scenario":"A","reading":"part1"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["incident_ids"][0])')
curl -s $API/incidents/$IID/trajectory | python3 -m json.tool
```
Each step shows:
- `role`, `tool` and `skill` (the runbook it ran under);
- `guardrails`: one decision per layer: input, output, tool, policy, budget;
- `result`;
- `summary`.

## 3. The Gemini crew, scenario R, take-over and the kill switch
```bash
curl -s -X POST $API/incidents/$IID/agent/run -H 'content-type: application/json' -d '{"adapter":"llm"}'    # 202, background
curl -s -X POST $API/incidents/$IID/agent/run -H 'content-type: application/json' -d '{"adapter":"fault"}'  # scenario R
curl -s -X POST $API/incidents/$IID/agent/takeover -H 'content-type: application/json' -d '{"actor":"sre-demo","role":"sre-oncall","rationale":"I drive"}'
curl -s -X POST $API/kill-switch -H 'content-type: application/json' -d '{"on":true}'   # then {"on":false}
```
Expected for scenario R:
- F1 and F2 rejected by **output**, F3 by **tool**, F4 by **policy**, F5.3 by **budget**.
- Then the incident is ESCALATED.

## 4. Human checkpoints
- Approve: `POST $API/incidents/$IID/approvals` with the action's `args_hash` from the view.
- Edit: `POST $API/incidents/$IID/plans/{plan_id}/edit` with `{action_id, args, rationale}`. Re-approve the new hash.
- Execute twice with the same `idempotency_key`: 202, then 200 `replayed`.
- Then `verification` and `closure`.

## What "good" looks like
- No action runs without a matching approval, except at **L3**, for actions whose runbook and guards allow it. A Git remediation is never automatic.
- Every refusal names its guard or guardrail layer, and is in `/api/history/{id}`.

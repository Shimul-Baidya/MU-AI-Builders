---
name: backend-done
description: The definition of done for any backend change in this repo. Lint, the full test suite, the hexagonal boundary and the no-hard-coding rules from CLAUDE.md. Run before handing a chunk to the team lead for commit.
---
# Backend definition of done

```bash
cd "$(git rev-parse --show-toplevel)/backend" && .venv/bin/ruff check . && .venv/bin/pytest -q
```

## Must hold
- `backend/core/**` imports only the standard library and `core` (`backend/tests/test_architecture.py`).
- No outcome hard-coded for a record ID, SHA, scenario letter, name or number. Tests pick cases by content.
- Settings come from config (`config/*.yaml`), not constants. Secrets come only from `.env`, never printed.
- Unknown IDs → 404, never mapped to a known one.
- History is append-only events.
- The model never decides policy: guards, autonomy, budgets and the lifecycle are code. New agent behaviour gets a test with a **fake model**; tests never call the network.
- A new agent tool needs:
  - an entry in the `config/agent.yaml` allowlist;
  - a runbook in `skills/` that lists it;
  - a test that the tool guardrail rejects it without them.

## Hand-off
- List the files changed for the commit, grouped by chunk.
- Never commit or push yourself. The team lead runs git.

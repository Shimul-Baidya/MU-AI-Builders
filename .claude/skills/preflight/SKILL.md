---
name: preflight
description: Run every quality gate (secrets, ruff, hexagonal boundary, tests, new seed, compose, UI build) before a commit, merge or demo. Use when asked whether the repo is ready, green or safe to merge.
---

# Preflight

1. From the repo root run `bash scripts/preflight.sh` (about 2 minutes; `--quick` skips the new-seed run and UI build).
2. Report the summary table exactly as printed, with the time. A `SKIP` is not a pass: say which gate did not run and why.
3. If a gate fails, show its output and stop. Fix only inside the folders your task owns (docs/MASTER_PLAN.md, section 6).

## Rules
- Never make a gate pass by deleting or weakening a test, or by editing expected numbers in `tests/acceptance/`.
- Never hard-code a record ID, scenario letter, SHA or name to satisfy a case: judges use a new seed.
- The same script runs in CI (`.github/workflows/ci.yml`).

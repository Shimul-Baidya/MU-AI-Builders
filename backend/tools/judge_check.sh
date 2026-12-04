#!/usr/bin/env bash
# Rehearse the judges' "new seed + renamed IDs" check (statement Section 15, cases-part1.json note).
# 1. regenerate every fixture with another seed; 2. rename every record id, commit sha and scenario
# letter and shuffle record order; 3. run the acceptance suite against the result.
# Expected: only test_fixture_contract::test_ground_truth_present fails (the case file pins the
# original sha a41f9c2, which step 2 renames on purpose). Every product check must pass.
set -euo pipefail
cd "$(dirname "$0")/.."
SEED="${1:-7}"
OUT="$(mktemp -d)/fixtures-seed-$SEED"
python3 ../tools/make_fixtures.py --seed "$SEED" --out "$OUT" >/dev/null
python3 tools/perturb_fixtures.py "$OUT"
FIXTURES_DIR="$OUT" .venv/bin/pytest -q tests/acceptance -rs "${@:2}"

#!/usr/bin/env bash
# New-seed acceptance run (T1-SH1, T4-SH1). Judges regenerate the fixtures with another seed and
# rename IDs, so we do the same: regenerate, then run the unchanged acceptance suite on the result.
#
#   scripts/new_seed_check.sh             # seed 7
#   scripts/new_seed_check.sh 42          # any seed
#
# Optional environment:
#   OUT             where the fixtures go (default ${TMPDIR:-/tmp}/seed<SEED>). Never the repo's
#                   fixtures/: the generator's own default would overwrite the committed set.
#   PYTHON          interpreter, may carry arguments (default python3, else python; e.g. "py -3.11")
#   MAKE_FIXTURES   the generator (default <repo>/tools/make_fixtures.py)
#   CASES_DIR       folder with cases-part1.json (default <repo>/tests/acceptance)
#   PYTEST_ARGS     extra pytest arguments (default: -q -rs)
#   STRICT_ACCEPTANCE=1   "not built yet" skips fail instead (from Checkpoint 2 on)
#   ACCEPTANCE_TARGET     api (default) or selftest; see backend/tests/acceptance/README.md
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SEED="${1:-${SEED:-7}}"
OUT="${OUT:-${TMPDIR:-/tmp}/seed$SEED}"
PYTHON="${PYTHON:-$(command -v python3 || command -v python)}"
MAKE_FIXTURES="${MAKE_FIXTURES:-$ROOT/tools/make_fixtures.py}"
export CASES_DIR="${CASES_DIR:-$ROOT/tests/acceptance}"

case "$(cd "$(dirname "$OUT")" 2>/dev/null && pwd)/$(basename "$OUT")" in
  "$ROOT/fixtures"|"$ROOT/fixtures/"*) echo "OUT must not be the repo's fixtures/ folder" >&2; exit 2 ;;
esac
[ -f "$MAKE_FIXTURES" ] || { echo "no generator at $MAKE_FIXTURES (set MAKE_FIXTURES)" >&2; exit 2; }
[ -f "$CASES_DIR/cases-part1.json" ] || { echo "no cases-part1.json in $CASES_DIR (set CASES_DIR)" >&2; exit 2; }

echo "== seed $SEED -> $OUT"
# shellcheck disable=SC2086  # PYTHON may be "py -3.11"
$PYTHON "$MAKE_FIXTURES" --seed "$SEED" --out "$OUT"

echo "== acceptance suite on seed $SEED (cases: $CASES_DIR)"
cd "$ROOT/backend"
# shellcheck disable=SC2086
if FIXTURES_DIR="$OUT" $PYTHON -m pytest tests/acceptance ${PYTEST_ARGS:--q -rs}; then
  echo "== seed $SEED: PASS"
else
  code=$?
  echo "== seed $SEED: FAIL (pytest exit $code)"
  exit "$code"
fi

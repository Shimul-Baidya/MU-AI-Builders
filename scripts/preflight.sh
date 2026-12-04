#!/usr/bin/env bash
# One command for every quality gate. The same script is run by people, by CI
# (.github/workflows/ci.yml) and by repo agents (.claude/skills/preflight). It changes no source file.
#
#   bash scripts/preflight.sh             # all gates
#   bash scripts/preflight.sh --quick     # skip the new-seed run and the UI build
#
# Environment: PYTHON (default backend/.venv, else python3), SEED (7),
#              REQUIRE_ALL=1  a skipped gate counts as a failure (used in CI).
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
QUICK=0
case "${1:-}" in
  --quick) QUICK=1 ;;
  "") ;;
  *) sed -n '2,10p' "$0"; exit 2 ;;
esac

if [ -z "${PYTHON:-}" ]; then
  PYTHON="$ROOT/backend/.venv/bin/python"
  [ -x "$PYTHON" ] || PYTHON="$(command -v python3 || command -v python)"
fi
export PYTHON PYTHONDONTWRITEBYTECODE=1

RESULTS=""
FAILED=0
SKIPPED=0
LOG="$(mktemp "${TMPDIR:-/tmp}/preflight.XXXXXX")"
trap 'rm -f "$LOG"' EXIT

gate() {  # gate "name" command...
  local name="$1"; shift
  local start=$SECONDS
  if "$@" >"$LOG" 2>&1; then
    RESULTS="$RESULTS\nPASS  $name ($((SECONDS - start))s)  $(grep -E 'passed|finding|All checks' "$LOG" | tail -1)"
    echo "PASS  $name"
  else
    FAILED=$((FAILED + 1))
    RESULTS="$RESULTS\nFAIL  $name ($((SECONDS - start))s)"
    echo "FAIL  $name"; tail -30 "$LOG"
  fi
}

skip() { SKIPPED=$((SKIPPED + 1)); RESULTS="$RESULTS\nSKIP  $1: $2"; echo "SKIP  $1: $2"; }
in_backend() { (cd "$ROOT/backend" && "$@"); }
scripts_syntax() { local f; for f in "$ROOT"/scripts/*.sh "$ROOT"/stack/faults/*.sh; do bash -n "$f" || return 1; done; }
build_ui() { (cd "$ROOT/frontend" && VITE_API_BASE=/api npm run build); }

gate "secret scan" "$PYTHON" "$ROOT/scripts/secret_scan.py" "$ROOT"
gate "shell scripts parse" scripts_syntax
gate "fixtures match the statement" "$PYTHON" "$ROOT/tools/check_fixtures.py" --dir "$ROOT/fixtures"

if in_backend "$PYTHON" -m ruff --version >/dev/null 2>&1; then
  gate "ruff" in_backend "$PYTHON" -m ruff check . --no-cache
  gate "ruff (scripts and agent hooks)" "$PYTHON" -m ruff check --no-cache \
    --config "$ROOT/backend/pyproject.toml" "$ROOT/scripts" "$ROOT/.claude/hooks"
else
  skip "ruff" "not installed for $PYTHON (pip install -r backend/requirements.txt)"
fi

if "$PYTHON" -c "import pytest, fastapi" >/dev/null 2>&1; then
  gate "hexagonal boundary (core imports)" in_backend "$PYTHON" -m pytest -q -p no:cacheprovider tests/test_architecture.py
  gate "backend tests" in_backend "$PYTHON" -m pytest -q -p no:cacheprovider
  gate "devops and agent-guardrail tests" "$PYTHON" -m pytest -q -p no:cacheprovider "$ROOT/scripts/tests"
  if [ "$QUICK" = 1 ]; then
    skip "new-seed acceptance" "--quick"
  else
    gate "new-seed acceptance (seed ${SEED:-7})" bash "$ROOT/scripts/new_seed_check.sh" "${SEED:-7}"
  fi
else
  skip "backend tests" "pytest or fastapi missing for $PYTHON"
fi

if docker compose version >/dev/null 2>&1; then
  gate "compose files are valid" docker compose -f "$ROOT/stack/compose.platform.yml" config -q
else
  skip "compose files are valid" "docker not available"
fi

if [ "$QUICK" = 1 ]; then
  skip "UI build" "--quick"
elif [ -d "$ROOT/frontend/node_modules" ]; then
  gate "UI build" build_ui
else
  skip "UI build" "frontend/node_modules missing (npm --prefix frontend ci)"
fi

printf '%s\n' "------------------------------------------------------------"
printf '%b\n' "$RESULTS"
echo "preflight: $FAILED failed, $SKIPPED skipped   $(date -u +%Y-%m-%dT%H:%M:%SZ)"
[ "${REQUIRE_ALL:-0}" = 1 ] && [ "$SKIPPED" -gt 0 ] && exit 1
[ "$FAILED" -eq 0 ]

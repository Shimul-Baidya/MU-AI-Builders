#!/usr/bin/env bash
# R17 kill test (statement Section 18, MASTER_PLAN T2-N1 / T4-N1).
#
# Kills one platform API instance while the load balancer keeps serving, then shows:
#   1. the killed instance no longer answers on its own port;
#   2. requests through the balancer (:8080) keep succeeding, served by the other instance;
#   3. optionally, a replayed action with the same idempotency key is applied once.
# Prints UTC and BST timestamps and the commit, ready to paste into docs/EVIDENCE.md.
#
# Usage (from anywhere in the repo):
#   bash scripts/kill_one_api.sh                     # kill instance 1, probe 20 times
#   bash scripts/kill_one_api.sh --instance 2        # kill instance 2 instead
#   bash scripts/kill_one_api.sh --restore           # also bring it back and probe again
#   bash scripts/kill_one_api.sh --mode host         # instances run on the host (uvicorn), not compose
#
# Replay check (optional): point it at an action that is approved or allowed to run.
#   INCIDENT_ID=INC-0001 PLAN_ID=PLAN-1 ACTION_ID=ACT-1 bash scripts/kill_one_api.sh
# The same request (same idempotency key) is sent before and after the kill. Expected:
# the second answer is 200 with the original result, and the incident history shows
# one action_executed and one action_replayed.
#
# Environment overrides: LB_URL (http://localhost:8080), PROBES (20), PROBE_PATH
# (/api/incidents, what the UI polls), ACTOR (r17-kill-test), IDEMPOTENCY_KEY.
# Works with macOS bash 3.2 and Linux bash.

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE_FILE="$ROOT/stack/compose.platform.yml"
LB_URL="${LB_URL:-http://localhost:8080}"
PROBES="${PROBES:-20}"
PROBE_PATH="${PROBE_PATH:-/api/incidents}"
ACTOR="${ACTOR:-r17-kill-test}"
INSTANCE=1
MODE=""
RESTORE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --instance) INSTANCE="${2:-}"; shift 2 ;;
    --mode) MODE="${2:-}"; shift 2 ;;
    --restore) RESTORE=1; shift ;;
    -h|--help) sed -n '2,27p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1 (try --help)" >&2; exit 2 ;;
  esac
done

case "$INSTANCE" in
  1) KILL_PORT=8001; KEEP_PORT=8002 ;;
  2) KILL_PORT=8002; KEEP_PORT=8001 ;;
  *) echo "--instance must be 1 or 2" >&2; exit 2 ;;
esac
SERVICE="api-$INSTANCE"

for tool in curl; do
  command -v "$tool" >/dev/null 2>&1 || { echo "needs $tool" >&2; exit 2; }
done

# Pick the mode: compose if the compose service is running, otherwise host processes.
if [ -z "$MODE" ]; then
  if command -v docker >/dev/null 2>&1 \
     && [ -n "$(docker compose -f "$COMPOSE_FILE" ps -q "$SERVICE" 2>/dev/null)" ]; then
    MODE=compose
  else
    MODE=host
  fi
fi
case "$MODE" in compose|host) ;; *) echo "--mode must be compose or host" >&2; exit 2 ;; esac

TMP="$(mktemp -d "${TMPDIR:-/tmp}/r17.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

ts() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) ($(TZ=Asia/Dhaka date +%H:%M:%S) BST)"; }
line() { printf '%s\n' "------------------------------------------------------------------"; }

# http GET|POST URL [JSON]  ->  prints "STATUS served_by=... [via=...] time=...s"; body in $TMP/body
# served_by: the backend's X-Served-By (instance name). via: nginx's X-Upstream (addresses tried).
http() {
  local method="$1" url="$2" data="${3:-}" out
  : > "$TMP/headers"; : > "$TMP/body"   # never report a previous response's headers
  if [ -n "$data" ]; then
    out="$(curl -s -m 10 -X "$method" -H 'Content-Type: application/json' --data "$data" \
      -D "$TMP/headers" -o "$TMP/body" -w '%{http_code} %{time_total}' "$url" 2>/dev/null)"
  else
    out="$(curl -s -m 10 -X "$method" -D "$TMP/headers" -o "$TMP/body" \
      -w '%{http_code} %{time_total}' "$url" 2>/dev/null)"
  fi
  [ -n "$out" ] || out="000 0"
  local code="${out%% *}" secs="${out##* }" served via
  served="$(grep -i '^x-served-by:' "$TMP/headers" 2>/dev/null | head -1 | cut -d' ' -f2- | tr -d '\r')"
  via="$(grep -i '^x-upstream:' "$TMP/headers" 2>/dev/null | head -1 | cut -d' ' -f2- | tr -d '\r')"
  echo "$code served_by=${served:-n/a}${via:+ via=$via} time=${secs}s"
}

status_of() { echo "${1%% *}"; }

show_body() { head -c 400 "$TMP/body" 2>/dev/null; echo; }

line
echo "R17 kill test   started $(ts)"
echo "commit $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)   mode=$MODE   kill=$SERVICE (:$KILL_PORT)   keep=:$KEEP_PORT"
echo "balancer $LB_URL   probe $PROBE_PATH x $PROBES"
line

echo "[1] before the kill"
echo "    balancer  /healthz          $(http GET "$LB_URL/healthz")"
echo "    :$KILL_PORT /api/healthz      $(http GET "http://localhost:$KILL_PORT/api/healthz")"
echo "    :$KEEP_PORT /api/healthz      $(http GET "http://localhost:$KEEP_PORT/api/healthz")"
echo "    :$KEEP_PORT /api/readyz       $(http GET "http://localhost:$KEEP_PORT/api/readyz")"
echo -n "    body: "; show_body

REPLAY=0
if [ -n "${INCIDENT_ID:-}" ] && [ -n "${PLAN_ID:-}" ] && [ -n "${ACTION_ID:-}" ]; then
  REPLAY=1
  KEY="${IDEMPOTENCY_KEY:-r17-$(date -u +%Y%m%d%H%M%S)}"
  ACTION_URL="$LB_URL/api/incidents/$INCIDENT_ID/actions"
  PAYLOAD="{\"plan_id\":\"$PLAN_ID\",\"action_id\":\"$ACTION_ID\",\"idempotency_key\":\"$KEY\",\"actor\":\"$ACTOR\"}"
  echo
  echo "[2] first action submission through the balancer   $(ts)"
  echo "    POST $ACTION_URL  key=$KEY"
  echo "    -> $(http POST "$ACTION_URL" "$PAYLOAD")"
  echo -n "    body: "; show_body
  sleep 2   # give the worker a moment to dispatch the outbox row
fi

echo
echo "[3] killing $SERVICE   $(ts)"
if [ "$MODE" = compose ]; then
  docker compose -f "$COMPOSE_FILE" kill -s SIGKILL "$SERVICE" 2>&1 | sed 's/^/    /'
else
  PIDS="$(lsof -nP -iTCP:"$KILL_PORT" -sTCP:LISTEN -t 2>/dev/null | sort -u | tr '\n' ' ')"
  if [ -z "$PIDS" ]; then
    echo "    nothing is listening on :$KILL_PORT; start the instances first" >&2
    exit 1
  fi
  # A published container port is held by Docker itself: killing that process takes Docker down.
  for pid in $PIDS; do
    if ps -o command= -p "$pid" 2>/dev/null | grep -qiE 'docker|vpnkit|containerd|colima|podman'; then
      echo "    :$KILL_PORT is held by Docker, not by a host uvicorn; refusing to kill it." >&2
      echo "    use --mode compose (set COMPOSE_PROJECT_NAME if the stack runs under another name)" >&2
      exit 1
    fi
  done
  ps -o pid=,command= -p $(echo "$PIDS" | tr ' ' ',' | sed 's/,$//') 2>/dev/null | sed 's/^/    killing /'
  # shellcheck disable=SC2086
  kill -9 $PIDS
fi
KILLED_AT="$(ts)"
sleep 1
echo "    :$KILL_PORT /api/healthz now  $(http GET "http://localhost:$KILL_PORT/api/healthz")   (expect 000 = refused)"

echo
echo "[4] probing the balancer $PROBES times   $(ts)"
ok=0; fail=0; i=1
while [ "$i" -le "$PROBES" ]; do
  r="$(http GET "$LB_URL$PROBE_PATH")"
  code="$(status_of "$r")"
  case "$code" in 2*) ok=$((ok + 1)) ;; *) fail=$((fail + 1)) ;; esac
  printf '    %2d  %s\n' "$i" "$r"
  i=$((i + 1))
  sleep 0.5
done
echo "    result: $ok ok, $fail failed out of $PROBES   (expect 0 failed)"

if [ "$REPLAY" = 1 ]; then
  echo
  echo "[5] replaying the same action (same key) after the kill   $(ts)"
  echo "    -> $(http POST "$ACTION_URL" "$PAYLOAD")   (expect 200 and the original result)"
  echo -n "    body: "; show_body
  sleep 1
  # The action events may sit in the incident's stream or in the action's own stream.
  for entity in "$INCIDENT_ID" "$ACTION_ID"; do
    http GET "$LB_URL/api/history/$entity" >/dev/null
    executed="$(grep -o 'action_executed' "$TMP/body" 2>/dev/null | wc -l | tr -d ' ')"
    replayed="$(grep -o 'action_replayed' "$TMP/body" 2>/dev/null | wc -l | tr -d ' ')"
    [ "$executed" != 0 ] && break
  done
  echo "    history of $entity: action_executed=$executed action_replayed=$replayed   (expect 1 and 1)"
fi

if [ "$RESTORE" = 1 ]; then
  echo
  echo "[6] restoring $SERVICE   $(ts)"
  if [ "$MODE" = compose ]; then
    docker compose -f "$COMPOSE_FILE" start "$SERVICE" 2>&1 | sed 's/^/    /'
    n=0
    until [ "$(status_of "$(http GET "http://localhost:$KILL_PORT/api/healthz")")" = 200 ] || [ "$n" -ge 30 ]; do
      sleep 1; n=$((n + 1))
    done
    echo "    :$KILL_PORT /api/healthz      $(http GET "http://localhost:$KILL_PORT/api/healthz")"
    echo "    waiting 11 s for nginx's fail_timeout to expire, then probing again"
    sleep 11
    for i in 1 2 3 4; do echo "    $(http GET "$LB_URL$PROBE_PATH")"; done
    echo "    (expect both api-1 and api-2 in served_by again)"
  else
    echo "    host mode: restart it yourself, e.g."
    echo "    (cd backend && uvicorn app.main:app --port $KILL_PORT)"
  fi
fi

line
echo "Summary for docs/EVIDENCE.md (R17, label: measured)"
echo "  commit:     $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
echo "  mode:       $MODE (nginx 1.27.2, passive checks max_fails=1 fail_timeout=10s)"
echo "  killed:     $SERVICE at $KILLED_AT"
echo "  probes:     $ok ok, $fail failed of $PROBES via $LB_URL$PROBE_PATH"
if [ "$REPLAY" = 1 ]; then
  echo "  replay:     key $KEY, history action_executed=$executed action_replayed=$replayed"
fi
echo "  finished:   $(ts)"
line
[ "$fail" -eq 0 ]

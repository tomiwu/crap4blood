#!/usr/bin/env bash
# Start the Sandcastle loop of crap4blood once. Safe to call many times at the same moment.
# Paths (blueprint A4.2):
#   pid     /workspace/crap4blood-state/crap4blood-loop.pid
#   lock    /workspace/crap4blood-state/crap4blood-loop.lock
#   status  /workspace/crap4blood-state/crap4blood-loop.status.json
#   log     /workspace/crap4blood-state/crap4blood-loop.log
#   webhook /workspace/crap4blood-state/webhook.env (host only, outside .sandcastle/.env)
# Podman store: /workspace/crap4blood-podman
set -euo pipefail
# Never inherit a token from the parent shell. The box GH_TOKEN is invalid.
unset GH_TOKEN GITHUB_TOKEN GH_PAT_CRAP4BLOOD LOOP_WEBHOOK_URL LOOP_WEBHOOK_KEY
NAME=crap4blood
DIR="$(cd "$(dirname "$0")/.." && pwd)"
STATE="/workspace/${NAME}-state"
PODMAN_ROOT="/workspace/${NAME}-podman"
IMAGE="localhost/sandcastle:${NAME}"
mkdir -p "$STATE"
exec 9>"$STATE/${NAME}-loop.lock"
flock -n 9 || { echo "locked: another start is in progress"; exit 0; }
PIDFILE="$STATE/${NAME}-loop.pid"
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "running: pid $(cat "$PIDFILE")"; exit 0
fi
if pgrep -f "${DIR}/.sandcastle/node_modules/.bin/tsx .sandcastle/main.mts" >/dev/null; then
  echo "running: a loop process exists without a pid file"; exit 0
fi

cd "$DIR"

# Own podman wrapper: every host podman call uses cgroupfs and the file events backend.
PODMAN_BIN="$PODMAN_ROOT/bin"
mkdir -p "$PODMAN_BIN"
cat > "$PODMAN_BIN/podman" <<'WRAP'
#!/usr/bin/env bash
exec /usr/bin/podman --cgroup-manager=cgroupfs --events-backend=file "$@"
WRAP
chmod 755 "$PODMAN_BIN/podman"
export PATH="$PODMAN_BIN:$PATH"

# shellcheck disable=SC1091
source scripts/podman-env.sh
command -v podman >/dev/null || { echo "podman is missing" >&2; exit 1; }
podman info >/dev/null 2>&1 || { echo "podman info failed" >&2; exit 1; }

image_runnable() {
  podman image exists "$IMAGE" &&
    podman run --rm --userns=keep-id --entrypoint sh "$IMAGE" -c 'command -v claude && command -v gh && command -v node && command -v blood && command -v clang && command -v bloodwork && command -v python3' >/dev/null 2>&1
}
if ! image_runnable; then
  echo "image missing or not runnable: building $IMAGE"
  bash scripts/build-image.sh
  image_runnable || { echo "image still not runnable: $IMAGE" >&2; exit 1; }
fi

unset GH_TOKEN GITHUB_TOKEN
[ -f .sandcastle/.env ] || { echo ".sandcastle/.env is missing" >&2; exit 1; }
if grep -qE '^[[:space:]]*(export[[:space:]]+)?LOOP_WEBHOOK_(URL|KEY)=' .sandcastle/.env; then
  echo "LOOP_WEBHOOK_* must not be in .sandcastle/.env (it would enter containers)" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1091
source .sandcastle/.env
set +a
if grep -qE '^[[:space:]]*(export[[:space:]]+)?GH_PAT_CRAP4BLOOD=' .sandcastle/.env; then
  export GH_TOKEN="${GH_PAT_CRAP4BLOOD:-}"
fi
unset GH_PAT_CRAP4BLOOD

WEBHOOK_ENV="$STATE/webhook.env"
if [ -f "$WEBHOOK_ENV" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$WEBHOOK_ENV"
  set +a
else
  echo "warning: $WEBHOOK_ENV is missing. Loop event POSTs are skipped." >&2
fi
[ -n "${GH_TOKEN:-}" ] || { echo "GH_PAT_CRAP4BLOOD (project PAT) is missing in .sandcastle/.env" >&2; exit 1; }
[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ] || { echo "CLAUDE_CODE_OAUTH_TOKEN is missing in .sandcastle/.env" >&2; exit 1; }
case "${CURSOR_API_KEY:-}" in
  xai-*) echo "CURSOR_API_KEY is an xAI key. Store a Cursor key." >&2; exit 1 ;;
esac

export PROJECT="$NAME"
export SANDCASTLE_IMAGE="$IMAGE"
export STATUS_FILE="$STATE/${NAME}-loop.status.json"
export AUTO_MERGE="${AUTO_MERGE:-1}"
export IDLE_POLL_MINUTES="${IDLE_POLL_MINUTES:-5}"
export MAX_ITERATIONS="${MAX_ITERATIONS:-40}"
export LOOP_WORKERS="${LOOP_WORKERS:-1}"
if [ "${LOOP_WORKERS}" != "1" ]; then
  echo "LOOP_WORKERS must be 1 unless a dated owner rule says otherwise" >&2
  exit 1
fi
# Blueprint v0.4: Claude Code is primary. Cursor CLI fallback chain on a Claude limit.
export AGENT_PRIMARY=claude
export CURSOR_FALLBACK=1
# Owner rule 2027-01-01 17:06: Claude Opus 5.6 writes the code for the simplification pass.
export CLAUDE_MODEL="${CLAUDE_MODEL:-claude-opus-5-6}"
export REVIEW_MODEL="${REVIEW_MODEL:-claude-opus-5-5}"
export CURSOR_MODELS="${CURSOR_MODELS:-gemini-4-hydrogen-medium,gpt-6-luna-medium,claude-haiku-5-5-medium,gemini-4-neon-medium,gpt-6.1-sol-medium,claude-sonnet-5-5-high,claude-opus-5-5-medium}"
export CURSOR_REVIEW_MODEL="${CURSOR_REVIEW_MODEL:-gpt-6-luna-medium}"
# Owner rule 2027-01-01: Claude writes the code. The Cursor CLI checks the style and reviews it.
export REVIEW_AGENT="${REVIEW_AGENT:-cursor}"
export REVIEW_CURSOR_MODELS="${REVIEW_CURSOR_MODELS:-grok-5-high,grok-4.7-high,gpt-6-luna-medium}"
case "$REVIEW_AGENT" in
  cursor)
    [ -n "${CURSOR_API_KEY:-}" ] || { echo "REVIEW_AGENT=cursor needs CURSOR_API_KEY in .sandcastle/.env. Add the key and start the loop again." >&2; exit 1; }
    ;;
  claude) ;;
  *) echo "REVIEW_AGENT must be claude or cursor" >&2; exit 1 ;;
esac

[ -x .sandcastle/node_modules/.bin/tsx ] || (cd .sandcastle && npm ci --no-audit --no-fund)

# git reads the PAT from the environment. The token is never written to disk by this helper.
git config --local credential.helper '!f() { echo username=x-access-token; echo "password=$GH_TOKEN"; }; f'

LOG="$STATE/${NAME}-loop.log"
echo "=== start $(date -Is) ===" >>"$LOG"
python3 - "$STATUS_FILE" <<'PY'
import json, pathlib, sys, time
path = pathlib.Path(sys.argv[1])
now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
path.write_text(json.dumps({
  "phase": "starting",
  "issue": None,
  "startedAt": now,
  "lastOutputAt": now,
  "last_progress_at": now,
}, indent=2) + "\n")
PY

# Redact all output before it reaches the log. The pid file holds the supervisor process group.
setsid nohup bash -c 'cd "$1" && set -o pipefail && "$1/.sandcastle/node_modules/.bin/tsx" .sandcastle/main.mts 2>&1 | "$1/.sandcastle/node_modules/.bin/tsx" .sandcastle/redact-stream.mts >>"$2"' _ "$DIR" "$LOG" 9>&- &
echo $! >"$PIDFILE"
sleep 5
if ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "loop process died; see $LOG" >&2
  exit 1
fi
echo "started: pid $(cat "$PIDFILE") log $LOG status $STATUS_FILE image $IMAGE"

#!/usr/bin/env bash
#
# scripts/loop.sh — recurring /loop executor for StatsClaw-Codex
#
# Runs the loop skill's inner prompt from the caller's working directory.
#
# Usage:
#   scripts/loop.sh <interval> <inner-prompt>
#
# Interval grammar (same as upstream /loop skill):
#   5m, 30m, 1h, 1h30m, 2d
#
# Example:
#   scripts/loop.sh 30m "patrol fect issues on cfe"
#
# Each iteration invokes:
#   codex exec --profile statsclaw-leader-v2 --cd <dir> ... -
#
# Iterations continue until the script is killed (Ctrl-C, SIGTERM) or the
# inner command emits an explicit STOP marker on stdout. A failed Codex run
# stops the loop and returns the child exit status.

set -euo pipefail

usage() { printf 'usage: %s <interval> <inner-prompt>\n' "$0"; }
if [[ "${1:-}" == -h || "${1:-}" == --help ]]; then
  usage
  exit 0
fi
[[ $# -eq 2 && -n "$1" && -n "$2" ]] || { usage >&2; exit 2; }
INTERVAL="$1"
INNER="$2"

parse_seconds() {
  local s="$1" total=0 n unit
  while [[ -n "$s" ]]; do
    if [[ ! "$s" =~ ^([0-9]{1,6})([dhms])(.*)$ ]]; then
      printf 'bad interval: %s\n' "$1" >&2
      return 2
    fi
    n=$((10#${BASH_REMATCH[1]}))
    unit="${BASH_REMATCH[2]}"
    s="${BASH_REMATCH[3]}"
    case "$unit" in
      d) total=$((total + n*86400));;
      h) total=$((total + n*3600));;
      m) total=$((total + n*60));;
      s) total=$((total + n));;
    esac
  done
  echo "$total"
}

SECS="$(parse_seconds "$INTERVAL")"
[[ $SECS -ge 60 ]] || { echo "interval must be >= 60s" >&2; exit 2; }

SCRIPT_DIR="$(cd -- "$(dirname "$0")" && pwd -P)"
# shellcheck source=scripts/codex-runtime.sh
source "$SCRIPT_DIR/codex-runtime.sh"
LOOP_PROFILE="statsclaw-leader-v2"
codex_prepare_profile "$LOOP_PROFILE"
LOOP_CWD="$(codex_native_path "$(pwd -P)")"

echo "loop: interval=${INTERVAL} (${SECS}s) inner='${INNER}'"
trap 'echo "loop: stopped"; exit 0' INT TERM

while :; do
  TS="$(date -u +%FT%TZ)"
  echo "loop: tick @ ${TS}"
  if OUTPUT=$(codex exec --profile "$LOOP_PROFILE" --cd "$LOOP_CWD" \
      --sandbox workspace-write --config 'approval_policy="never"' - <<< "$INNER"); then
    printf '%s\n' "$OUTPUT"
    if grep -qx 'LOOP:STOP' <<< "$OUTPUT"; then
      echo "loop: inner emitted STOP marker — exiting"
      exit 0
    fi
  else
    EC=$?
    [[ -z "$OUTPUT" ]] || printf '%s\n' "$OUTPUT"
    printf 'loop: codex exec failed (exit %s)\n' "$EC" >&2
    exit "$EC"
  fi
  echo "loop: sleeping ${SECS}s"
  sleep "$SECS"
done

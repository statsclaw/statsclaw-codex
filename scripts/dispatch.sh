#!/usr/bin/env bash
#
# scripts/dispatch.sh — StatsClaw-Codex sub-agent dispatch wrapper
#
# Wraps `codex exec` to invoke a specialist teammate from the leader's main
# session. Handles frontmatter parsing, worktree isolation for writer teammates,
# and merge-back on success.
#
# Usage:
#   scripts/dispatch.sh <role> <run-dir> [--worktree] [--task "<task prompt>"] \
#                       [--target-repo <path>] [--profile <codex-profile>]
#                       [--model <model>]
#
# Example:
#   scripts/dispatch.sh builder \
#       "$STATSCLAW_CODEX_DATA/workspace/fect/runs/REQ-0042" \
#       --worktree \
#       --target-repo "$STATSCLAW_CODEX_DATA/fect" \
#       --task "Implement spec.md into R/ivreg.R and tests/testthat/test-ivreg.R"
#
# Environment:
#   STATSCLAW_CODEX_ROOT — framework root (set by install.sh)
#   STATSCLAW_CODEX_DATA — runtime data dir (default: ~/.codex/data/statsclaw)
#
# Exit codes:
#   0  success (teammate completed, artifacts written, worktree merged)
#   2  bad arguments
#   3  missing agent definition
#   4  Codex preflight, non-worktree execution, or reviewer output failed
#   5  worktree setup, validation, commit, or integration failed
#   A failed Codex worktree session returns the child's exit code unchanged.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname "$0")" && pwd -P)"
# shellcheck source=scripts/codex-runtime.sh
source "$SCRIPT_DIR/codex-runtime.sh"
ROOT="$(cd -- "${STATSCLAW_CODEX_ROOT:-$SCRIPT_DIR/..}" && pwd -P)"
DATA="${STATSCLAW_CODEX_DATA:-$HOME/.codex/data/statsclaw}"

ROLE=""
RUN_DIR=""
USE_WORKTREE=0
TASK=""
TARGET_REPO=""
PROFILE_OVERRIDE=""
MODEL_OVERRIDE=""

die() { echo "dispatch: $*" >&2; exit "${2:-2}"; }

usage() {
  sed -n '2,27p' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-2}"
}

# Positional: role, run-dir
[[ "${1:-}" == -h || "${1:-}" == --help ]] && usage 0
[[ $# -lt 2 ]] && usage
ROLE="$1"; shift
RUN_DIR="$1"; shift

while [[ $# -gt 0 ]]; do
  case "$1" in
    --task|--target-repo|--profile|--model)
      [[ $# -ge 2 && -n "$2" ]] || die "$1 requires a value"
      case "$2" in
        --task|--target-repo|--profile|--model|--worktree|--help) die "$1 requires a value" ;;
      esac
      ;;
  esac
  case "$1" in
    --worktree)    USE_WORKTREE=1; shift ;;
    --task)        TASK="$2"; shift 2 ;;
    --target-repo) TARGET_REPO="$2"; shift 2 ;;
    --profile)     PROFILE_OVERRIDE="$2"; shift 2 ;;
    --model)       MODEL_OVERRIDE="$2"; shift 2 ;;
    -h|--help)     usage 0 ;;
    *)             die "unknown argument: $1" 2 ;;
  esac
done

AGENT_FILE="$ROOT/agents/${ROLE}.md"
case "$ROLE" in
  leader|planner|builder|tester|simulator|scriber|reviewer|distiller|shipper) ;;
  *) die "unknown agent role: $ROLE" 3 ;;
esac
[[ -f "$AGENT_FILE" ]] || die "agent definition not found: $AGENT_FILE" 3
[[ -d "$RUN_DIR" ]]    || die "run directory does not exist: $RUN_DIR" 2
RUN_DIR="$(cd -- "$RUN_DIR" && pwd -P)"
if [[ -n "$TARGET_REPO" ]]; then
  TARGET_REPO="$(cd -- "$TARGET_REPO" && pwd -P)" || die 'target directory does not exist'
fi

# --- Read launcher settings from frontmatter -------------------------------
get_front() {
  awk -v k="$1:" '{sub(/\r$/, "")} /^---$/{n++; next} n==1 && $0 ~ "^"k{sub("^"k" *","",$0); print; exit}' "$AGENT_FILE"
}
FRONT_PROFILE="$(get_front profile)"
FRONT_ISOLATION="$(get_front isolation)"

CODEX_PROFILE="${PROFILE_OVERRIDE:-${FRONT_PROFILE:-statsclaw-$ROLE-v2}}"

if [[ "$FRONT_ISOLATION" == "worktree" ]] && [[ $USE_WORKTREE -eq 0 ]]; then
  # Frontmatter says worktree but caller forgot — infer it.
  USE_WORKTREE=1
fi

# --- Worktree setup --------------------------------------------------------
WORKTREE_PATH=""
DISPATCH_LOG=""
MERGE_LOCK=""

worktree_message() {
  printf 'dispatch: %s\n' "$1" >&2
  if ! printf 'dispatch: %s\n' "$1" >> "$DISPATCH_LOG"; then
    printf 'dispatch: cannot append to log %s\n' "$DISPATCH_LOG" >&2
  fi
}

worktree_exit() {
  local status=$?
  if [[ -n "$MERGE_LOCK" ]] && ! rmdir -- "$MERGE_LOCK"; then
    worktree_message "could not release integration lock: $MERGE_LOCK"
  fi
  if (( status != 0 )); then
    worktree_message "worktree dispatch failed (exit $status); inspect $WORKTREE_PATH, branch $BRANCH, and log $DISPATCH_LOG"
  fi
  return "$status"
}

run_logged() {
  local -a statuses
  if "$@" 2>&1 | tee -a -- "$DISPATCH_LOG"; then
    return 0
  else
    statuses=("${PIPESTATUS[@]}")
    if (( statuses[0] != 0 )); then return "${statuses[0]}"; fi
    worktree_message 'could not record command output'
    return 5
  fi
}

worktree_fail() { worktree_message "$1"; exit "${2:-5}"; }

if [[ $USE_WORKTREE -eq 1 ]]; then
  [[ "$ROLE" != reviewer ]] || die 'reviewer cannot use a writer worktree' 2
  [[ -n "$TARGET_REPO" ]] || die "--worktree requires --target-repo <path>" 2
  [[ -d "$TARGET_REPO/.git" ]] || die "target-repo is not a git repo: $TARGET_REPO" 2
fi
codex_prepare_profile "$CODEX_PROFILE" || die "cannot use Codex profile '$CODEX_PROFILE'" 4

if [[ $USE_WORKTREE -eq 1 ]]; then
  mkdir -p "$DATA/worktrees"
  REQUEST_ID="$(basename "$RUN_DIR")"
  WORKTREE_PATH="$DATA/worktrees/${ROLE}-${REQUEST_ID}"
  BRANCH="statsclaw/${ROLE}/${REQUEST_ID}"
  DISPATCH_LOG="$(mktemp "$RUN_DIR/.dispatch-$ROLE.XXXXXX")" || die 'cannot create worktree log' 5
  trap worktree_exit EXIT
  ORIGINAL_REF="$(git -C "$TARGET_REPO" symbolic-ref -q HEAD)" || worktree_fail 'target needs a checked-out branch'
  START_COMMIT="$(git -C "$TARGET_REPO" rev-parse --verify "$ORIGINAL_REF^{commit}")" || worktree_fail 'target branch needs an initial commit'
  COMMON_DIR="$(git -C "$TARGET_REPO" rev-parse --path-format=absolute --git-common-dir)" || worktree_fail 'cannot resolve common Git directory'
  [[ ! -e "$WORKTREE_PATH" && ! -L "$WORKTREE_PATH" ]] || worktree_fail 'existing worktree retained; recover it or choose a new run ID'
  run_logged git -C "$TARGET_REPO" worktree add -b "$BRANCH" "$WORKTREE_PATH" "$START_COMMIT" >&2 \
    || worktree_fail 'cannot create worktree with a new branch'
  WORK_CWD="$WORKTREE_PATH"
else
  WORK_CWD="${TARGET_REPO:-$PWD}"
fi

# Use native absolute paths both in CLI arguments and in the teammate prompt.
NATIVE_ROOT="$(codex_native_path "$ROOT")"
NATIVE_DATA="$(codex_native_path "$DATA")"
NATIVE_AGENT="$(codex_native_path "$AGENT_FILE")"
NATIVE_RUN="$(codex_native_path "$RUN_DIR")"
NATIVE_CWD="$(codex_native_path "$WORK_CWD")"
RUN_ARGS=(--profile "$CODEX_PROFILE" --cd "$NATIVE_CWD" --config 'approval_policy="never"')
if [[ -n "$MODEL_OVERRIDE" ]]; then
  RUN_ARGS+=(--model "$MODEL_OVERRIDE")
fi

OUTPUT_REQUIREMENT="Write your artifact to ${NATIVE_RUN}/<role-artifact>.md per your agent definition."
MAILBOX_REQUIREMENT='Append to mailbox.md if you encounter blockers or interface changes.'
if [[ "$ROLE" == reviewer ]]; then
  RUN_ARGS+=(--sandbox read-only)
  REVIEW_FILE="$(mktemp "$RUN_DIR/.review.XXXXXX")" || die 'cannot stage reviewer output' 4
  trap 'rm -f -- "$REVIEW_FILE"' EXIT
  RUN_ARGS+=(--output-last-message "$(codex_native_path "$REVIEW_FILE")")
  OUTPUT_REQUIREMENT='Return the full review.md content as your final Markdown message. The dispatcher saves it after success.'
  MAILBOX_REQUIREMENT='Record blockers and routing in your final review. This reviewer session cannot write files.'
else
  RUN_ARGS+=(--add-dir "$NATIVE_RUN")
  if [[ $USE_WORKTREE -eq 1 ]] && command -v cygpath >/dev/null 2>&1; then
    # The legacy workspace-write preset protects the gitdir linked from .git.
    # Extend the same sandbox for this invocation, retaining its other protections.
    GIT_DIR="$(git -C "$WORKTREE_PATH" rev-parse --absolute-git-dir)" || worktree_fail 'cannot resolve worktree Git directory'
    COMMON_DIR="$(codex_native_path "$COMMON_DIR")" || worktree_fail 'cannot normalize common Git directory'
    GIT_DIR="$(codex_native_path "$GIT_DIR")" || worktree_fail 'cannot normalize worktree Git directory'
    [[ "$GIT_DIR" == "$COMMON_DIR"/worktrees/* && -d "$GIT_DIR" ]] \
      || worktree_fail 'unexpected worktree Git directory'
    GIT_WRITES=""
    for path in "$GIT_DIR" "$COMMON_DIR/objects" \
        "$COMMON_DIR/refs/heads/statsclaw/$ROLE" "$COMMON_DIR/logs/refs/heads/statsclaw/$ROLE"; do
      [[ -d "$path" ]] || worktree_fail "missing required Git directory: $path"
      GIT_WRITES+="\"$path\"=\"write\","
    done
    RUN_ARGS+=(--config 'default_permissions="statsclaw-worktree"'
      --config "permissions.statsclaw-worktree={extends=\":workspace\",filesystem={${GIT_WRITES%,}}}")
  else
    RUN_ARGS+=(--sandbox workspace-write)
  fi
fi

# --- Build teammate prompt -------------------------------------------------
PROMPT="$(cat <<EOF
You are the ${ROLE} teammate in a StatsClaw-Codex workflow.

Read your agent definition at ${NATIVE_AGENT} and follow its rules. Use the output transport specified below.

## Context
- StatsClaw-Codex framework root: ${NATIVE_ROOT}
- StatsClaw-Codex runtime data:   ${NATIVE_DATA}
- Target repo working directory:  ${NATIVE_CWD}
- Run directory:                  ${NATIVE_RUN}
- Codex profile:                  ${CODEX_PROFILE}
- Isolation:                      $([[ $USE_WORKTREE -eq 1 ]] && echo "worktree @ ${NATIVE_CWD}" || echo "target checkout")

## Your Task
${TASK:-See request.md, impact.md, and your agent definition for the task.}

## Required Inputs (read these first)
- ${NATIVE_RUN}/request.md
- ${NATIVE_RUN}/impact.md
- (role-specific artifacts as defined in ${NATIVE_AGENT})

## Required Output
${OUTPUT_REQUIREMENT}

## Key Rules
- Only modify files within your assigned write surface.
- Do NOT modify status.md — leader will update it.
- ${MAILBOX_REQUIREMENT}
$(if [[ $USE_WORKTREE -eq 1 ]]; then
cat <<EOF2
- **WORKTREE ISOLATION**: You are running inside a git worktree at ${NATIVE_CWD}.
  You MUST \`git add\` and \`git commit\` all your changes within this worktree
  BEFORE returning. Report staging or commit failures. The dispatcher retains
  failed worktrees and integrates commits into the target. Do NOT push or merge
  into the target yourself — commit locally in this worktree.
EOF2
fi)
EOF
)"

# --- Invoke Codex ----------------------------------------------------------
echo "dispatch: role=$ROLE profile=$CODEX_PROFILE isolation=$([[ $USE_WORKTREE -eq 1 ]] && echo worktree || echo none)" >&2

if [[ $USE_WORKTREE -eq 1 ]]; then
  worktree_message "worktree=$WORKTREE_PATH branch=$BRANCH base=$START_COMMIT log=$DISPATCH_LOG"
  run_logged codex exec "${RUN_ARGS[@]}" - <<< "$PROMPT" \
    || { EC=$?; worktree_fail "codex exec failed (exit $EC)" "$EC"; }
else
  codex exec "${RUN_ARGS[@]}" - <<< "$PROMPT" \
    || { EC=$?; die "codex exec failed (exit $EC)" 4; }
fi

if [[ "$ROLE" == reviewer ]]; then
  [[ -s "$REVIEW_FILE" ]] || die 'reviewer returned no review; existing review left in place' 4
  mv -f -- "$REVIEW_FILE" "$RUN_DIR/review.md" || die 'cannot save reviewer output' 4
fi

# --- Worktree merge-back ---------------------------------------------------
if [[ $USE_WORKTREE -eq 1 ]]; then
  [[ "$(git -C "$WORKTREE_PATH" symbolic-ref -q HEAD)" == "refs/heads/$BRANCH" ]] \
    || worktree_fail 'writer is no longer on its assigned branch'
  WRITER_COMMIT="$(git -C "$TARGET_REPO" rev-parse --verify "refs/heads/$BRANCH^{commit}")" \
    || worktree_fail 'cannot resolve the writer commit'
  [[ "$START_COMMIT" != "$WRITER_COMMIT" ]] \
    || worktree_fail 'teammate committed no new changes in worktree'
  git -C "$TARGET_REPO" merge-base --is-ancestor "$START_COMMIT" "$WRITER_COMMIT" \
    || worktree_fail 'writer commit does not descend from the dispatch base'
  start_tree="$(git -C "$TARGET_REPO" rev-parse --verify "$START_COMMIT^{tree}")" \
    || worktree_fail 'cannot resolve dispatch base tree'
  writer_tree="$(git -C "$TARGET_REPO" rev-parse --verify "$WRITER_COMMIT^{tree}")" \
    || worktree_fail 'cannot resolve writer tree'
  [[ "$start_tree" != "$writer_tree" ]] || worktree_fail 'writer commits contain no net file changes'
  pending="$(git --no-optional-locks -C "$WORKTREE_PATH" status --porcelain --untracked-files=all)" \
    || worktree_fail 'cannot inspect worktree changes'
  [[ -z "$pending" ]] || worktree_fail 'worktree has uncommitted changes'

  # Parallel writers can share a base. Serialize merge-back into the target.
  lock_path="$COMMON_DIR/statsclaw-merge.lock"
  for ((attempt = 0; attempt < 30; attempt++)); do
    if mkdir -- "$lock_path" 2>/dev/null; then
      MERGE_LOCK="$lock_path"
      break
    fi
    if [[ ! -d "$lock_path" ]]; then worktree_fail "cannot create integration lock: $lock_path"; fi
    sleep 1
  done
  [[ -n "$MERGE_LOCK" ]] || worktree_fail "integration lock unavailable: $lock_path"
  [[ "$(git -C "$TARGET_REPO" symbolic-ref -q HEAD)" == "$ORIGINAL_REF" ]] \
    || worktree_fail 'target branch changed during dispatch'
  git -C "$TARGET_REPO" merge-base --is-ancestor "$START_COMMIT" HEAD \
    || worktree_fail 'target branch no longer descends from the dispatch base'
  for state in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-apply rebase-merge sequencer; do
    state_path="$(git -C "$TARGET_REPO" rev-parse --path-format=absolute --git-path "$state")" \
      || worktree_fail 'cannot inspect target Git operation state'
    [[ ! -e "$state_path" ]] || worktree_fail "target already has a Git operation in progress: $state"
  done
  pending="$(git --no-optional-locks -C "$TARGET_REPO" status --porcelain --untracked-files=all)" \
    || worktree_fail 'cannot inspect target changes'
  [[ -z "$pending" ]] || worktree_fail 'target has uncommitted changes'

  if ! run_logged git -C "$TARGET_REPO" merge --ff --no-edit --no-autostash --no-overwrite-ignore "$WRITER_COMMIT"; then
    if git -C "$TARGET_REPO" rev-parse -q --verify MERGE_HEAD >/dev/null; then
      run_logged git -C "$TARGET_REPO" merge --abort \
        || worktree_message 'could not abort failed merge; inspect the target before continuing'
    fi
    worktree_fail 'merge-back failed'
  fi
  git -C "$TARGET_REPO" merge-base --is-ancestor "$WRITER_COMMIT" HEAD \
    || worktree_fail 'merge-back did not integrate the writer commit'
  worktree_message "integrated $WRITER_COMMIT into $ORIGINAL_REF"

  # Git can remove ignored files from a clean worktree. Keep those too.
  if ! pending="$(git --no-optional-locks -C "$WORKTREE_PATH" status --porcelain --untracked-files=all --ignored=matching)" \
      || [[ -n "$pending" ]]; then
    worktree_message 'cleanup skipped because worktree contents could not be verified clean'
  elif ! run_logged git -C "$TARGET_REPO" worktree remove "$WORKTREE_PATH"; then
    worktree_message 'cleanup failed while removing the worktree; integration succeeded'
  elif ! run_logged git -C "$TARGET_REPO" branch -d "$BRANCH"; then
    worktree_message 'cleanup failed while deleting the merged branch; integration succeeded'
  fi
fi

exit 0

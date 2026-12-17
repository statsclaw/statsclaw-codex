#!/usr/bin/env bash

# Shared setup for the non-interactive launchers. These helpers never create or
# edit files in CODEX_HOME.

codex_native_path() {
  if command -v cygpath >/dev/null 2>&1; then
    cygpath -am -- "$1"
  else
    case "$1" in
      /*) printf '%s\n' "$1" ;;
      *)  printf '%s/%s\n' "$PWD" "$1" ;;
    esac
  fi
}

codex_prepare_profile() {
  local profile="$1" home_dir="${CODEX_HOME:-}"
  case "$profile" in
    ''|*[!a-zA-Z0-9_-]*)
      printf 'Invalid Codex profile name: %s\n' "$profile" >&2
      return 2
      ;;
  esac

  if ! command -v codex >/dev/null 2>&1; then
    printf 'codex executable not found on PATH\n' >&2
    return 127
  fi

  if [[ -z "$home_dir" ]]; then
    if command -v cygpath >/dev/null 2>&1 && [[ -n "${USERPROFILE:-}" ]]; then
      home_dir="$(cygpath -u -- "$USERPROFILE")" || return
      home_dir="$home_dir/.codex"
    else
      home_dir="$HOME/.codex"
    fi
  elif command -v cygpath >/dev/null 2>&1; then
    home_dir="$(cygpath -u -- "$home_dir")" || return
  fi

  if [[ ! -r "$home_dir/$profile.config.toml" || ! -f "$home_dir/$profile.config.toml" ]]; then
    printf 'Missing Codex profile: %s/%s.config.toml\n' "$home_dir" "$profile" >&2
    return 1
  fi

  CODEX_HOME="$(codex_native_path "$home_dir")" || return
  export CODEX_HOME
}

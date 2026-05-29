#!/usr/bin/env bash
# A4.T4 (AUD-038): shared overlay-args helper, sourced by every compose-
# driving script in scripts/.
#
# Before this helper, start.sh / stop.sh / emergency-restart.sh /
# restore.sh each carried their own inline:
#
#     shopt -s nullglob
#     for f in strategies.d/*.yml; do
#         COMPOSE_ARGS+=(-f "$f")
#     done
#     shopt -u nullglob
#
# A new overlay subdirectory, a glob-exclusion rule (e.g. `_TEMPLATE` files),
# or any logic change had to be applied four times. This file is the one
# source of truth.
#
# Usage:
#
#     # Source the helper from the script
#     SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
#     source "$SCRIPT_DIR/lib/_overlay_args.sh"
#
#     # Build compose args
#     COMPOSE_ARGS=(-f docker-compose.yml)
#     collect_overlay_args COMPOSE_ARGS
#
#     # If you need overlay basenames for logging
#     OVERLAYS=()
#     collect_overlay_names OVERLAYS
#
# Both helpers expect the caller's CWD to be the platform root (so
# `strategies.d/*.yml` resolves relative to the repo root). The four
# callers all `cd "$(dirname "$0")/.."` before invocation; preserve that
# pattern when adding a fifth.

# collect_overlay_args <array_var_name>
#
# Appends `-f <path>` pairs to the caller's named array for every
# strategies.d/*.yml file. Skips files matching `*.example`. Empty
# strategies.d/ adds nothing (no spurious -f patterns).
collect_overlay_args() {
    if [[ $# -ne 1 ]]; then
        echo "collect_overlay_args: expected 1 arg (array var name), got $#" >&2
        return 2
    fi
    local -n _ref="$1"
    shopt -s nullglob
    local f
    for f in strategies.d/*.yml; do
        # AUD-038: filter out *.example which preflight already excludes.
        # The .example suffix shouldn't actually match *.yml but is kept
        # defensive in case someone renames a template to *.yml.example.
        [[ "$f" == *.example ]] && continue
        _ref+=("-f" "$f")
    done
    shopt -u nullglob
}

# collect_overlay_names <array_var_name>
#
# Same glob + filter as collect_overlay_args, but appends just the
# basename of each overlay file to the caller's named array. Useful for
# operator-facing log lines like "Strategy overlays: s1.yml s2.yml ...".
collect_overlay_names() {
    if [[ $# -ne 1 ]]; then
        echo "collect_overlay_names: expected 1 arg (array var name), got $#" >&2
        return 2
    fi
    local -n _ref="$1"
    shopt -s nullglob
    local f
    for f in strategies.d/*.yml; do
        [[ "$f" == *.example ]] && continue
        _ref+=("$(basename "$f")")
    done
    shopt -u nullglob
}

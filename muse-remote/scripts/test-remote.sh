#!/usr/bin/env bash
# test-remote.sh — read-only checks for method 1 (Muse remote control).
#
# Run ON the notebook, inside the Hyprland session (or via SSH — the wrapper
# discovers the Hyprland environment itself):
#   ./test-remote.sh           # read-only checks only
#   ./test-remote.sh --live    # + a safe live write test: focus the CURRENT
#                              #   workspace (state does not change)
#
# Exit code is non-zero if any check fails.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WRAPPER="$SCRIPT_DIR/muse-hyprctl.sh"
LIVE=0
[[ "${1:-}" == "--live" ]] && LIVE=1

PASS=0
FAIL=0

check() {
    local name="$1"
    shift
    if "$@" >/dev/null 2>&1; then
        printf 'PASS: %s\n' "$name"
        PASS=$((PASS + 1))
    else
        printf 'FAIL: %s\n' "$name"
        FAIL=$((FAIL + 1))
    fi
}

check_json() {
    local name="$1"
    shift
    if "$@" 2>/dev/null | python3 -c "import json,sys; json.load(sys.stdin)" 2>/dev/null; then
        printf 'PASS: %s\n' "$name"
        PASS=$((PASS + 1))
    else
        printf 'FAIL: %s\n' "$name"
        FAIL=$((FAIL + 1))
    fi
}

printf 'BuiltinAI method-1 checks (read-only%s)\n' "$([[ "$LIVE" -eq 1 ]] && printf ' + live' || true)"
printf 'Wrapper: %s\n\n' "$WRAPPER"

check "wrapper is executable" test -x "$WRAPPER"
check "tailscale command present" command -v tailscale
check "tailscale has an IP" test -n "$(tailscale ip 2>/dev/null | head -n 1)"
check "sshd is active" systemctl is-active --quiet sshd
check "hyprctl command present" command -v hyprctl
check "Hyprland env discoverable" "$WRAPPER" env
check "hyprctl version answers" "$WRAPPER" version
check_json "hyprctl clients -j is valid JSON" "$WRAPPER" clients -j
check_json "hyprctl workspaces -j is valid JSON" "$WRAPPER" workspaces -j
check_json "hyprctl monitors -j is valid JSON" "$WRAPPER" monitors -j
check_json "hyprctl activeworkspace -j is valid JSON" "$WRAPPER" activeworkspace -j

if [[ "$LIVE" -eq 1 ]]; then
    # Safe live write test: focus the workspace that is already active.
    # The visible state does not change, but the full dispatch path
    # (Lua expression -> hyprctl -> "ok" check) is exercised.
    CURRENT_WS=$( "$WRAPPER" activeworkspace -j 2>/dev/null \
        | python3 -c "import json,sys; print(json.load(sys.stdin)['id'])" 2>/dev/null || true )
    if [[ -n "$CURRENT_WS" ]]; then
        check "live: focus current workspace $CURRENT_WS (dispatch ok)" \
            "$WRAPPER" focus-workspace "$CURRENT_WS"
    else
        printf 'FAIL: live: could not read current workspace id\n'
        FAIL=$((FAIL + 1))
    fi
fi

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[[ "$FAIL" -eq 0 ]]

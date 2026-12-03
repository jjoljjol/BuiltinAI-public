#!/usr/bin/env bash
# muse-hyprctl.sh — SSH wrapper for Hyprland control (BuiltinAI, method 1).
#
# Runs ON the notebook (via SSH from Muse, or locally). It discovers the
# running Hyprland session environment dynamically on every invocation and
# then runs only allowlisted hyprctl commands.
#
# Hyprland 0.56 note: `hyprctl dispatch` takes a LUA expression
# (hl.dsp.*). The old keyword syntax (`dispatch workspace 1`) fails with a
# Lua error — and hyprctl still exits 0 on that error. So every dispatch
# result is judged by its OUTPUT starting with "ok", never by exit code.
#
# Usage:
#   muse-hyprctl.sh env|version|clients|workspaces|monitors|activewindow|activeworkspace [-j]
#   muse-hyprctl.sh focus-workspace N
#   muse-hyprctl.sh focus-window 0xADDR | class:NAME
#   muse-hyprctl.sh move-window-workspace 0xADDR N
#   muse-hyprctl.sh move-window-monitor 0xADDR MONITOR
#   muse-hyprctl.sh close-window [0xADDR]
#   muse-hyprctl.sh fullscreen [0xADDR]
#   muse-hyprctl.sh exec APP            (APP must be on the allowlist)
#   muse-hyprctl.sh volume PCT          (0-100)
#   muse-hyprctl.sh brightness PCT      (5-100)
#   muse-hyprctl.sh wifi on|off
#
# No secrets in this file. HYPRLAND_INSTANCE_SIGNATURE is session-ephemeral
# and is discovered at runtime, never stored here.

set -uo pipefail

ALLOWED_APPS="firefox kitty code dolphin nautilus"

# ---------------------------------------------------------------------------
# Hyprland session discovery.
# Order: (1) current environment, (2) $XDG_RUNTIME_DIR/hyprland/<sig>/
# socket dir (the directory name IS the signature), (3) /proc environ of
# the Hyprland process, (4) `systemctl --user show-environment`.
# ---------------------------------------------------------------------------
discover_env() {
    if [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" && -n "${XDG_RUNTIME_DIR:-}" ]]; then
        return 0
    fi

    local rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

    # (2) Socket directory scan — newest socket wins.
    if [[ -d "$rt/hyprland" ]]; then
        local d newest="" newest_mtime=0 m
        for d in "$rt"/hyprland/*/; do
            [[ -S "$d/.hyprland.sock" ]] || continue
            m=$(stat -c %Y "$d/.hyprland.sock" 2>/dev/null || echo 0)
            if (( m > newest_mtime )); then
                newest_mtime=$m
                newest="$d"
            fi
        done
        if [[ -n "$newest" ]]; then
            export HYPRLAND_INSTANCE_SIGNATURE="$(basename "$newest")"
            export XDG_RUNTIME_DIR="$rt"
        fi
    fi

    # (3) /proc environ of the Hyprland process.
    if [[ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" || -z "${WAYLAND_DISPLAY:-}" ]]; then
        local env_file pid cmd pair k v
        for env_file in /proc/[0-9]*/environ; do
            pid="${env_file#/proc/}"
            pid="${pid%/environ}"
            cmd=$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)
            case "$cmd" in
                Hyprland*|*/Hyprland*) ;;
                *) continue ;;
            esac
            while IFS= read -r -d '' pair; do
                k="${pair%%=*}"
                v="${pair#*=}"
                case "$k" in
                    HYPRLAND_INSTANCE_SIGNATURE|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)
                        export "$k=$v"
                        ;;
                esac
            done < "$env_file" 2>/dev/null || true
            [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] && break
        done
    fi

    # (4) systemd user environment.
    if [[ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] && command -v systemctl >/dev/null 2>&1; then
        local k v
        while IFS='=' read -r k v; do
            case "$k" in
                HYPRLAND_INSTANCE_SIGNATURE|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)
                    export "$k=$v"
                    ;;
            esac
        done < <(systemctl --user show-environment 2>/dev/null || true)
    fi

    if [[ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
        echo "error: no running Hyprland session found (HYPRLAND_INSTANCE_SIGNATURE undiscoverable)" >&2
        return 1
    fi
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    return 0
}

# ---------------------------------------------------------------------------
# Validators — nothing unvalidated reaches a Lua expression.
# ---------------------------------------------------------------------------
is_address() { [[ "$1" =~ ^0x[0-9a-fA-F]+$ ]]; }
is_int()     { [[ "$1" =~ ^[0-9]+$ ]]; }
is_name()    { [[ "$1" =~ ^[A-Za-z0-9_.-]+$ ]]; }

is_allowed_app() {
    local app="$1" a
    [[ "$app" =~ ^[a-z0-9._-]+$ ]] || return 1
    for a in $ALLOWED_APPS; do
        [[ "$app" == "$a" ]] && return 0
    done
    return 1
}

# Window selector string for Lua: "address:0x…" or "class:NAME".
# Prints the selector, or fails.
window_selector() {
    local arg="$1"
    if is_address "$arg"; then
        printf 'address:%s' "$arg"
        return 0
    fi
    if [[ "$arg" == class:* ]]; then
        local cls="${arg#class:}"
        if is_name "$cls"; then
            printf 'class:%s' "$cls"
            return 0
        fi
    fi
    echo "error: invalid window selector: $arg (want 0xADDR or class:NAME)" >&2
    return 1
}

# ---------------------------------------------------------------------------
# hyprctl runners.
# ---------------------------------------------------------------------------
# Read query: success = exit 0 + non-empty output. JSON is validated by callers.
# The Hyprland environment is discovered here (lazily), AFTER the caller has
# validated its arguments — so bad input is rejected with the right error
# even when no Hyprland session exists, and volume/brightness/wifi do not
# need a Hyprland session at all.
query() {
    discover_env || return 1
    local out
    out=$(hyprctl "$@" 2>&1) || { printf 'error: hyprctl %s failed: %s\n' "$*" "$out" >&2; return 1; }
    [[ -n "$out" ]] || { echo "error: hyprctl $* returned empty output" >&2; return 1; }
    printf '%s\n' "$out"
    return 0
}

# Dispatch: success = output starts with "ok".
# hyprctl exits 0 even on Lua errors, so the exit code is NOT consulted.
dispatch_ok() {
    discover_env || return 1
    local expr="$1" out
    out=$(hyprctl dispatch "$expr" 2>&1 || true)
    if [[ "$out" == ok* ]]; then
        printf '%s\n' "$out"
        return 0
    fi
    printf 'error: dispatch failed: %s\n' "$out" >&2
    return 1
}

usage() {
    sed -n '2,25p' "$0"
    exit 2
}

main() {
    [[ $# -ge 1 ]] || usage
    local cmd="$1"
    shift

    # `env` only prints what discovery found; it runs no hyprctl command.
    if [[ "$cmd" == "env" ]]; then
        discover_env || exit 1
        printf 'HYPRLAND_INSTANCE_SIGNATURE=%s\n' "$HYPRLAND_INSTANCE_SIGNATURE"
        printf 'XDG_RUNTIME_DIR=%s\n' "$XDG_RUNTIME_DIR"
        printf 'WAYLAND_DISPLAY=%s\n' "${WAYLAND_DISPLAY:-}"
        exit 0
    fi

    # NOTE: no discover_env here. Argument validation in each branch runs
    # first; query()/dispatch_ok() discover the session lazily, only when a
    # Hyprland call is actually about to run.
    case "$cmd" in
        version|clients|workspaces|monitors|activewindow|activeworkspace)
            if [[ $# -eq 0 ]]; then
                query "$cmd"
            elif [[ $# -eq 1 && "$1" == "-j" ]]; then
                query "$cmd" -j
            else
                echo "error: $cmd takes only an optional -j flag" >&2
                exit 2
            fi
            ;;
        focus-workspace)
            [[ $# -eq 1 ]] && is_int "$1" && (( 10#$1 >= 1 && 10#$1 <= 99 )) \
                || { echo "error: focus-workspace needs a workspace number 1-99" >&2; exit 2; }
            dispatch_ok "hl.dsp.focus({ workspace = $((10#$1)) })"
            ;;
        focus-window)
            [[ $# -eq 1 ]] || { echo "error: focus-window needs 0xADDR or class:NAME" >&2; exit 2; }
            local sel
            sel=$(window_selector "$1") || exit 2
            dispatch_ok "hl.dsp.focus({ window = \"$sel\" })"
            ;;
        move-window-workspace)
            [[ $# -eq 2 ]] && is_address "$1" && is_int "$2" && (( 10#$2 >= 1 && 10#$2 <= 99 )) \
                || { echo "error: move-window-workspace needs 0xADDR and workspace number 1-99" >&2; exit 2; }
            dispatch_ok "hl.dsp.window.move({ window = \"address:$1\", workspace = $((10#$2)), follow = false })"
            ;;
        move-window-monitor)
            [[ $# -eq 2 ]] && is_address "$1" && is_name "$2" \
                || { echo "error: move-window-monitor needs 0xADDR and a monitor name" >&2; exit 2; }
            dispatch_ok "hl.dsp.window.move({ window = \"address:$1\", monitor = \"$2\", follow = false })"
            ;;
        close-window)
            if [[ $# -eq 0 ]]; then
                dispatch_ok "hl.dsp.window.close()"
            elif [[ $# -eq 1 ]] && is_address "$1"; then
                dispatch_ok "hl.dsp.window.close({ window = \"address:$1\" })"
            else
                echo "error: close-window takes an optional 0xADDR" >&2
                exit 2
            fi
            ;;
        fullscreen)
            if [[ $# -eq 0 ]]; then
                dispatch_ok "hl.dsp.window.fullscreen({ action = \"toggle\", mode = \"fullscreen\" })"
            elif [[ $# -eq 1 ]] && is_address "$1"; then
                dispatch_ok "hl.dsp.window.fullscreen({ window = \"address:$1\", action = \"toggle\", mode = \"fullscreen\" })"
            else
                echo "error: fullscreen takes an optional 0xADDR" >&2
                exit 2
            fi
            ;;
        exec)
            [[ $# -eq 1 ]] && is_allowed_app "$1" \
                || { echo "error: exec allows only: $ALLOWED_APPS" >&2; exit 2; }
            dispatch_ok "hl.dsp.exec_cmd(\"$1\")"
            ;;
        volume)
            [[ $# -eq 1 ]] && is_int "$1" && (( 10#$1 >= 0 && 10#$1 <= 100 )) \
                || { echo "error: volume needs 0-100" >&2; exit 2; }
            local vol
            vol=$(awk -v p="$1" 'BEGIN { printf "%.2f", p / 100 }')
            wpctl set-volume @DEFAULT_AUDIO_SINK@ "$vol" \
                || { echo "error: wpctl set-volume failed" >&2; exit 1; }
            wpctl get-volume @DEFAULT_AUDIO_SINK@
            ;;
        brightness)
            [[ $# -eq 1 ]] && is_int "$1" && (( 10#$1 >= 5 && 10#$1 <= 100 )) \
                || { echo "error: brightness needs 5-100" >&2; exit 2; }
            brightnessctl set "$1%" \
                || { echo "error: brightnessctl failed" >&2; exit 1; }
            ;;
        wifi)
            [[ $# -eq 1 && ( "$1" == "on" || "$1" == "off" ) ]] \
                || { echo "error: wifi needs on|off" >&2; exit 2; }
            nmcli radio wifi "$1" \
                || { echo "error: nmcli radio wifi failed" >&2; exit 1; }
            nmcli radio wifi
            ;;
        *)
            echo "error: unknown command: $cmd" >&2
            usage
            ;;
    esac
}

main "$@"

"""BuiltinAI local hands — the ONLY place that executes OS commands (v0.1).

Rules enforced here, not by the LLM:
  * No shell. Every command is an argv list passed to subprocess.run.
    `shell=True` never appears in this repository.
  * Exactly 12 tools. Anything else is refused before it runs.
  * Hyprland 0.56+: every dispatch is a Lua `hl.dsp.*` expression.
    The old keyword syntax (`dispatch workspace 1`) is a Lua error.
  * hyprctl exits 0 even on Lua errors, so a dispatch counts as success
    ONLY when its output starts with "ok". Anything else is failure.
  * HYPRLAND_INSTANCE_SIGNATURE is session-ephemeral. It is discovered
    from the running session on every call, never hardcoded or stored.

Read queries (`clients`/`workspaces`/`monitors`/`activewindow`/
`activeworkspace -j`) are judged by exit code 0 + valid JSON instead.
"""

from __future__ import annotations

import json
import os
import re
import socket as _socket
import stat
import subprocess
from pathlib import Path

HYPRCTL = "hyprctl"
WPCTL = "wpctl"
BRIGHTNESSCTL = "brightnessctl"
NMCLI = "nmcli"

_CONFIG_PATH = Path(__file__).with_name("config.yaml")

_DEFAULT_ALLOWED_APPS = ("firefox", "kitty", "code", "dolphin", "nautilus")
_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]+$")
_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_APP_RE = re.compile(r"^[a-z0-9._\-]+$")


class ToolError(Exception):
    """Raised for validation failures and failed executions."""


# ---------------------------------------------------------------------------
# Minimal config reader (subset of YAML: flat `key: value` + `- item` lists).
# stdlib only — v0.1 takes no third-party dependency.
# ---------------------------------------------------------------------------
def load_config(path: Path | None = None) -> dict:
    cfg: dict = {
        "ollama_url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b-instruct",
        "socket_path": "~/.local/share/os-agent/socket",
        "log_path": "~/.local/share/os-agent/actions.jsonl",
        "max_tool_rounds": 5,
        "allowed_apps": list(_DEFAULT_ALLOWED_APPS),
    }
    cfg_path = path or _CONFIG_PATH
    try:
        lines = cfg_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return cfg
    current_key: str | None = None
    for raw in lines:
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line.startswith("  - ") or line.startswith("- "):
            item = line.strip()[2:].strip().strip("\"'")
            if current_key is not None:
                cfg.setdefault(current_key, [])
                if isinstance(cfg[current_key], list):
                    cfg[current_key].append(item)
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            value = value.strip().strip("\"'")
            if value == "":
                cfg[key] = []
                current_key = key
            else:
                try:
                    cfg[key] = int(value)
                except ValueError:
                    cfg[key] = value
                current_key = None
    return cfg


ALLOWED_APPS: tuple[str, ...] = tuple(load_config().get("allowed_apps") or _DEFAULT_ALLOWED_APPS)


# ---------------------------------------------------------------------------
# Hyprland session discovery.
# Order: (1) current environment, (2) $XDG_RUNTIME_DIR/hyprland/<sig>/ or
# hypr/<sig>/ socket dir (the directory name IS the signature; 0.56 +
# UWSM on this machine uses `hypr/`, older setups use `hyprland/`),
# (3) /proc environ of the Hyprland process, (4) `systemctl --user
# show-environment`.
# Socket filename varies by Hyprland version/setup: `.hyprland.sock`
# (older), `.socket.sock` / `.socket2.sock` (Hyprland 0.56 + UWSM).
# All three are checked in the socket-dir step.
# ---------------------------------------------------------------------------
def _proc_environ(pid: int) -> dict[str, str]:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return {}
    env: dict[str, str] = {}
    for item in raw.split(b"\0"):
        if b"=" not in item:
            continue
        key, _, value = item.partition(b"=")
        env[key.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
    return env


def _proc_cmdline(pid: int) -> str:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.split(b"\0")[0].decode("utf-8", "replace")


def discover_hyprland_env() -> dict[str, str]:
    env: dict[str, str] = {}
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if sig and runtime:
        env["HYPRLAND_INSTANCE_SIGNATURE"] = sig
        env["XDG_RUNTIME_DIR"] = runtime
        if os.environ.get("WAYLAND_DISPLAY"):
            env["WAYLAND_DISPLAY"] = os.environ["WAYLAND_DISPLAY"]
        return env

    runtime = runtime or f"/run/user/{os.getuid()}"
    best_sig = ""
    best_mtime = -1.0
    for subdir in ("hyprland", "hypr"):
        hypr_dir = Path(runtime) / subdir
        try:
            entries = list(hypr_dir.iterdir())
        except OSError:
            continue
        for entry in entries:
            # The three names are alternates for the same session socket;
            # one hit per entry is enough.
            for sock_name in (".hyprland.sock", ".socket.sock", ".socket2.sock"):
                sock = entry / sock_name
                try:
                    mode = sock.stat().st_mode
                except OSError:
                    continue
                if not stat.S_ISSOCK(mode):
                    continue
                mtime = sock.stat().st_mtime
                if mtime > best_mtime:
                    best_mtime = mtime
                    best_sig = entry.name
                break
    if best_sig:
        env["HYPRLAND_INSTANCE_SIGNATURE"] = best_sig
        env["XDG_RUNTIME_DIR"] = runtime

    if not env.get("HYPRLAND_INSTANCE_SIGNATURE") or not os.environ.get("WAYLAND_DISPLAY"):
        for pid_dir in Path("/proc").iterdir():
            if not pid_dir.name.isdigit():
                continue
            if os.path.basename(_proc_cmdline(int(pid_dir.name))) != "Hyprland":
                continue
            proc_env = _proc_environ(int(pid_dir.name))
            for key in ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
                if proc_env.get(key):
                    env[key] = proc_env[key]
            break

    if not env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            out = subprocess.run(
                ["systemctl", "--user", "show-environment"],
                capture_output=True, text=True, timeout=5,
            )
            for line in out.stdout.splitlines():
                if "=" not in line:
                    continue
                key, _, value = line.partition("=")
                if key in ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
                    env[key] = value
        except (OSError, subprocess.SubprocessError):
            pass

    if not env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        raise ToolError("no running Hyprland session found (HYPRLAND_INSTANCE_SIGNATURE undiscoverable)")
    env.setdefault("XDG_RUNTIME_DIR", runtime)
    return env


def _hypr_env() -> dict[str, str]:
    merged = dict(os.environ)
    merged.update(discover_hyprland_env())
    return merged


# ---------------------------------------------------------------------------
# Runners.
# ---------------------------------------------------------------------------
def _run(argv: list[str], env: dict[str, str] | None = None, timeout: int = 10) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)


def _query(*args: str) -> dict | list:
    """hyprctl JSON query. Success = exit 0 + valid JSON."""
    try:
        proc = _run([HYPRCTL, *args, "-j"], env=_hypr_env())
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"hyprctl {' '.join(args)} failed to run: {exc}") from exc
    if proc.returncode != 0:
        raise ToolError(f"hyprctl {' '.join(args)} failed: {(proc.stdout + proc.stderr).strip()}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolError(f"hyprctl {' '.join(args)} returned non-JSON output") from exc


def _dispatch(lua_expr: str) -> str:
    """Run one Lua dispatch. Success ONLY when output starts with "ok".

    hyprctl exits 0 even on Lua errors, so the exit code is ignored here.
    """
    try:
        proc = _run([HYPRCTL, "dispatch", lua_expr], env=_hypr_env())
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"hyprctl dispatch failed to run: {exc}") from exc
    out = (proc.stdout + proc.stderr).strip()
    if not out.startswith("ok"):
        raise ToolError(f"dispatch failed: {lua_expr} -> {out or '(empty output)'}")
    return out


def _lua_str(value: str) -> str:
    """Lua double-quoted string literal. Inputs are validated before this."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------------------
# Validators.
# ---------------------------------------------------------------------------
def _address(value: str) -> str:
    if not isinstance(value, str) or not _ADDRESS_RE.match(value):
        raise ToolError(f"invalid window address: {value!r} (want 0x… hex)")
    return value


def _workspace(value: int | str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"invalid workspace: {value!r} (want 1-99)") from exc
    if not 1 <= number <= 99:
        raise ToolError(f"invalid workspace: {number} (want 1-99)")
    return number


def _monitor(value: str) -> str:
    if not isinstance(value, str) or not _NAME_RE.match(value):
        raise ToolError(f"invalid monitor name: {value!r}")
    try:
        monitors = _query("monitors")
        names = {m.get("name") for m in monitors if isinstance(m, dict)}
        if names and value not in names:
            raise ToolError(f"unknown monitor: {value!r} (known: {sorted(names)})")
    except ToolError:
        raise
    except Exception:
        pass  # live monitor check is best-effort; the name regex already ran
    return value


def _window_selector(address: str | None = None, class_name: str | None = None) -> str:
    if address is not None:
        return f"address:{_address(address)}"
    if class_name is not None:
        if not isinstance(class_name, str) or not _NAME_RE.match(class_name):
            raise ToolError(f"invalid window class: {class_name!r}")
        return f"class:{class_name}"
    raise ToolError("focus_window needs address or class_name")


def _percent(value: int | str, low: int, high: int, name: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"invalid {name}: {value!r} (want {low}-{high})") from exc
    if not low <= number <= high:
        raise ToolError(f"invalid {name}: {number} (want {low}-{high})")
    return number


# ---------------------------------------------------------------------------
# The 12 tools. Each returns a JSON-serialisable dict.
# ---------------------------------------------------------------------------
def list_windows() -> dict:
    return {"ok": True, "windows": _query("clients")}


def list_workspaces() -> dict:
    return {"ok": True, "workspaces": _query("workspaces")}


def active_window() -> dict:
    return {"ok": True, "window": _query("activewindow")}


def focus_window(address: str | None = None, class_name: str | None = None) -> dict:
    selector = _window_selector(address, class_name)
    out = _dispatch(f"hl.dsp.focus({{ window = {_lua_str(selector)} }})")
    return {"ok": True, "output": out, "window": selector}


def switch_workspace(workspace: int | str) -> dict:
    number = _workspace(workspace)
    out = _dispatch(f"hl.dsp.focus({{ workspace = {number} }})")
    return {"ok": True, "output": out, "workspace": number}


def move_window_to_workspace(address: str, workspace: int | str) -> dict:
    addr = _address(address)
    number = _workspace(workspace)
    out = _dispatch(
        f"hl.dsp.window.move({{ window = {_lua_str('address:' + addr)}, "
        f"workspace = {number}, follow = false }})"
    )
    return {"ok": True, "output": out, "address": addr, "workspace": number}


def move_window_to_monitor(address: str, monitor: str) -> dict:
    addr = _address(address)
    mon = _monitor(monitor)
    out = _dispatch(
        f"hl.dsp.window.move({{ window = {_lua_str('address:' + addr)}, "
        f"monitor = {_lua_str(mon)}, follow = false }})"
    )
    return {"ok": True, "output": out, "address": addr, "monitor": mon}


def toggle_fullscreen(address: str | None = None) -> dict:
    if address is not None:
        addr = _address(address)
        expr = (
            f"hl.dsp.window.fullscreen({{ window = {_lua_str('address:' + addr)}, "
            f"action = {_lua_str('toggle')}, mode = {_lua_str('fullscreen')} }})"
        )
    else:
        expr = (
            "hl.dsp.window.fullscreen({ "
            f"action = {_lua_str('toggle')}, mode = {_lua_str('fullscreen')} }})"
        )
    out = _dispatch(expr)
    return {"ok": True, "output": out, "address": address}


def launch_app(app: str) -> dict:
    if not isinstance(app, str) or not _APP_RE.match(app) or app not in ALLOWED_APPS:
        raise ToolError(f"app not allowed: {app!r} (allowed: {list(ALLOWED_APPS)})")
    out = _dispatch(f"hl.dsp.exec_cmd({_lua_str(app)})")
    return {"ok": True, "output": out, "app": app}


def set_volume(percent: int | str) -> dict:
    number = _percent(percent, 0, 100, "volume")
    value = f"{number / 100:.2f}"
    try:
        proc = _run([WPCTL, "set-volume", "@DEFAULT_AUDIO_SINK@", value])
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"wpctl failed to run: {exc}") from exc
    if proc.returncode != 0:
        raise ToolError(f"wpctl set-volume failed: {(proc.stdout + proc.stderr).strip()}")
    return {"ok": True, "percent": number}


def set_brightness(percent: int | str) -> dict:
    number = _percent(percent, 5, 100, "brightness")
    try:
        proc = _run([BRIGHTNESSCTL, "set", f"{number}%"])
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"brightnessctl failed to run: {exc}") from exc
    if proc.returncode != 0:
        raise ToolError(f"brightnessctl failed: {(proc.stdout + proc.stderr).strip()}")
    return {"ok": True, "percent": number}


def toggle_wifi(on: bool) -> dict:
    if not isinstance(on, bool):
        raise ToolError(f"toggle_wifi needs a boolean, got {on!r}")
    state = "on" if on else "off"
    try:
        proc = _run([NMCLI, "radio", "wifi", state])
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"nmcli failed to run: {exc}") from exc
    if proc.returncode != 0:
        raise ToolError(f"nmcli radio wifi {state} failed: {(proc.stdout + proc.stderr).strip()}")
    return {"ok": True, "wifi": state}


def close_window(address: str | None = None) -> dict:
    if address is not None:
        addr = _address(address)
        expr = f"hl.dsp.window.close({{ window = {_lua_str('address:' + addr)} }})"
    else:
        expr = "hl.dsp.window.close()"
    out = _dispatch(expr)
    return {"ok": True, "output": out, "address": address}


# Registry: name -> (function, risk tier). The gate reads risk from here.
TOOLS: dict[str, tuple] = {
    "list_windows": (list_windows, "Green"),
    "list_workspaces": (list_workspaces, "Green"),
    "focus_window": (focus_window, "Green"),
    "switch_workspace": (switch_workspace, "Green"),
    "move_window_to_workspace": (move_window_to_workspace, "Yellow"),
    "move_window_to_monitor": (move_window_to_monitor, "Yellow"),
    "toggle_fullscreen": (toggle_fullscreen, "Green"),
    "launch_app": (launch_app, "Yellow"),
    "set_volume": (set_volume, "Green"),
    "set_brightness": (set_brightness, "Green"),
    "toggle_wifi": (toggle_wifi, "Yellow"),
    "close_window": (close_window, "Yellow"),
}

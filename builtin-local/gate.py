"""Safety gate — Green / Yellow / Red (BuiltinAI v0.1).

The gate, not the LLM, decides what may run:
  * Green  — run immediately, then verify state.
  * Yellow — ask once via a dmenu confirmation prompt; run only on "Yes".
  * Red    — anything outside the 12-tool allowlist. Refused, logged, never run.

Every action (including refusals) is appended to actions.jsonl with a
before/after snapshot so it can be undone. The gate fails closed: if no
dmenu program is available or the user does not confirm, nothing runs.

dmenu provider order: wofi, then fuzzel, then rofi. wofi is the
documented default; the fallbacks exist because wofi was not installed
on the notebook when v0.1 was integrated (2026-12-03) while fuzzel
and rofi were already present.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from tools import TOOLS, ToolError, active_window, set_brightness, set_volume, switch_workspace

DEFAULT_LOG_PATH = "~/.local/share/os-agent/actions.jsonl"


def classify(tool_name: str) -> str:
    """Green / Yellow / Red. Unknown tools are Red."""
    entry = TOOLS.get(tool_name)
    if entry is None:
        return "Red"
    return entry[1]


def _dmenu_argv(prompt: str) -> list[str] | None:
    """First available dmenu program, as an argv list. None if none exists."""
    if shutil.which("wofi"):
        return ["wofi", "--dmenu", "-p", prompt]
    if shutil.which("fuzzel"):
        return ["fuzzel", "--dmenu", "-p", prompt]
    if shutil.which("rofi"):
        return ["rofi", "-dmenu", "-p", prompt]
    return None


def confirm(summary: str, env: dict | None = None) -> bool:
    """One-shot dmenu confirmation. True only on an explicit "Yes"."""
    argv = _dmenu_argv(f"실행할까요? {summary}")
    if argv is None:
        return False  # no dmenu program -> fail closed
    try:
        proc = subprocess.run(
            argv,
            input="Yes\nNo\n",
            capture_output=True, text=True, timeout=120, env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return False  # dmenu unusable -> fail closed
    return proc.stdout.strip() == "Yes"


def log_path_default() -> Path:
    return Path(DEFAULT_LOG_PATH).expanduser()


def log_action(
    entry: dict,
    log_path: Path | str | None = None,
) -> None:
    path = Path(log_path).expanduser() if log_path else log_path_default()
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(entry)
    entry.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def snapshot_before(tool_name: str, args: dict) -> dict:
    """Best-effort state snapshot for undo. Never raises."""
    snap: dict = {}
    try:
        if tool_name in ("move_window_to_workspace", "move_window_to_monitor",
                         "close_window", "toggle_fullscreen", "focus_window"):
            snap["active_window"] = active_window().get("window")
        if tool_name == "switch_workspace":
            snap["active_workspace"] = _active_workspace_id()
        if tool_name == "set_volume":
            snap["volume"] = _current_volume()
        if tool_name == "set_brightness":
            snap["brightness"] = _current_brightness()
        if tool_name == "toggle_wifi":
            snap["wifi"] = _current_wifi()
    except Exception:
        pass
    return snap


def _active_workspace_id() -> int | None:
    try:
        from tools import _query
        return _query("activeworkspace").get("id")
    except Exception:
        return None


def _current_volume() -> float | None:
    try:
        proc = subprocess.run(
            ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
            capture_output=True, text=True, timeout=5,
        )
        # Output: "Volume: 0.30"
        return float(proc.stdout.split(":")[1].strip())
    except Exception:
        return None


def _current_brightness() -> int | None:
    try:
        proc = subprocess.run(["brightnessctl", "g"], capture_output=True, text=True, timeout=5)
        current = int(proc.stdout.strip())
        proc_max = subprocess.run(["brightnessctl", "m"], capture_output=True, text=True, timeout=5)
        maximum = int(proc_max.stdout.strip())
        return round(current / maximum * 100) if maximum else None
    except Exception:
        return None


def _current_wifi() -> str | None:
    try:
        proc = subprocess.run(["nmcli", "radio", "wifi"], capture_output=True, text=True, timeout=5)
        return proc.stdout.strip() or None
    except Exception:
        return None


# Tools that can be reversed from a `before` snapshot. close_window and
# launch_app cannot be undone and are recorded with undoable=False.
_UNDOABLE = {
    "switch_workspace", "move_window_to_workspace", "move_window_to_monitor",
    "toggle_fullscreen", "set_volume", "set_brightness", "toggle_wifi",
}


def undo_last(log_path: Path | str | None = None) -> dict:
    """Reverse the most recent undoable action. Returns a result dict."""
    path = Path(log_path).expanduser() if log_path else log_path_default()
    try:
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError as exc:
        return {"ok": False, "reason": f"cannot read log: {exc}"}
    if not lines:
        return {"ok": False, "reason": "log is empty"}
    entry = json.loads(lines[-1])
    tool = entry.get("tool", "")
    if tool not in _UNDOABLE:
        return {"ok": False, "reason": f"{tool} cannot be undone"}
    before = entry.get("before") or {}
    try:
        if tool == "switch_workspace" and before.get("active_workspace") is not None:
            switch_workspace(before["active_workspace"])
        elif tool == "move_window_to_workspace":
            from tools import move_window_to_workspace
            move_window_to_workspace(entry["args"]["address"], before["active_window"]["workspace"]["id"])
        elif tool == "move_window_to_monitor":
            from tools import move_window_to_monitor
            move_window_to_monitor(entry["args"]["address"], before["active_window"]["monitor"])
        elif tool == "toggle_fullscreen":
            from tools import toggle_fullscreen
            toggle_fullscreen(entry["args"].get("address"))
        elif tool == "set_volume" and before.get("volume") is not None:
            set_volume(round(before["volume"] * 100))
        elif tool == "set_brightness" and before.get("brightness") is not None:
            set_brightness(before["brightness"])
        elif tool == "toggle_wifi":
            from tools import toggle_wifi
            toggle_wifi(before.get("wifi") == "enabled")
        else:
            return {"ok": False, "reason": f"no before-state recorded for {tool}"}
    except ToolError as exc:
        return {"ok": False, "reason": str(exc)}
    return {"ok": True, "undid": tool}

#!/usr/bin/env python3
"""BuiltinAI Waybar module: read the daemon status file, print one JSON line.

Waybar `custom/builtinai` module with "return-type": "json" expects:
  {"text": "...", "tooltip": "...", "class": "idle|busy|unavailable"}

States mirror the Noctalia widget: a status file older than 120 s counts
as unavailable (the daemon rewrites the file on every state change).
Stdlib only. Never crashes: on any error it prints the unavailable line.

Install: cp to ~/.config/waybar/builtinai-status.py && chmod +x
(or run the repo's install.sh, which does this for you).
"""
import json
import os
import time
from pathlib import Path

STATUS_PATH = Path(os.path.expanduser("~/.local/share/os-agent/status.json"))
STALE_SECONDS = 120


def emit(text: str, tooltip: str, cls: str) -> None:
    print(json.dumps({"text": text, "tooltip": tooltip, "class": cls},
                     ensure_ascii=False))


def main() -> None:
    try:
        raw = STATUS_PATH.read_text(encoding="utf-8")
        status = json.loads(raw)
    except FileNotFoundError:
        emit("✦ AI !",
             "BuiltinAI 데몬이 실행 중이 아닙니다. systemctl --user start os-agent",
             "unavailable")
        return
    except Exception:
        emit("✦ AI !", "BuiltinAI status.json을 읽지 못했습니다.", "unavailable")
        return
    try:
        age = time.time() - STATUS_PATH.stat().st_mtime
    except OSError:
        age = 10 ** 9
    state = str(status.get("state") or "unavailable")
    last_result = str(status.get("last_result") or "")
    detail = str(status.get("detail") or "")
    if age > STALE_SECONDS:
        emit("✦ AI !",
             "BuiltinAI 데몬이 응답하지 않습니다 (status.json이 오래됨).",
             "unavailable")
        return
    if state == "busy":
        emit("✦ AI…", "BuiltinAI — 실행 중…", "busy")
    elif state == "idle":
        tip = "BuiltinAI — 대기 중. 클릭하면 입력창이 열립니다."
        if last_result:
            tip += "\n마지막: " + last_result
        emit("✦ AI", tip, "idle")
    else:
        tip = "BuiltinAI 데몬이 실행 중이 아닙니다. systemctl --user start os-agent"
        if detail:
            tip += "\n" + detail
        emit("✦ AI !", tip, "unavailable")


if __name__ == "__main__":
    main()

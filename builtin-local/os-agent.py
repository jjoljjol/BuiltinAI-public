#!/usr/bin/env python3
"""BuiltinAI local daemon (v0.1) — method 2.

Flow: Unix socket -> Ollama tool-calling (qwen2.5:7b-instruct) -> safety
gate (Green/Yellow/Red) -> tools.py (the only executor) -> verify state
-> notify-send feedback + actions.jsonl log.

Stdlib only. No third-party packages: Ollama is called over plain HTTP
with urllib, the socket is a Unix socket, prompts go through wofi.

Usage:
  os-agent.py                  # serve on the socket from config.yaml
  os-agent.py --once "텍스트"   # handle one command and exit (testing)
  os-agent.py --dry-run "텍스트" # print the planned tool calls, run nothing
  os-agent.py --check          # verify Ollama + hyprctl, then exit

The daemon runs as a systemd --user service (os-agent.service). It does
NOT inherit the Hyprland session environment; tools.py discovers the
session on every call.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate import classify, confirm, log_action, snapshot_before, undo_last  # noqa: E402
from prompt import OLLAMA_TOOLS, SYSTEM_PROMPT  # noqa: E402
from tools import TOOLS, ToolError, discover_hyprland_env, load_config  # noqa: E402

CONFIG = load_config()
SOCKET_PATH = Path(CONFIG["socket_path"]).expanduser()
LOG_PATH = Path(CONFIG["log_path"]).expanduser()
STATUS_PATH = Path(CONFIG.get("status_path", "~/.local/share/os-agent/status.json")).expanduser()
OLLAMA_URL = str(CONFIG["ollama_url"]).rstrip("/")
MODEL = str(CONFIG["model"])
# Display name of the active brain (bar button + prompt). Optional
# `brain_name` override in config.yaml wins; otherwise the model name.
# v0.2 cloud brains write the service name here (e.g. "Antigravity").
BRAIN = str(CONFIG.get("brain_name") or MODEL)
MAX_ROUNDS = int(CONFIG["max_tool_rounds"])


def write_status(state: str, detail: str = "", last_input: str = "", last_result: str = "") -> None:
    """Write the status file the Noctalia bar widget reads.

    state: "idle" | "busy" | "unavailable". Best-effort: never raises,
    so a status write can never break a command.
    "brain" is the active brain's display name (config `brain_name`
    override, else the model name); the widget and prompt show it so
    the user sees what they are talking to. "model" is kept for
    backward compatibility.
    """
    try:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "state": state,
            "model": MODEL,
            "brain": BRAIN,
            "detail": detail,
            "last_input": (last_input or "")[:120],
            "last_result": (last_result or "")[:200],
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def notify(summary: str) -> None:
    try:
        env = dict(os.environ)
        env.update(discover_hyprland_env())
        subprocess.run(["notify-send", "BuiltinAI", summary], timeout=5, env=env)
    except Exception:
        pass


def ollama_chat(messages: list[dict]) -> dict:
    """One /api/chat call with tool definitions. Returns the message dict."""
    payload = json.dumps({
        "model": MODEL,
        "messages": messages,
        "tools": OLLAMA_TOOLS,
        "stream": False,
        "options": {"temperature": 0.1},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise ToolError(f"cannot reach Ollama at {OLLAMA_URL}: {exc}") from exc
    return body.get("message", {})


def describe_tool_call(name: str, args: dict) -> str:
    return f"{name}({json.dumps(args, ensure_ascii=False)})"


def execute_tool_call(name: str, args: dict, user_input: str, dry_run: bool = False) -> dict:
    """Gate -> execute -> verify -> log. Returns a result dict."""
    tier = classify(name)
    if tier == "Red":
        result = {"ok": False, "refused": True,
                  "reason": f"{name} is not an allowed tool"}
        log_action({"input": user_input, "tool": name, "args": args,
                    "tier": tier, "result": result})
        return result
    func, _ = TOOLS[name]
    before = snapshot_before(name, args)
    if tier == "Yellow":
        summary = describe_tool_call(name, args)
        if dry_run:
            return {"ok": True, "dry_run": True, "would_run": summary, "tier": tier}
        env = dict(os.environ)
        try:
            env.update(discover_hyprland_env())
        except ToolError:
            pass
        if not confirm(summary, env=env):
            result = {"ok": False, "cancelled": True, "reason": "user did not confirm"}
            log_action({"input": user_input, "tool": name, "args": args,
                        "tier": tier, "before": before, "confirmed": False, "result": result},
                       log_path=LOG_PATH)
            return result
    if dry_run:
        return {"ok": True, "dry_run": True,
                "would_run": describe_tool_call(name, args), "tier": tier}
    try:
        result = func(**{k: v for k, v in args.items() if k in _tool_params(name)})
    except TypeError as exc:
        result = {"ok": False, "reason": f"bad arguments for {name}: {exc}"}
    except ToolError as exc:
        result = {"ok": False, "reason": str(exc)}
    after = snapshot_before(name, args)
    log_action({"input": user_input, "tool": name, "args": args, "tier": tier,
                "before": before, "after": after,
                "confirmed": tier != "Yellow" or True, "result": result},
               log_path=LOG_PATH)
    return result


def _tool_params(name: str) -> set[str]:
    import inspect
    func, _ = TOOLS[name]
    return set(inspect.signature(func).parameters)


def handle_input(user_input: str, dry_run: bool = False) -> dict:
    """Run one user command through the LLM + gate. Returns a summary dict."""
    text = (user_input or "").strip()
    if not text:
        return {"ok": False, "reason": "empty input"}
    if text.startswith("/undo"):
        return undo_last(log_path=LOG_PATH)
    write_status("busy", last_input=text)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]
    done: list[str] = []
    try:
        for _ in range(MAX_ROUNDS):
            reply = ollama_chat(messages)
            messages.append(reply)
            tool_calls = reply.get("tool_calls") or []
            if not tool_calls:
                content = (reply.get("content") or "").strip()
                result = {"ok": True, "done": done,
                          "reply": content or "완료했습니다."}
                write_status("idle", last_input=text,
                             last_result=result["reply"])
                return result
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments") or {}
                result = execute_tool_call(name, args, text, dry_run=dry_run)
                done.append(describe_tool_call(name, args))
                messages.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})
        result = {"ok": False, "reason": "too many tool rounds", "done": done}
        write_status("idle", detail="too many tool rounds", last_input=text,
                     last_result="; ".join(done))
        return result
    except ToolError as exc:
        result = {"ok": False, "reason": str(exc), "done": done}
        write_status("unavailable", detail=str(exc), last_input=text)
        return result


def serve() -> int:
    SOCKET_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        SOCKET_PATH.unlink()
    except FileNotFoundError:
        pass
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(SOCKET_PATH))
    server.listen(5)
    write_status("idle", detail="listening")
    print(f"BuiltinAI listening on {SOCKET_PATH} (model {MODEL})", flush=True)
    try:
        while True:
            conn, _ = server.accept()
            with conn:
                chunks: list[bytes] = []
                while True:
                    data = conn.recv(65536)
                    if not data:
                        break
                    chunks.append(data)
                raw = b"".join(chunks).decode("utf-8", "replace").strip()
                if not raw:
                    continue
                try:
                    payload = json.loads(raw)
                    user_input = payload.get("input", "") if isinstance(payload, dict) else raw
                except json.JSONDecodeError:
                    user_input = raw
                result = handle_input(user_input)
                summary = result.get("reply") or "; ".join(result.get("done", [])) \
                    or result.get("reason", "")
                notify(summary)
                conn.sendall((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    except KeyboardInterrupt:
        return 0
    finally:
        server.close()
        try:
            SOCKET_PATH.unlink()
        except FileNotFoundError:
            pass
    return 0


def check() -> int:
    problems: list[str] = []
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as resp:
            tags = json.loads(resp.read().decode("utf-8"))
        models = [m.get("name") for m in tags.get("models", [])]
        print(f"Ollama: reachable, models: {models}")
        if MODEL not in models:
            problems.append(f"model {MODEL} is not pulled (run: ollama pull {MODEL})")
    except Exception as exc:  # noqa: BLE001 — check mode reports, never crashes
        problems.append(f"Ollama unreachable at {OLLAMA_URL}: {exc}")
    try:
        env = discover_hyprland_env()
        print(f"Hyprland: session found ({env['HYPRLAND_INSTANCE_SIGNATURE'][:8]}…)")
        from tools import _query
        print(f"Hyprland: {_query('monitors') and 'monitors query ok'}")
    except ToolError as exc:
        problems.append(f"Hyprland: {exc}")
    if problems:
        print("CHECK FAILED:")
        for problem in problems:
            print(f"  - {problem}")
        write_status("unavailable", detail="; ".join(problems))
        return 1
    print("CHECK OK")
    write_status("idle", detail="check ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BuiltinAI local daemon (v0.1)")
    parser.add_argument("--once", metavar="TEXT", help="handle one command and exit")
    parser.add_argument("--dry-run", metavar="TEXT", help="plan one command without executing")
    parser.add_argument("--check", action="store_true", help="verify Ollama + Hyprland")
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if args.once is not None:
        result = handle_input(args.once)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    if args.dry_run is not None:
        result = handle_input(args.dry_run, dry_run=True)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    return serve()


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""BuiltinAI local daemon (v0.1 local brain, v0.2 cloud brain).

Flow: Unix socket -> brain (local Ollama tool-calling, or — only when
opted in — the Antigravity cloud brain) -> safety gate
(Green/Yellow/Red) -> tools.py (the only executor) -> verify state
-> notify-send feedback + actions.jsonl log.

The cloud brain is a BRAIN ONLY: it returns one tool call (or a short
reply) per round, exactly like the local model. CHAT and WORK are both
first-class: a question or greeting gets a text answer (shown to the
user, never executed), a desktop command gets a tool call. It never
executes anything itself and never bypasses gate.py — every tool call,
local or cloud, goes through execute_tool_call() below. The model the
cloud call actually used is recorded per call (read from the CLI's own
log, never guessed) and reported in the result, the status file, and
the call log. Cloud is opt-in (config `cloud_enabled: "true"`) and OFF
by default; the cloud settings are re-read from config.yaml on every
command, so editing the file takes effect on the next command without
restarting the daemon. When the cloud call fails for any reason the
daemon falls back to the local model for the rest of the command, and
reports the failure in the visible reply (and in the result's
"cloud_fallback" field) — never silently. Identity questions
("which model are you?") are answered
deterministically from the active brain name + the measured model,
never from a model's own claim.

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
import re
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

try:
    from cloud_brain import antigravity as _cloud_agy
    from cloud_brain.errors import BrainError as _BrainError
except ImportError:  # pragma: no cover — cloud package missing in old installs
    _cloud_agy = None  # type: ignore[assignment]
    _BrainError = None  # type: ignore[assignment]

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
# Cloud brain (v0.2, Antigravity first). OFF by default: the local
# Ollama model stays the default brain. The minimal config reader
# keeps values as strings, so "true" is parsed here, not in YAML.
CLOUD_ENABLED = str(CONFIG.get("cloud_enabled", "false")).lower() in (
    "1", "true", "yes", "on")
# Normalized to lowercase: "Antigravity" in the file must not
# silently stay local (the provider comparison is exact).
CLOUD_PROVIDER = str(CONFIG.get("cloud_provider", "antigravity")).strip().lower()
# The minimal config reader turns an empty value into [] (not ""):
# normalize explicitly so an unset model is "" (CLI default).
_raw_model = CONFIG.get("cloud_model_antigravity", "")
CLOUD_MODEL = _raw_model if isinstance(_raw_model, str) else ""
CLOUD_LOG_DIR = Path(
    str(CONFIG.get("cloud_log_path",
                   "~/.local/share/os-agent/cloud-brain.jsonl")) or
    "~/.local/share/os-agent/cloud-brain.jsonl").expanduser().parent


def _cloud_settings() -> tuple[bool, str, str]:
    """Cloud settings, re-read from config.yaml on every command.

    The daemon is long-lived, so reading the cloud switch only at
    startup made "I set it to Antigravity" do nothing until a
    restart — and nothing told the user a restart was needed. Re-reading
    the three cloud keys per command makes an edit take effect on the
    next command. The file is ~2 KB and commands are rare, so the
    cost is negligible. Only the cloud keys are re-read; the socket,
    log, model, and round settings stay as loaded at startup (changing
    those still needs a restart). The provider is normalized to
    lowercase. On any read problem the startup values are kept
    (fail-safe toward the startup state).
    """
    try:
        cfg = load_config()
    except Exception:
        return CLOUD_ENABLED, CLOUD_PROVIDER, CLOUD_MODEL
    try:
        enabled = str(cfg.get("cloud_enabled", "false")).lower() in (
            "1", "true", "yes", "on")
        provider = str(cfg.get("cloud_provider", "antigravity")).strip().lower()
        raw_model = cfg.get("cloud_model_antigravity", "")
        model = raw_model if isinstance(raw_model, str) else ""
        return enabled, provider, model
    except Exception:
        return CLOUD_ENABLED, CLOUD_PROVIDER, CLOUD_MODEL


def _fallback_notice(error: str | None) -> str:
    """One short user-visible line for a cloud-brain failure.

    The raw error can be very long (an invalid-model error lists
    every available model); only the first line, truncated, is shown.
    The full error stays in the result's "cloud_fallback" field and
    in cloud-brain.jsonl.
    """
    first = (str(error or "").strip().splitlines() or ["cloud call failed"])[0]
    if len(first) > 200:
        first = first[:197] + "…"
    return f"⚠ 클라우드(Antigravity) 호출에 실패해 로컬 모델로 답했습니다: {first}"


def _attach_fallback_notice(result: dict, cloud_fallback: str | None) -> dict:
    """Attach a cloud-failure notice to the user-visible output.

    The result JSON already carries "cloud_fallback", but the
    notification and the prompt show only reply / done / reason — so
    a fallback was invisible to the user. The notice goes into
    whichever field the user will see: the reply for chat results,
    the done list for work results, the reason when there is neither.
    Returns the same dict (mutated).
    """
    if cloud_fallback is None:
        return result
    notice = _fallback_notice(cloud_fallback)
    if (result.get("reply") or "").strip():
        result["reply"] = result["reply"].rstrip() + "\n\n" + notice
    elif result.get("done"):
        result["done"] = list(result["done"]) + [notice]
    else:
        result["reason"] = ((result.get("reason") or "") + " " + notice).strip()
    return result


def write_status(state: str, detail: str = "", last_input: str = "",
                 last_result: str = "", brain: str | None = None,
                 model: str | None = None) -> None:
    """Write the status file the Noctalia bar widget reads.

    state: "idle" | "busy" | "unavailable". Best-effort: never raises,
    so a status write can never break a command.
    "brain" is the active brain's display name: the `brain` argument
    when given (the daemon passes the brain that handled the current
    command — "Antigravity" for the cloud brain, the model name for
    the local brain), else the config `brain_name` override, else the
    model name. The widget and prompt show it so the user sees what
    they are talking to. "model" is the model that answered: the
    cloud label (e.g. "Gemini 4 Hydrogen (Medium)") for cloud
    commands, the local model name otherwise; when not given it
    defaults to the local model name.
    """
    try:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "state": state,
            "model": model or MODEL,
            "brain": brain or BRAIN,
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


def execute_tool_call(name: str, args: dict, user_input: str,
                      dry_run: bool = False, brain: str | None = None) -> dict:
    """Gate -> execute -> verify -> log. Returns a result dict.

    This is the ONLY path from any brain (local or cloud) to execution:
    the cloud brain's tool call arrives here exactly like a local one,
    and the gate (Green/Yellow/Red) applies identically. The `brain`
    name is recorded in the action log so the log shows which brain
    produced each call.
    """
    tier = classify(name)
    if tier == "Red":
        result = {"ok": False, "refused": True,
                  "reason": f"{name} is not an allowed tool"}
        log_action({"input": user_input, "tool": name, "args": args,
                    "tier": tier, "brain": brain or BRAIN, "result": result})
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
                        "tier": tier, "brain": brain or BRAIN,
                        "before": before, "confirmed": False, "result": result},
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
                "brain": brain or BRAIN,
                "before": before, "after": after,
                "confirmed": tier != "Yellow" or True, "result": result},
               log_path=LOG_PATH)
    return result


def _tool_params(name: str) -> set[str]:
    import inspect
    func, _ = TOOLS[name]
    return set(inspect.signature(func).parameters)


def _render_transcript(messages: list[dict]) -> str:
    """Render Ollama-format messages as a short text transcript for the
    cloud brain. Tool results are truncated: list_windows output can
    be long, and the cloud prompt must stay bounded."""
    lines: list[str] = []
    for msg in messages:
        role = msg.get("role")
        if role == "system":
            continue
        if role == "user":
            lines.append(f"User: {msg.get('content', '')}")
        elif role == "assistant":
            for call in msg.get("tool_calls") or []:
                fn = call.get("function", {})
                lines.append(
                    f"Tool: {fn.get('name')}("
                    f"{json.dumps(fn.get('arguments') or {}, ensure_ascii=False)})")
            if msg.get("content"):
                lines.append(f"Assistant: {msg['content']}")
        elif role == "tool":
            content = str(msg.get("content") or "")
            lines.append(f"Result: {content[:1500]}")
    return "\n".join(lines)


def _cloud_reply(messages: list[dict], user_input: str,
                 model: str = "") -> tuple[dict, str, str | None]:
    """One cloud-brain round. Returns (Ollama-shaped message, brain name,
    model label).

    Raises the cloud_brain Brain* errors on any failure; the caller
    falls back to the local model. The cloud brain's tool call is
    validated (allowlist + arguments) inside call_brain before it
    gets here — this function only reshapes it. A text reply is a
    first-class answer (chat): it is returned as the message content
    and the caller's loop surfaces it, exactly like a local reply.
    The model label is the model this call actually used (read from
    the CLI's own log); None when it could not be measured.
    `model` is the per-command cloud model ("" = CLI default),
    re-read from config on every command.
    """
    if _cloud_agy is None or _BrainError is None:
        raise RuntimeError("cloud_brain package is not installed")
    call, usage = _cloud_agy.call_brain(
        user_input=user_input,
        transcript=_render_transcript(messages),
        tools=OLLAMA_TOOLS,
        model=model or None,
        log_dir=CLOUD_LOG_DIR,
    )
    if call.get("tool"):
        message = {"role": "assistant", "tool_calls": [{
            "function": {"name": call["tool"],
                         "arguments": call.get("arguments") or {}}}]}
    else:
        message = {"role": "assistant",
                   "content": call.get("reply") or ""}
    return message, "Antigravity", usage.get("model")


# Identity questions ("which model are you?") are answered
# deterministically from the active brain name + the measured model —
# never from a model's own claim (a local 7B model has no reliable
# identity, and the cloud model cannot know its own name unless told).
# Normalized by stripping spaces and ?/!/. — "모델이 뭐야?" matches.
_IDENTITY_QUESTIONS = frozenset({
    # Korean
    "모델이뭐야", "무슨모델이야", "모델뭐야", "어떤모델이야",
    "너무슨모델이야", "너는무슨모델이야", "넌무슨모델이야",
    "너어떤모델이야", "모델이뭐니", "뭔모델이야", "뭐쓰는모델이야",
    "지금모델이뭐야", "지금쓰는모델이뭐야", "지금뇌가뭐야",
    "너누구야", "너는누구야", "넌누구야", "너뭐야", "너는뭐야", "넌뭐야",
    # English
    "whatmodelareyou", "whichmodelareyou", "whatmodelisthis",
    "whichmodelisthis", "whoareyou", "whatareyou",
})


def _is_identity_question(text: str) -> bool:
    norm = re.sub(r"[\s?.!~…]+", "", (text or "").lower())
    return norm in _IDENTITY_QUESTIONS


def _identity_answer(use_cloud: bool) -> dict:
    """Answer 'which model are you?' from the active brain + model.

    Local: the model name comes from config (exact). Cloud: the model
    label comes from the last recorded cloud call, or — only when no
    call has recorded one yet — from one minimal probe turn that
    measures it. No brain call is spent on the answer itself, and
    the value is never guessed.
    """
    if not use_cloud:
        return {"ok": True, "done": [], "brain": BRAIN, "model": MODEL,
                "reply": f"지금 뇌는 로컬 모델 {MODEL}입니다. "
                         "노트북 안에서 돌아가는 Ollama 모델이에요."}
    label: str | None = None
    if _cloud_agy is not None:
        label = _cloud_agy.last_known_model(CLOUD_LOG_DIR)
        if label is None:
            label, _slug = _cloud_agy.resolve_effective_model(CLOUD_LOG_DIR)
    if label:
        reply = f"지금 뇌는 Antigravity입니다. 쓰는 모델은 {label}입니다."
    else:
        reply = ("지금 뇌는 Antigravity입니다. 쓰는 모델은 지금 확인할 수 "
                 "없습니다. 다음 클라우드 호출 때 기록됩니다.")
    return {"ok": True, "done": [], "brain": "Antigravity",
            "model": label, "reply": reply}


def handle_input(user_input: str, dry_run: bool = False) -> dict:
    """Run one user command through the brain + gate. Returns a summary dict.

    Brain order: cloud first (only when opted in via config
    `cloud_enabled: "true"` and the provider is antigravity), then the
    local Ollama model. The cloud settings are re-read from
    config.yaml on every command, so an edit takes effect on the next
    command without a restart. If the cloud call fails at any round,
    the rest of the command continues with the local model and the
    failure is reported in the visible reply (and in the result's
    "cloud_fallback" field) — never silently. The local
    model IS the fallback — there is no rules fallback in BuiltinAI.
    Every tool call, from either brain, goes through
    execute_tool_call() and the gate.
    A text answer is a first-class result: when the brain returns a
    reply instead of a tool call (chat — a question, a greeting), the
    loop ends and the reply is returned with the brain + model that
    produced it. No fallback fires on a reply; fallback fires only on
    a brain ERROR. Identity questions are answered deterministically
    before any brain call (see _identity_answer). The result always
    carries "brain" and "model" (the model that answered).
    """
    text = (user_input or "").strip()
    if not text:
        return {"ok": False, "reason": "empty input"}
    if text.startswith("/undo"):
        return undo_last(log_path=LOG_PATH)
    # Cloud settings are re-read on every command (see
    # _cloud_settings): an edit to config.yaml takes effect on the
    # next command without restarting the daemon.
    cloud_enabled, cloud_provider, cloud_model = _cloud_settings()
    use_cloud = bool(cloud_enabled and cloud_provider == "antigravity"
                     and _cloud_agy is not None)
    active_brain = "Antigravity" if use_cloud else BRAIN
    if _is_identity_question(text):
        result = _identity_answer(use_cloud)
        write_status("idle", last_input=text,
                     last_result=result["reply"], brain=result["brain"],
                     model=result.get("model"))
        return result
    active_model: str | None = None if use_cloud else MODEL
    write_status("busy", last_input=text, brain=active_brain,
                 model=active_model)
    # The local model answers identity questions from this line (the
    # cloud prompt carries its own identity). The cloud path ignores
    # system messages when rendering the transcript.
    messages = [
        {"role": "system",
         "content": SYSTEM_PROMPT
         + f"\n\nYou are running on the local model {MODEL} (Ollama, "
           "offline). If the user asks which model you are, answer "
           "with that exact name."},
        {"role": "user", "content": text},
    ]
    done: list[str] = []
    cloud_fallback: str | None = None
    try:
        for _ in range(MAX_ROUNDS):
            if use_cloud:
                try:
                    reply, active_brain, active_model = _cloud_reply(
                        messages, text, model=cloud_model)
                except _BrainError as exc:  # type: ignore[misc]
                    # Cloud failed this round: continue with local.
                    use_cloud = False
                    active_brain = BRAIN
                    active_model = MODEL
                    cloud_fallback = str(exc)
                    write_status("busy", detail=f"cloud brain failed, using local: {exc}",
                                 last_input=text, brain=active_brain,
                                 model=active_model)
                    reply = ollama_chat(messages)
                except RuntimeError as exc:
                    use_cloud = False
                    active_brain = BRAIN
                    active_model = MODEL
                    cloud_fallback = str(exc)
                    reply = ollama_chat(messages)
            else:
                reply = ollama_chat(messages)
                active_model = MODEL
            messages.append(reply)
            tool_calls = reply.get("tool_calls") or []
            if not tool_calls:
                content = (reply.get("content") or "").strip()
                result = {"ok": True, "done": done, "brain": active_brain,
                          "model": active_model,
                          "reply": content or "완료했습니다."}
                if cloud_fallback is not None:
                    result["cloud_fallback"] = cloud_fallback
                    _attach_fallback_notice(result, cloud_fallback)
                write_status("idle", last_input=text,
                             last_result=result["reply"], brain=active_brain,
                             model=active_model,
                             detail=_fallback_notice(cloud_fallback)
                             if cloud_fallback else "")
                return result
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments") or {}
                result = execute_tool_call(name, args, text, dry_run=dry_run,
                                           brain=active_brain)
                done.append(describe_tool_call(name, args))
                messages.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})
        result = {"ok": False, "reason": "too many tool rounds",
                  "done": done, "brain": active_brain, "model": active_model}
        if cloud_fallback is not None:
            result["cloud_fallback"] = cloud_fallback
            _attach_fallback_notice(result, cloud_fallback)
        write_status("idle", detail=_fallback_notice(cloud_fallback)
                     if cloud_fallback else "too many tool rounds",
                     last_input=text,
                     last_result="; ".join(done), brain=active_brain,
                     model=active_model)
        return result
    except ToolError as exc:
        result = {"ok": False, "reason": str(exc), "done": done,
                  "brain": active_brain, "model": active_model}
        if cloud_fallback is not None:
            result["cloud_fallback"] = cloud_fallback
            _attach_fallback_notice(result, cloud_fallback)
        write_status("unavailable",
                     detail=(str(exc) + " " + _fallback_notice(cloud_fallback))
                     if cloud_fallback else str(exc),
                     last_input=text,
                     brain=active_brain, model=active_model)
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
    # The bar reads status.json: show the configured brain from the
    # start (before any command), not the local model name — otherwise
    # the bar claims "local" even when the cloud is enabled. The model
    # is the last measured cloud label when known, else the local model.
    _startup_cloud = bool(CLOUD_ENABLED and CLOUD_PROVIDER == "antigravity"
                          and _cloud_agy is not None)
    _startup_model = None
    if _startup_cloud and _cloud_agy is not None:
        _startup_model = _cloud_agy.last_known_model(CLOUD_LOG_DIR)
    write_status("idle", detail="listening",
                 brain="Antigravity" if _startup_cloud else None,
                 model=_startup_model)
    print(f"BuiltinAI listening on {SOCKET_PATH} (model {MODEL}, "
          f"cloud {'Antigravity ENABLED' if _startup_cloud else 'off'})",
          flush=True)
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
    # Cloud brain (v0.2): informational only — cloud is optional and
    # never fails the check. The local brain is the default.
    if _cloud_agy is None:
        print("Cloud brain: cloud_brain package not installed (optional)")
    else:
        agy = _cloud_agy.detect()
        if agy is None:
            print("Cloud brain: agy not installed (optional — local brain still works)")
        else:
            version = _cloud_agy.brain_version() or "agy"
            print(f"Cloud brain: {version} found at {agy}")
            status, detail = _cloud_agy.check_login()
            print(f"Cloud brain: login {status} ({detail})")
            print(f"Cloud brain: {'ENABLED (opt-in)' if CLOUD_ENABLED else 'disabled (opt-in off, local is the default)'}")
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
    parser = argparse.ArgumentParser(description="BuiltinAI daemon (local brain v0.1, cloud brain v0.2)")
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

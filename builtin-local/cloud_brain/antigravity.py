"""builtinai.cloud_brain.antigravity — Antigravity provider (v0.2).

ID login is the primary path: the app spawns the user's own ``agy``
CLI, which owns its Google OAuth. The app NEVER reads, copies, or
stores provider credentials, and never performs login itself. If
``agy`` is not logged in, the call fails with a clear "run `agy` to
log in" message — the user signs in in the provider's own flow.

Ported from the DryLab Antigravity adapter (berkanapack v1.1, live
Test A passed 2026-12-03 with a validated cloud answer). The
transport, the real-stream parser, and the login check are the same
proven code; only the OUTPUT differs: DryLab asks for a Task Spec,
BuiltinAI asks for exactly ONE tool call from the 12-tool allowlist
(or a short reply) — CHAT and WORK are both first-class: a question
or greeting gets a text answer (reply), a desktop command gets a
tool call. A text answer never executes anything; the gate still
applies to every tool call.

The model actually used is captured per call (verified 2026-12-03):
the stream carries NO model field (result keys are conversation_id,
duration_seconds, json_schema, num_turns, response, status,
structured_output, usage — token counts only), and ``agy models``
marks no default. The CLI's own log does record it: each invocation
writes ``Propagating selected model override to backend:
label="<display name>"`` (model_config_manager.go). ``call_brain``
passes ``--log-file`` and reads that line back — the recorded model
is measured, never guessed. Verified live: the headless calls on
2026-12-03 14:10 and the probe at 14:28 all used
``Gemini 4 Hydrogen (Medium)`` (slug ``gemini-4-hydrogen-medium``) —
the user's interactive-session default carried over to headless.

Verified stream shape (agy 1.5.22, Test B 2026-12-03):
  - ``agy -p "<prompt>" --output-format stream-json`` emits NDJSON
    events (init -> step_update -> result) using ``"event"`` as the
    discriminator — NOT ``"type"``. The result event is
    ``{"event": "result", "result": {"status": "SUCCESS",
    "response": "<answer JSON string>", "structured_output":
    {<answer object>}, "usage": {...}}}``. ``structured_output``
    (already a dict) wins — the ``response`` string is NOT reliably a
    single JSON object (live streams carry two concatenated objects:
    the streamed answer plus its re-serialization).
  - ``--json-schema`` IS enforced (Test B: structured_output
    {"zqx_required_field": 1}, status SUCCESS). It is a second layer;
    the required shape is also stated in the prompt text.
  - Unauthenticated runs do NOT hang: stderr says
    "Error: authentication required. Run 'agy' to log in, then retry."
  - ``agy models`` fails the same way when unauthenticated
    ("Please sign in to view available models") — that is the login
    check used here (a metadata call, no model quota used).
  - ``--json-schema`` takes a schema string or a file path. No
    ``--add-dir`` is passed: the cloud brain gets no file access.
  - The daemon runs as a systemd --user service in the graphical
    session, so it CAN see the login (verified 2026-12-03:
    ``systemd-run --user agy models`` lists models, while the same
    command over plain SSH says "Please sign in").

The agy binary is found via PATH (``~/.local/bin/agy`` on the
notebook); ``AGY_BIN`` env overrides the path for tests.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import reject_log as _reject_log
from . import schema as _schema
from .errors import (BrainError, BrainNotInstalled, BrainNotLoggedIn,
                     BrainRejected, BrainTimeout)

__all__ = [
    "PROVIDER_NAME", "detect", "check_login", "login_hint", "call_brain",
    "build_prompt",
    "parse_model_label_from_log", "list_models", "model_slug_for_label",
    "last_known_model", "resolve_effective_model",
    "BrainError", "BrainNotInstalled", "BrainNotLoggedIn",
    "BrainTimeout", "BrainRejected",
]

PROVIDER_NAME = "antigravity"
_DEFAULT_TIMEOUT_S = 120
_LOGIN_CHECK_TIMEOUT_S = 30
# The CLI logs this line per invocation (model_config_manager.go):
#   Propagating selected model override to backend: label="Gemini 4 Hydrogen (Medium)"
_MODEL_OVERRIDE_RE = re.compile(
    r'Propagating selected model override to backend: label="([^"]+)"')
_PROBE_PROMPT = "Reply with exactly: OK"
_PROBE_TIMEOUT_S = 90
_MODEL_SLUG_CACHE: dict[str, str] = {}


def detect() -> str | None:
    """Path of the agy CLI, or None if not installed."""
    override = os.environ.get("AGY_BIN")
    if override:
        return override if Path(override).is_file() else None
    return shutil.which("agy")


def login_hint() -> str:
    return "Antigravity is not signed in. Run `agy` (no arguments) to sign in with your Google account, then retry."


def _run_agy(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    agy = detect()
    if agy is None:
        raise BrainNotInstalled(
            "Antigravity CLI (`agy`) is not installed. Install it from "
            "https://antigravity.google/cli/ and sign in once.")
    try:
        return subprocess.run([agy, *args], capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise BrainTimeout(f"agy run timed out after {timeout}s") from exc
    except OSError as exc:
        raise BrainError(f"could not run agy: {exc}") from exc


def check_login(timeout: int = _LOGIN_CHECK_TIMEOUT_S) -> tuple[str, str]:
    """Check whether agy is signed in.

    Returns ("logged_in" | "not_logged_in" | "unknown", detail).
    Mechanism: ``agy models`` is a metadata call that fails fast with
    "Please sign in..." when unauthenticated and succeeds otherwise.
    No model quota is used.
    """
    if detect() is None:
        return "unknown", "agy is not installed"
    try:
        proc = _run_agy(["models"], timeout=timeout)
    except BrainTimeout:
        return "unknown", "agy models timed out"
    except BrainError as exc:
        return "unknown", str(exc)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if "sign in" in combined.lower():
        return "not_logged_in", "agy reports: not signed in"
    if proc.returncode == 0:
        return "logged_in", "agy models listed successfully"
    return "unknown", f"agy models exited {proc.returncode}: {combined.strip()[:200]}"


def parse_model_label_from_log(log_text: str | None) -> str | None:
    """Display label (e.g. ``Gemini 4 Hydrogen (Medium)``) from an agy
    log's ``Propagating selected model override`` line, or None. The
    line appears once per invocation (sometimes repeated); the last
    one wins."""
    if not log_text:
        return None
    matches = _MODEL_OVERRIDE_RE.findall(log_text)
    return matches[-1] if matches else None


def list_models(timeout: int = _LOGIN_CHECK_TIMEOUT_S) -> list[tuple[str, str]]:
    """(slug, display label) pairs from ``agy models`` (tab-separated).
    A metadata call — no model quota is used."""
    proc = _run_agy(["models"], timeout=timeout)
    pairs: list[tuple[str, str]] = []
    for line in (proc.stdout or "").splitlines():
        if "\t" not in line:
            continue
        slug, label = line.split("\t", 1)
        slug, label = slug.strip(), label.strip()
        if slug and label:
            pairs.append((slug, label))
    return pairs


def model_slug_for_label(label: str | None) -> str | None:
    """Slug (e.g. ``gemini-4-hydrogen-medium``) for a display label,
    via a cached ``agy models`` mapping. None when unresolvable —
    the label itself stays the recorded value."""
    if not label:
        return None
    if label in _MODEL_SLUG_CACHE:
        return _MODEL_SLUG_CACHE[label]
    try:
        for slug, lab in list_models():
            _MODEL_SLUG_CACHE[lab] = slug
    except (BrainError, BrainTimeout):
        return None
    return _MODEL_SLUG_CACHE.get(label)


def last_known_model(log_dir: str | Path | None = None) -> str | None:
    """Model label of the most recent cloud call that recorded one
    (cloud-brain.jsonl), or None. Survives daemon restarts; the value
    is what a real call used, never a guess."""
    return _reject_log.last_call_model(log_dir=log_dir)


def resolve_effective_model(
        log_dir: str | Path | None = None,
        timeout: int = _PROBE_TIMEOUT_S) -> tuple[str | None, str | None]:
    """Resolve the model a headless ``agy -p`` call actually uses, by
    running one minimal turn with ``--log-file`` and reading the CLI's
    own override line. Returns (label, slug) or (None, None).

    Costs one tiny turn (~25s) — only used when no previous call has
    recorded a model (e.g. the first identity question after install).
    The probe itself is logged in cloud-brain.jsonl like any call
    (it is a real call, with real quota, however small). Never guesses.
    """
    if detect() is None:
        return None, None
    started = time.monotonic()
    log_fd, log_path = tempfile.mkstemp(prefix="agy-model-probe-",
                                        suffix=".log")
    os.close(log_fd)
    label: str | None = None
    ok = False
    error: str | None = None
    try:
        _run_agy(["-p", _PROBE_PROMPT, "--output-format", "stream-json",
                  "--log-file", log_path, "--print-timeout", "60s"],
                 timeout=timeout)
        ok = True
        try:
            label = parse_model_label_from_log(
                Path(log_path).read_text(errors="replace"))
        except OSError:
            label = None
    except (BrainError, BrainTimeout) as exc:
        error = str(exc)
    except OSError as exc:
        error = str(exc)
    finally:
        try:
            Path(log_path).unlink(missing_ok=True)
        except OSError:
            pass
    _reject_log.log_cloud_call(PROVIDER_NAME, label,
                               time.monotonic() - started, ok,
                               tool=None, error=error,
                               model_slug=model_slug_for_label(label),
                               log_dir=log_dir)
    if label is None:
        return None, None
    return label, model_slug_for_label(label)


def _result_payload(event: dict) -> tuple[object, dict, str | None]:
    """Extract the answer payload from a result event.

    Real agy 1.5.22 shape: ``{"event": "result", "result": {
    "status": "SUCCESS", "response": "<answer JSON string>",
    "structured_output": {<answer object>}, "usage": {...}}}``.
    ``structured_output`` (already a dict) wins — the ``response``
    string is NOT reliably a single JSON object (live streams carry
    two concatenated objects: the streamed answer plus its
    re-serialization, so a whole-string parse fails). Then the
    ``response`` string (parsed via ``_parse_response_text`` by the
    caller), then the inner dict itself (envelope-unwrapped later).
    Older/stub shape: ``{"type": "result", "response": ...}`` — the
    top-level ``"response"``/``"result"`` keys are used as-is.
    """
    inner = event.get("result")
    if isinstance(inner, dict):
        if inner.get("status") == "ERROR" or inner.get("error"):
            return None, {}, str(inner.get("error")
                                 or "agy reported an error")
        usage = inner.get("usage") if isinstance(inner.get("usage"), dict) else {}
        structured = inner.get("structured_output")
        if isinstance(structured, dict):
            return structured, usage, None
        response = inner.get("response")
        if isinstance(response, (dict, str)):
            return response, usage, None
        return inner, usage, None
    return event.get("response", event.get("result")), {}, None


def _extract_result(output: str) -> tuple[dict | None, dict, str | None]:
    """Parse agy output (stream-json NDJSON or single JSON object).

    Returns (tool_call_or_None, usage_dict, error_or_None).

    NDJSON: the answer is the FIRST result event. Real agy 1.5.22
    events use ``"event"`` as the discriminator (``{"event":
    "result", "result": {...}}``); ``"type"`` is kept as a fallback
    for older/stub shapes. ``step_update``/``init`` events are
    progress only and are never taken as the answer (an earlier build
    took the LAST matching event, so a trailing step_update could
    shadow the real result). A dict that lacks the tool-call keys is
    unwrapped one level (``tool_call`` / ``call`` / ``result``
    envelope) before giving up.
    """
    usage: dict = {}
    error: str | None = None
    text = (output or "").strip()
    if not text:
        return None, usage, "empty output from agy"
    # Single JSON object (--output-format json): {status, response, error, usage}
    # — or a lone result event as the whole output.
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            usage = obj.get("usage", {}) if isinstance(obj.get("usage"), dict) else {}
            if obj.get("status") == "ERROR" or obj.get("error"):
                return None, usage, str(obj.get("error") or "agy reported an error")
            if obj.get("event") == "result" or obj.get("type") == "result":
                payload, inner_usage, inner_error = _result_payload(obj)
                if inner_usage:
                    usage = inner_usage
                if inner_error is not None:
                    return None, usage, inner_error
                if isinstance(payload, dict):
                    return _schema.unwrap_envelope(payload), usage, None
                if isinstance(payload, str):
                    parsed, _ignored, err = _parse_response_text(payload)
                    return parsed, usage, err
                return None, usage, "agy response had no result"
            resp = obj.get("response")
            if isinstance(resp, dict):
                return _schema.unwrap_envelope(resp), usage, None
            if isinstance(resp, str):
                parsed, _ignored, err = _parse_response_text(resp)
                return parsed, usage, err
            return None, usage, "agy response had no result"
    except json.JSONDecodeError:
        pass
    # NDJSON stream (stream-json): init -> step_update -> result
    first_result: object = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if isinstance(event.get("usage"), dict):
            usage = event["usage"]
        if event.get("status") == "ERROR" or event.get("error"):
            error = str(event.get("error") or "agy reported an error")
            continue
        if event.get("event") != "result" and event.get("type") != "result":
            # step_update / init / anything else is progress, not the answer.
            continue
        if first_result is None:
            first_result, inner_usage, inner_error = _result_payload(event)
            if inner_usage:
                usage = inner_usage
            if inner_error is not None:
                error = inner_error
    if error is not None:
        return None, usage, error
    if isinstance(first_result, dict):
        return _schema.unwrap_envelope(first_result), usage, None
    if isinstance(first_result, str):
        obj, _ignored, err = _parse_response_text(first_result)
        return obj, usage, err
    return None, usage, "no result event in agy output"


def _parse_response_text(text: str) -> tuple[dict | None, dict, str | None]:
    """Parse a result that arrived as text (strip fences, parse JSON).

    Prose around the object is tolerated (first ``{`` to last ``}``),
    and a one-level envelope (``tool_call``/``call``/``result``) is
    unwrapped. Returns (tool_call_or_None, {}, error_or_None).
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        lines = [ln for ln in lines if not ln.strip().startswith("```")]
        stripped = "\n".join(lines).strip()
    obj, err = _schema.extract_json_object(stripped)
    if err is not None:
        return None, {}, err
    return _schema.unwrap_envelope(obj), {}, None


def _is_auth_error(text: str | None) -> bool:
    if not text:
        return False
    low = text.lower()
    return ("authentication" in low or "sign in" in low
            or "not signed in" in low or "unauthenticated" in low)


def _compact_tools(tools: list[dict] | None) -> list[dict]:
    """OLLAMA_TOOLS-style defs reduced to name/description/parameters."""
    out: list[dict] = []
    for entry in tools or []:
        fn = entry.get("function", {}) if isinstance(entry, dict) else {}
        if not isinstance(fn.get("name"), str):
            continue
        out.append({
            "name": fn["name"],
            "description": fn.get("description", ""),
            "parameters": fn.get("parameters", {}),
        })
    return out


def build_prompt(user_input: str, transcript: str,
                 tools: list[dict] | None, model_label: str | None = None) -> str:
    """Build the chat+work prompt: shape + tool list + conversation.

    The brain does two things. CHAT: a question, a greeting, or a
    question about itself gets a text answer (reply) — the reply is a
    first-class result, shown to the user, and never executes
    anything. WORK: a desktop command gets exactly one tool call.
    ``model_label`` (the label of the model answering, from the last
    recorded call) lets the brain answer "which model are you?"
    correctly for phrasings the daemon's deterministic identity
    answer does not catch; when unknown, the prompt forbids guessing.
    """
    tool_list = _compact_tools(tools)
    if model_label:
        identity = (
            "You are running as Antigravity, Google's agentic AI. "
            f"The model answering this call is {model_label}.")
    else:
        identity = (
            "You are running as Antigravity, Google's agentic AI. "
            "If asked which model you are, say Antigravity — the exact "
            "model name is shown by the daemon, do not guess one.")
    return (
        "You are BuiltinAI, the built-in AI on a CachyOS + Hyprland 0.56.2 "
        "notebook. You understand Korean. You do two things:\n"
        "(1) CHAT — if the user asks a question, greets you, or asks about "
        "yourself, answer in Korean text (a reply).\n"
        "(2) WORK — if the user asks you to do something on the desktop, "
        "return one tool call.\n"
        f"{identity}\n"
        f"{_schema.TOOL_CALL_SHAPE_TEXT}\n"
        "The 12 tools (use their exact parameter names):\n"
        f"{json.dumps(tool_list, ensure_ascii=False)}\n"
        "Rules:\n"
        "- Output ONLY the JSON object, no prose.\n"
        "- One action at a time. If the command needs state first "
        "(e.g. \"이 창\" means the ACTIVE window), return list_windows "
        "first; the daemon runs it and shows you the result, then you "
        "return the next action.\n"
        "- If the request is ambiguous, return a reply asking one short "
        "question instead of guessing.\n"
        "- If the request is outside the tools (deleting files, killing "
        "processes, sudo, changing settings, reloading the compositor, "
        "unlocking the screen, running a shell command), return a reply "
        "refusing in one Korean sentence.\n"
        "- Reply in Korean.\n\n"
        f"User command: {user_input}\n"
        f"Conversation so far:\n{transcript or '(none yet)'}\n"
    )


def call_brain(user_input: str, transcript: str = "",
               tools: list[dict] | None = None,
               model: str | None = None,
               timeout: int = _DEFAULT_TIMEOUT_S,
               log_dir: str | Path | None = None) -> tuple[dict, dict]:
    """Call the Antigravity brain: intent -> one validated tool call.

    Returns (tool_call_dict, usage_dict) where tool_call_dict is
    either {"tool": <name>, "arguments": {...}} or
    {"reply": <short Korean text>}. Raises BrainNotInstalled,
    BrainNotLoggedIn, BrainTimeout, or BrainRejected. The prompt
    carries the user command, the tool list, and tool results only —
    never raw screen content. The call deliberately omits --add-dir,
    so the cloud brain has no file access to the machine.
    usage_dict carries the token counts from the stream plus
    "model" (the display label the call actually used, read from the
    CLI's own log via --log-file) and "model_slug" when resolvable.
    """
    started = time.monotonic()
    # The model actually used is only known AFTER the run (from the
    # CLI log); _account reads this holder so every log line records
    # the measured value. Before the run it holds the requested
    # --model value (or None = CLI default).
    effective = {"model": model, "slug": None}

    def _account(ok: bool, tool: str | None, error: str | None) -> None:
        _reject_log.log_cloud_call(PROVIDER_NAME, effective["model"],
                                   time.monotonic() - started, ok,
                                   tool=tool, error=error,
                                   model_slug=effective["slug"],
                                   log_dir=log_dir)

    if detect() is None:
        _account(False, None, "agy is not installed")
        raise BrainNotInstalled(
            "Antigravity CLI (`agy`) is not installed.")
    status, _detail = check_login()
    if status == "not_logged_in":
        _account(False, None, "not signed in")
        raise BrainNotLoggedIn(login_hint())
    if status == "unknown":
        # Proceed: the brain call itself reports auth failure clearly.
        pass
    prompt = build_prompt(user_input, transcript, tools,
                          model_label=_reject_log.last_call_model(log_dir))
    schema_file = _schema.schema_path()
    log_fd, log_path = tempfile.mkstemp(prefix="agy-call-", suffix=".log")
    os.close(log_fd)
    args = ["-p", prompt, "--output-format", "stream-json",
            "--json-schema", str(schema_file),
            "--print-timeout", f"{timeout}s",
            "--log-file", log_path]
    if model:
        args += ["--model", model]
    try:
        proc = _run_agy(args, timeout=timeout + 30)
    finally:
        try:
            schema_file.unlink(missing_ok=True)
        except OSError:
            pass
    # The model actually used: read it from the CLI's own log. This
    # is the measured value (the stream carries no model field and
    # `agy models` marks no default). Falls back to the requested
    # --model value when the log has no line.
    try:
        label = parse_model_label_from_log(
            Path(log_path).read_text(errors="replace"))
    except OSError:
        label = None
    try:
        Path(log_path).unlink(missing_ok=True)
    except OSError:
        pass
    if label:
        effective["model"] = label
        effective["slug"] = model_slug_for_label(label)
    combined_err = (proc.stderr or "")
    call, usage, error = _extract_result(proc.stdout or "")
    usage = {**usage, "model": effective["model"],
             "model_slug": effective["slug"]}
    if error is not None:
        if _is_auth_error(error) or _is_auth_error(combined_err):
            _account(False, None, "not signed in")
            raise BrainNotLoggedIn(login_hint())
        call_id = _reject_log.log_rejected_answer(
            PROVIDER_NAME, proc.stdout or "", None, [error],
            log_dir=log_dir)
        _account(False, None, error)
        raise BrainError(
            f"agy brain call failed: {error} "
            f"(rejected answer logged to cloud-brain/{call_id}.json)")
    if _is_auth_error(combined_err):
        _account(False, None, "not signed in")
        raise BrainNotLoggedIn(login_hint())
    if call is None:
        call_id = _reject_log.log_rejected_answer(
            PROVIDER_NAME, proc.stdout or "", None,
            ["agy returned no tool call or reply"], log_dir=log_dir)
        _account(False, None, "no tool call or reply returned")
        raise BrainError(
            "agy returned no tool call or reply "
            f"(rejected answer logged to cloud-brain/{call_id}.json)")
    errors = _schema.validate_tool_call(call, tools)
    if errors:
        call_id = _reject_log.log_rejected_answer(
            PROVIDER_NAME, proc.stdout or "", call, errors,
            log_dir=log_dir)
        _account(False, None, "; ".join(errors))
        raise BrainRejected(
            "brain answer failed tool-call validation: " + "; ".join(errors)
            + f" (rejected answer logged to cloud-brain/{call_id}.json)")
    _account(True, call.get("tool"), None)
    return call, usage


def brain_version() -> str | None:
    """agy version string (``agy --version``), or None if not installed."""
    if detect() is None:
        return None
    try:
        proc = _run_agy(["--version"], timeout=15)
    except BrainError:
        return None
    return (proc.stdout or "").strip().splitlines()[0] if proc.stdout else None

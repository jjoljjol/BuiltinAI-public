"""builtinai.cloud_brain.reject_log — keep cloud-brain call records.

Two local-only logs, both under the same directory as actions.jsonl
(``~/.local/share/os-agent/``) and covered by the same .gitignore —
never committed or uploaded:

* ``cloud-brain.jsonl`` — one JSON line per cloud call (provider,
  model, duration, success/failure, tool or error). Accounting, not
  diagnostics. ``model`` is the model the call actually used — the
  display label read from the CLI's own log (``--log-file`` +
  ``Propagating selected model override``), never a guess; the
  config's ``--model`` value is only the fallback when the log has
  no label. ``model_slug`` (e.g. ``gemini-4-hydrogen-medium``) is
  recorded when the label could be resolved against ``agy models``.
* ``cloud-brain/<call_id>.json`` — a rejected brain answer: the raw
  stdout (truncated), the parsed object, and the validation errors.
  When a brain call fails validation or parsing, the raw answer used
  to be discarded, so the next failure was equally opaque. The prompt
  carries only the user command, the tool list, and tool results, so
  the logged output contains no raw screen content. Tool results can
  include window titles (list_windows output) — the same personal
  activity already present in actions.jsonl, which is equally
  gitignored.

Both helpers never raise: logging must not mask the real failure.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["log_rejected_answer", "log_cloud_call", "last_call_model",
           "MAX_RAW_BYTES", "REJECT_DIR_NAME", "CALL_LOG_NAME"]

MAX_RAW_BYTES = 64 * 1024
REJECT_DIR_NAME = "cloud-brain"
CALL_LOG_NAME = "cloud-brain.jsonl"


def _log_dir(log_dir: str | Path | None) -> Path:
    if log_dir is not None:
        return Path(log_dir).expanduser()
    return Path("~/.local/share/os-agent").expanduser()


def log_rejected_answer(provider: str, raw: str | None,
                        parsed: object | None,
                        errors: list[str] | None,
                        call_id: str | None = None,
                        log_dir: str | Path | None = None) -> str:
    """Write a rejected brain answer to the local debug log.

    Returns the call_id, which callers include in the raised error
    message so the file can be found
    (``cloud-brain/<call_id>.json``). Never raises.
    """
    call_id = call_id or f"cb-{uuid.uuid4().hex[:12]}"
    try:
        directory = _log_dir(log_dir) / REJECT_DIR_NAME
        directory.mkdir(parents=True, exist_ok=True)
        record = {
            "call_id": call_id,
            "provider": provider,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "raw_stdout": (raw or "")[:MAX_RAW_BYTES],
            "raw_truncated": len(raw or "") > MAX_RAW_BYTES,
            "parsed": parsed,
            "validation_errors": list(errors or []),
        }
        (directory / f"{call_id}.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8")
    except OSError:
        pass
    return call_id


def log_cloud_call(provider: str, model: str | None,
                   duration_seconds: float, ok: bool,
                   tool: str | None = None, error: str | None = None,
                   model_slug: str | None = None,
                   log_dir: str | Path | None = None) -> None:
    """Append one accounting line per cloud call. Never raises."""
    try:
        directory = _log_dir(log_dir)
        directory.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "provider": provider,
            "model": model,
            "duration_seconds": round(duration_seconds, 1),
            "ok": bool(ok),
            "tool": tool,
            "error": (error or "")[:300] if error else None,
        }
        if model_slug:
            record["model_slug"] = model_slug
        with (directory / CALL_LOG_NAME).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def last_call_model(log_dir: str | Path | None = None) -> str | None:
    """Model label of the most recent SUCCESSFUL cloud call that
    recorded one, or None. Reads cloud-brain.jsonl newest-first; the
    value is what a real call used. Never raises (None on any read
    problem). Failed calls are skipped: a requested model that never
    ran is not evidence of what is used."""
    try:
        path = _log_dir(log_dir) / CALL_LOG_NAME
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("ok") is not True:
            continue
        model = record.get("model")
        if isinstance(model, str) and model:
            return model
    return None

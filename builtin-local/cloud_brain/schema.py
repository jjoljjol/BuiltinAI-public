"""builtinai.cloud_brain.schema — tool-call JSON Schema + validation.

The cloud brain must return a machine-checkable TOOL CALL, not free
text: exactly one of the 12 allowlisted tools plus its arguments, or a
short reply (when the command is ambiguous, refused, or done). The
schema is passed to the provider CLI (--json-schema) and the returned
object is validated again locally before anything is executed. A
non-conforming answer is rejected, never executed.

Validation is stdlib-only (no jsonschema dependency): a small
hand-written checker for the fields the daemon needs. The 12 tool
names here mirror tools.py TOOLS; the test suite asserts they stay
identical.
"""

from __future__ import annotations

import json
from pathlib import Path

__all__ = ["TOOL_NAMES", "TOOL_CALL_SCHEMA", "TOOL_CALL_SHAPE_TEXT",
           "TOOL_CALL_EXAMPLE_JSON", "schema_path", "validate_tool_call",
           "unwrap_envelope", "extract_json_object"]

TOOL_NAMES: tuple[str, ...] = (
    "list_windows",
    "list_workspaces",
    "focus_window",
    "switch_workspace",
    "move_window_to_workspace",
    "move_window_to_monitor",
    "toggle_fullscreen",
    "launch_app",
    "set_volume",
    "set_brightness",
    "toggle_wifi",
    "close_window",
)

TOOL_CALL_SCHEMA: dict = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "BuiltinAI tool call (one action)",
    "type": "object",
    "properties": {
        "tool": {"type": ["string", "null"],
                 "enum": list(TOOL_NAMES) + [None]},
        "arguments": {"type": "object"},
        "reply": {"type": ["string", "null"]},
    },
    "additionalProperties": False,
}

# The required shape, stated verbatim in the prompt text. The provider
# CLI's --json-schema flag is only a second layer: the shape must be
# visible to the model in plain text, not only in a schema file the
# model may never read.
TOOL_CALL_EXAMPLE_JSON = (
    '{"tool": "switch_workspace", "arguments": {"workspace": 3}, '
    '"reply": null}'
)

TOOL_CALL_SHAPE_TEXT = (
    "Required shape — return exactly one JSON object with EITHER:\n"
    "- a tool call: \"tool\" is exactly one of the 12 tool names, "
    "\"arguments\" is an object with that tool's parameters, and "
    "\"reply\" is null; OR\n"
    "- a reply: \"tool\" is null, \"arguments\" is {}, and \"reply\" is "
    "a short Korean sentence (when the command is ambiguous, refused, "
    "or needs no action).\n"
    "Never both, never neither. Never invent a tool, a shell command, "
    "or a hyprctl string.\n"
    "Minimal example (tool call):\n"
    + TOOL_CALL_EXAMPLE_JSON
)


def schema_path(directory: str | Path | None = None) -> Path:
    """Write the schema to a file (for --json-schema) and return the path.

    The provider CLI takes a schema string or a file path; a file avoids
    shell-quoting problems. The file contains only the schema.
    """
    import tempfile

    d = Path(directory) if directory else Path(tempfile.gettempdir())
    path = d / "builtinai-tool-call.schema.json"
    path.write_text(json.dumps(TOOL_CALL_SCHEMA, indent=2),
                    encoding="utf-8")
    return path


def _tool_defs_by_name(tools: list[dict] | None) -> dict[str, dict]:
    """OLLAMA_TOOLS-style defs keyed by tool name. None = no defs."""
    defs: dict[str, dict] = {}
    for entry in tools or []:
        fn = entry.get("function", {}) if isinstance(entry, dict) else {}
        name = fn.get("name")
        if isinstance(name, str):
            defs[name] = fn
    return defs


def _check_arg_types(tool: str, args: dict, params: dict) -> list[str]:
    """Light JSON-type check of arguments against the tool's schema.

    The schema declares integer / string / boolean. A wrong JSON type
    is a rejection (fail closed); the daemon's own validators coerce
    nothing from the cloud path. Note: in Python, bool is an int
    subclass, so booleans are rejected explicitly for integer params.
    """
    errors: list[str] = []
    props = params.get("properties") or {}
    for key, value in args.items():
        spec = props.get(key)
        if not isinstance(spec, dict):
            continue  # unknown-arg error is raised by the caller
        want = spec.get("type")
        if want == "integer" and (not isinstance(value, int)
                                  or isinstance(value, bool)):
            errors.append(f"arguments.{key} must be an integer")
        elif want == "string" and not isinstance(value, str):
            errors.append(f"arguments.{key} must be a string")
        elif want == "boolean" and not isinstance(value, bool):
            errors.append(f"arguments.{key} must be a boolean")
    return errors


def validate_tool_call(obj: object, tools: list[dict] | None = None) -> list[str]:
    """Validate a brain-returned tool call. Returns a list of errors.

    Empty list = valid. ``tools`` is the OLLAMA_TOOLS-style list the
    prompt was built from; when omitted, only the tool name is checked
    against the 12-tool allowlist (no argument checks). This is the
    local re-check after the provider's --json-schema enforcement:
    never trust the cloud output blindly.
    """
    errors: list[str] = []
    if not isinstance(obj, dict):
        return ["tool call is not a JSON object"]
    tool = obj.get("tool")
    reply = obj.get("reply")
    if tool is not None and reply is not None:
        return ["return either a tool call or a reply, not both"]
    if tool is None:
        if not isinstance(reply, str) or not reply.strip():
            return ["return a tool call or a non-empty reply"]
        return []
    if not isinstance(tool, str) or tool not in TOOL_NAMES:
        return [f"tool {tool!r} is not in the 12-tool allowlist"]
    args = obj.get("arguments")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return ["arguments must be an object"]
    defs = _tool_defs_by_name(tools)
    fn = defs.get(tool)
    if fn is None:
        return []
    params = fn.get("parameters") or {}
    props = params.get("properties") or {}
    for key in args:
        if key not in props:
            errors.append(f"arguments.{key} is not a parameter of {tool}")
    for key in params.get("required") or []:
        if key not in args:
            errors.append(f"arguments.{key} is required for {tool}")
    errors.extend(_check_arg_types(tool, args, params))
    return errors


_ENVELOPE_KEYS = ("tool_call", "call", "result")
_REQUIRED_KEYS = ("tool",)


def unwrap_envelope(obj: object) -> object:
    """Unwrap a one-level envelope around a tool call.

    Some brains return the call nested under ``tool_call``/``call``/
    ``result`` instead of at the top level. If ``obj`` already has a
    ``tool`` key it is returned unchanged; otherwise the first inner
    dict under an envelope key that has one is returned. Anything else
    is returned unchanged (validation reports it).
    """
    if not isinstance(obj, dict):
        return obj
    if "tool" in obj or "reply" in obj:
        return obj
    for key in _ENVELOPE_KEYS:
        inner = obj.get(key)
        if isinstance(inner, dict) and ("tool" in inner or "reply" in inner):
            return inner
    return obj


def extract_json_object(text: str) -> tuple[dict | None, str | None]:
    """Parse text as a JSON object, tolerating prose around it.

    First tries the whole text; on failure, tries the substring from
    the first ``{`` to the last ``}`` (a brain answer wrapped in prose
    or fences still yields its object); finally tries each line in
    turn (a live agy ``response`` string can carry two concatenated
    JSON objects — the streamed answer plus its re-serialization — so
    neither the whole text nor the first-to-last-brace span parses,
    but the first line is a valid object). Returns (obj_or_None,
    error_or_None). The object is NOT validated here — callers run
    ``validate_tool_call`` on it.
    """
    stripped = (text or "").strip()
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start < 0 or end <= start:
            return None, "brain answer contains no JSON object"
        try:
            obj = json.loads(stripped[start:end + 1])
        except json.JSONDecodeError:
            for line in stripped.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                break
            else:
                return None, ("brain answer is not JSON: "
                              "no line parses as a JSON object")
    if not isinstance(obj, dict):
        return None, "brain answer is not a JSON object"
    return obj, None

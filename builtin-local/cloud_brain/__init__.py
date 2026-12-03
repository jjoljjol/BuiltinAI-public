"""BuiltinAI cloud brain package (v0.2) — Antigravity first.

The daemon talks to a cloud brain exactly like it talks to the local
Ollama model: one brain round returns either a single tool call (one
of the 12 allowlisted tools + arguments) or a short reply. CHAT and
WORK are both first-class: a question or greeting gets a text answer
(shown to the user, never executed), a desktop command gets a tool
call. The daemon executes tool calls only through gate.py — the cloud
brain never runs anything directly and never bypasses the gate. The
model actually used is recorded per call (read from the CLI's own
log, never guessed) and reported in the result, the status file, and
the call log.

Provider modules (``antigravity`` today; Codex/Claude follow the
same D27 order as DryLab) expose the same surface: ``detect``,
``check_login``, ``login_hint``, ``call_brain``, ``build_prompt``.
The app NEVER reads, copies, or stores provider OAuth tokens; login
happens in the provider's own flow.
"""

from __future__ import annotations

from . import antigravity
from .antigravity import (PROVIDER_NAME, build_prompt, call_brain,
                          check_login, detect, last_known_model,
                          login_hint, resolve_effective_model)
from .errors import (BrainError, BrainNotInstalled, BrainNotLoggedIn,
                     BrainRejected, BrainTimeout)
from .schema import TOOL_NAMES, validate_tool_call

__all__ = [
    "antigravity",
    "PROVIDER_NAME", "build_prompt", "call_brain", "check_login",
    "detect", "last_known_model", "login_hint",
    "resolve_effective_model",
    "TOOL_NAMES", "validate_tool_call",
    "BrainError", "BrainNotInstalled", "BrainNotLoggedIn",
    "BrainRejected", "BrainTimeout",
]

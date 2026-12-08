"""builtinai.cloud_brain.errors — shared brain-call errors.

Every provider module raises these (imported, not re-defined) so the
daemon's fallback chain treats all providers the same.
"""

from __future__ import annotations

__all__ = ["BrainError", "BrainNotInstalled", "BrainNotLoggedIn",
           "BrainTimeout", "BrainRejected"]


class BrainError(RuntimeError):
    """A brain call failed (base class)."""


class BrainNotInstalled(BrainError):
    """The provider CLI is not installed."""


class BrainNotLoggedIn(BrainError):
    """The provider CLI is installed but not signed in."""


class BrainTimeout(BrainError):
    """The brain call exceeded its time limit."""


class BrainRejected(BrainError):
    """The brain's answer did not validate as a tool call."""

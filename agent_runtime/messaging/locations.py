"""Where messaging keeps its machine-local state under the store root (``messaging/``): chat bindings, allowed
operators and the last refused senders, one JSON file each.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "messaging_bindings_dir",
    "messaging_dir",
    "messaging_operators_dir",
    "messaging_refused_dir",
    "messaging_turns_dir",
]


def messaging_dir() -> Path:
    """Messaging platforms' machine-local state (p10-messaging §2.3): bindings and operators, never a session."""

    return install_roots.store_root() / "messaging"


def messaging_bindings_dir() -> Path:
    """One JSON file per platform chat/thread: the persona instance it POINTS AT (``messaging/bindings.py``)."""

    return messaging_dir() / "bindings"


def messaging_operators_dir() -> Path:
    """One JSON file per platform user allowed to talk to the runtime (``messaging/operators.py``)."""

    return messaging_dir() / "operators"


def messaging_refused_dir() -> Path:
    """One JSON file per platform: the last refused senders, so the console can offer Allow (``messaging/refused.py``)."""

    return messaging_dir() / "refused"


def messaging_turns_dir() -> Path:
    """One JSON file per platform message whose reply has not reached its platform yet (``platforms/owner_turns.py``)."""

    return messaging_dir() / "turns"

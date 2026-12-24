"""Where messaging keeps its machine-local state under the store root (``messaging/``): the agents' bots and the messages an
external gateway sent, one JSON file each.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "messaging_bots_dir",
    "messaging_dir",
    "messaging_turns_dir",
]


def messaging_dir() -> Path:
    """Messaging platforms' machine-local state: never a session."""

    return install_roots.store_root() / "messaging"


def messaging_bots_dir() -> Path:
    """One JSON file per bot: whose it is, whether it answers and who may write to it (``platforms/bots.py``)."""

    return messaging_dir() / "bots"


def messaging_turns_dir() -> Path:
    """The messages an external gateway sent, by their id (``upstream_gateway/channel_turns.py``)."""

    return messaging_dir() / "turns"

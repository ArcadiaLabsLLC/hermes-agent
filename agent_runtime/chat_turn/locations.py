"""Where a chat turn keeps its files under the store root: accept receipts, the busy-root send
queue, each chat's scratch folder and the steer inboxes.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots
from agent_runtime.store import MISSION_CHAT_STEER_DIRNAME

__layer__ = "models"

__all__ = [
    "chat_folder",
    "CHAT_FOLDERS_DIRNAME",
    "MISSION_CHAT_STEER_DIRNAME",
]


#: Parent of every chat's scratch folder (naming-map ruling 5,
#: ``docs/agent-runtime-harness/archive/chat-folder-in-namespace-2026-10-26.md`` §2.1).
CHAT_FOLDERS_DIRNAME = "chat_folders"


def chat_folder(instance_id: str, session_id: str, *, root: Path | None = None) -> Path:
    """``<store_root>/chat_folders/<persona_instance_id>/<chat_session_id>`` — a path, never created here.

    ``root`` is a store root the caller already holds (the conversation service's); ``None`` resolves it.
    """

    base = install_roots.store_root() if root is None else Path(root)
    return base / CHAT_FOLDERS_DIRNAME / install_roots.safe_path_token(instance_id) / install_roots.safe_path_token(session_id)

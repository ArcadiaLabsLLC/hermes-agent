"""Where a chat turn keeps its files under the store root: accept receipts, the busy-root send
queue, each chat's scratch folder, the steer inboxes and the patch diffs.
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
    "patch_diffs_archive_dir",
    "patch_diffs_dir",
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


def patch_diffs_dir() -> Path:
    """The unified diff a patch tool call produced, one ``.diff`` file per call.

    Written at the agent_runtime trace boundary (never by the tools layer, which
    is upstream-shared and runs in contexts with no store). The TRACE carries
    only this file's PATH — the diff body never rides a frame, so the operator's
    viewer reads it locally at view time and nothing is shipped anywhere."""
    return install_roots.store_root() / "patch_diffs"


def patch_diffs_archive_dir() -> Path:
    """Retention target for :func:`patch_diffs_dir`: diffs evicted from the live
    dir MOVE here, same archive-never-delete discipline as
    :func:`prompt_observability_archive_dir` and with the same unbounded archive
    side. A trace row whose diff was archived renders its viewer affordance
    disabled (the path no longer resolves) — honest by construction."""
    return install_roots.store_root() / "patch_diffs_archive"

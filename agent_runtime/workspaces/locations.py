"""Where the workspaces feature keeps its files under the store root: each workspace's repo-slot document and the
worktrees seen cut from a slot's folder on this machine.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "slot_worktrees_path",
    "workspace_slots_dir",
    "workspace_slots_path",
]


def workspace_slots_dir() -> Path:
    """The repo-slot documents (build plan §3.1): beside the workspace records, never inside them."""

    return install_roots.store_root() / "workspace_slots"


def workspace_slots_path(workspace_id: str) -> Path:
    """One workspace's slot document, keyed by the workspace's path token (the WORKSPACE_SLOTS family)."""

    return workspace_slots_dir() / f"{install_roots.safe_path_token(workspace_id)}.json"


def slot_worktrees_path(workspace_id: str, slot: str) -> Path:
    """The git worktrees seen cut from one repo slot's folder on THIS machine (RT-WORKTREE-RECORDED-ON-SLOT).

    ``workspace_id`` is the workspace whose slot document declares the slot. Machine-local like the slot fill it
    describes: never synced.
    """

    return install_roots.store_root() / "slot_worktrees" / install_roots.safe_path_token(workspace_id) / f"{install_roots.safe_path_token(slot)}.json"

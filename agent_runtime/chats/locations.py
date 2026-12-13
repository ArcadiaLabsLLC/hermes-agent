"""Where the chats feature keeps its files under the store root: persona chat mint receipts, each workspace's
shared chat store and its export cursors and fold offsets, and the chat lane's lease folder.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "PERSONA_CHAT_LEASES_DIRNAME",
    "persona_chat_mint_receipt_path",
    "persona_chat_mint_receipts_dir",
    "workspace_chat_export_path",
    "workspace_chat_exports_dir",
    "workspace_chat_fold_path",
    "workspace_chat_store_home",
    "workspace_chat_store_path",
]


def persona_chat_mint_receipts_dir() -> Path:
    """Durable idempotency receipts for server-minted persona chat roots."""
    return install_roots.store_root() / "persona_chat_mint_receipts"


def persona_chat_mint_receipt_path(key_digest: str) -> Path:
    return persona_chat_mint_receipts_dir() / f"{install_roots.safe_path_token(key_digest)}.json"


def workspace_chat_exports_dir() -> Path:
    """Every workspace's shared-chat export cursors (RT-WS-ABSORB-CONTENT-DOC): machine-local, never synced."""

    return install_roots.store_root() / "workspace_chat_exports"


def workspace_chat_export_path(workspace_id: str, session_id: str) -> Path:
    """One chat's export cursor into a workspace's chats folder."""

    return workspace_chat_exports_dir() / install_roots.safe_path_token(workspace_id) / f"{install_roots.safe_path_token(session_id)}.json"


def workspace_chat_store_home(workspace_id: str) -> Path:
    """The folder holding a workspace's SHARED chat store, shaped like a Hermes profile home so upstream's
    store door opens its ``state.db`` unchanged: never a chat head."""

    return install_roots.store_root() / "workspace_chats" / install_roots.safe_path_token(workspace_id)


def workspace_chat_store_path(workspace_id: str) -> Path:
    """A workspace's SHARED chat store file, folded from its chats folder: never a chat head."""

    return workspace_chat_store_home(workspace_id) / "state.db"


def workspace_chat_fold_path(workspace_id: str) -> Path:
    """The fold's per-file byte offsets for one workspace's chats folder (machine-local, never synced)."""

    return install_roots.store_root() / "workspace_chat_fold" / f"{install_roots.safe_path_token(workspace_id)}.json"


#: The chat lane's per-root lease files (``persona_chat_continuity.lease``) and live-turn steer
#: inboxes (``mission_chat_steer``): rewritten on every operator turn and read by no projection
#: section, so the core cache's exclusion set imports both (RT-CORE-CACHE-CONVERGENCE-CENSUS).
PERSONA_CHAT_LEASES_DIRNAME = "persona_chat_leases"

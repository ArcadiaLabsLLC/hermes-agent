"""Where a chat keeps its own folder under the store root.

The names only: which of them a chat works in is ``engine.chat_folder_choice``'s to say, since a chat that began before
the short names keeps the folder it has.
"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "CHAT_FOLDERS_DIRNAME",
    "chat_folder",
    "files_to_delete",
    "former_chat_folder",
    "short_names_since_path",
]


#: Parent of every chat's folder.
CHAT_FOLDERS_DIRNAME = "chat_folders"
#: In it, the parent of the short ones. No agent's id: those begin with ``personainst_``.
_SHORT = "c"


def chat_folder(session_id: str) -> Path:
    """``<store_root>/chat_folders/c/<26 letters and digits>``, a path, never created here: 130 bits of the whole chat
    id, so no two chats have the same one, and as long for every agent. Windows starts no program in a folder whose path
    is longer than 258 characters, and an agent's id stood in the former name twice."""

    # MUTATION: digest the id's first 120 characters and test_no_later_chat_joins_a_shared_folder reddens.
    name = base64.b32encode(hashlib.sha256(session_id.encode()).digest()).decode("ascii")[:26].lower()
    return install_roots.store_root() / CHAT_FOLDERS_DIRNAME / _SHORT / name


def former_chat_folder(instance_id: str, session_id: str) -> Path:
    """``<store_root>/chat_folders/<persona_instance_id>/<chat_session_id>``: where a chat worked before the short
    names, each id cut at 120 characters."""

    token = install_roots.safe_path_token
    return install_roots.store_root() / CHAT_FOLDERS_DIRNAME / token(instance_id) / token(session_id)


def files_to_delete() -> Path:
    """One small file for each chat whose files are being deleted, its text the chat's whole id."""

    return install_roots.store_root() / CHAT_FOLDERS_DIRNAME / ".to-delete"


def short_names_since_path() -> Path:
    """When this account's chats began to get short names, in seconds since 1970."""

    return install_roots.store_root() / CHAT_FOLDERS_DIRNAME / ".short-names-since"

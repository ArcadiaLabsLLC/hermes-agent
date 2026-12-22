"""The turn records on disk of chats held before the session owner ran them: one file per chat session, read only."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.store import TURN_JOURNAL_DIRNAME, read_turn_journal as _read_session_map, turn_journal_files as _iter_session_files  # noqa: F401 (reads import it here)
from agent_runtime.vocabulary import safe_assignment_text


__layer__ = "stores"


# ---------------------------------------------------------------------------
# Storage layout (one file per chat session)
# ---------------------------------------------------------------------------
# Each chat session owns exactly one file
#   ``mission_chat_turns/<safe_session_key>.json``
# holding that session's ``{client_message_id: record}`` map.
_STORE_DIR_NAME = TURN_JOURNAL_DIRNAME
_ARCHIVE_DIR_NAME = "mission_chat_turns_archive"
_SESSION_FILE_SUFFIX = ".json"
# Filename scheme: a sanitized, human-readable prefix of the session key plus a
# sha256 suffix so long/odd session ids stay filesystem-safe AND collision-free
# (two keys with the same sanitized prefix still get distinct files). 80 + 1 +
# 12 + 5 (".json") = 98 chars keeps us well under the Windows MAX_PATH budget
# for any sane runtime root.
_SESSION_KEY_PREFIX_MAX = 80
_SESSION_KEY_HASH_LEN = 12


def _root_busy(record: dict[str, Any]) -> bool:
    """Whether a turn holds the record's chat root lease now; a probe that fails reads as busy."""

    root = safe_assignment_text(record.get("root_chat_session_id") or record.get("active_session_id"), limit=240)
    if not root:
        return False
    try:
        from agent_runtime.chats import chat_root_is_busy

        return chat_root_is_busy(root, probe_owner="journal-read")
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Paths + per-file I/O
# ---------------------------------------------------------------------------


def _store_dir() -> Path:
    return roots.store_root() / _STORE_DIR_NAME


def _archive_dir() -> Path:
    return roots.store_root() / _ARCHIVE_DIR_NAME


def _session_filename_stem(session_key: str) -> str:
    """Deterministic, filesystem-safe, collision-free file stem for a session.

    A sanitized prefix keeps the file human-recognizable; a sha256 suffix over
    the exact (already length-bounded) session key guarantees two keys that
    sanitize to the same prefix still land in distinct files.
    """

    sanitized = "".join(
        ch if (ch.isalnum() or ch in "_.-") else "_" for ch in session_key
    ).strip("._-")[:_SESSION_KEY_PREFIX_MAX]
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:_SESSION_KEY_HASH_LEN]
    return f"{sanitized or 'session'}_{digest}"


def _session_file_path(session_key: str) -> Path:
    return _store_dir() / f"{_session_filename_stem(session_key)}{_SESSION_FILE_SUFFIX}"


def _read_session(session_key: str) -> dict[str, Any]:
    """Read one session journal."""
    return _read_session_map(_session_file_path(session_key))


def session_journal_bytes(session_key: str) -> bytes:
    """One session's journal file as stored, ``b""`` when absent or unreadable.

    What :func:`_read_session` parses, for a reader that keys a memo on the journal's
    exact content (``persona_chat_history.curation_memo``'s per-chat memo, w1122f-agentlist).
    """
    try:
        return _session_file_path(session_key).read_bytes()
    except OSError:
        return b""


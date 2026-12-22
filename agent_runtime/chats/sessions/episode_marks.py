"""A chat row as the owner check reads it: the stored session row, plus whether its chat was opened by a
Lens Episode before chats recorded owners.

A Lens Episode's forged opening turn carries ``lens_episode:<id>`` on its chat's first user row. Chats minted
since ownership record ``lens_monitor_id`` (and the monitor's owner) in their metadata; an older one carries
only the marker, and with no owner :func:`~agent_runtime.chats.sessions.conversation_owner.session_client_scope`
would read it as an ordinary untagged chat, open to every scoped account. So every row the owner check reads
comes through here, and an owner-less independent chat whose root opens with the marker is flagged
(:data:`~agent_runtime.chats.sessions.conversation_owner.LENS_EPISODE_MARKED`), which the check reads as
operator-only. No row is rewritten (owner 2026-12-20, row
``RT-PKG-AN-OLD-LENS-EPISODE-CHAT-FAILS-CLOSED-WITHOUT-A-BOOT-MIGRATION``).
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

from agent_runtime.chats.sessions.continuation_owner import settle_owner_facts
from agent_runtime.chats.sessions.conversation_owner import LENS_EPISODE_MARKED, session_client_scope
from agent_runtime.upstream_doors import session_db_read_all, session_record_row
from agent_runtime.vocabulary import LENS_EPISODE_FINISH_REASON_PREFIX

__layer__ = "stores"

__all__ = ["mark_lens_episodes", "owner_row", "stored_chat_audience"]

#: SQLite's default bound-parameter ceiling is 999; a directory page stays well under one chunk.
_CHUNK = 500


def owner_row(db: Any, session_id: str) -> dict | None:
    """The stored row of *session_id* for an owner check, flagged when an old Lens Episode opened it."""
    row = session_record_row(db, session_id)
    if row is not None:
        mark_lens_episodes(db, [row])
    return row


def stored_chat_audience(db: Any, session_id: str) -> tuple[bool, str | None]:
    """Whether *db* holds *session_id*'s row, and the chat's audience as the owner check reads it
    (:func:`~agent_runtime.chats.sessions.conversation_owner.session_client_scope` of :func:`owner_row`)."""
    row = owner_row(db, session_id)
    return (False, None) if row is None else (True, session_client_scope(row))


def mark_lens_episodes(db: Any, rows: Iterable[dict]) -> None:
    """Settle, in place, whose each row is before an owner check: a continuation's origin
    (:func:`~agent_runtime.chats.sessions.continuation_owner.settle_owner_facts`), then the flag on each row whose
    chat an owner-less old Lens Episode opened (one read per chunk)."""
    rows = list(rows)
    settle_owner_facts(db, rows)
    roots: dict[str, list[dict]] = {}
    for row in rows:
        root = _unowned_independent_root(row)
        if root is not None:
            roots.setdefault(root, []).append(row)
    ids = list(roots)
    for start in range(0, len(ids), _CHUNK):
        chunk = ids[start:start + _CHUNK]
        marks = ",".join("?" * len(chunk))
        for session_id, finish_reason in session_db_read_all(db, (
            "SELECT session_id, finish_reason FROM messages WHERE id IN ("
            f" SELECT MIN(id) FROM messages WHERE role='user' AND session_id IN ({marks}) GROUP BY session_id)"
        ), tuple(chunk)):
            if isinstance(finish_reason, str) and finish_reason.startswith(LENS_EPISODE_FINISH_REASON_PREFIX):
                for row in roots.get(session_id, ()):
                    row[LENS_EPISODE_MARKED] = True


def _unowned_independent_root(row: Any) -> str | None:
    """The chat root whose first message decides, for an independent chat with no owner fact at all."""
    if not isinstance(row, Mapping):
        return None
    config = row.get("model_config") or {}
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError:
            return None
    if not isinstance(config, Mapping):
        return None
    if any(key in config for key in ("lens_monitor_id", "peer_install_id")) or config.get("client_scope") is not None:
        return None
    root = config.get("mission_chat_root_id") or row.get("id")
    if not isinstance(root, str) or not root:
        return None
    # A compression child carries its root's id but not the independent flag (compression_metadata): the
    # root's first message decides for it too.
    return root if root != row.get("id") or config.get("independent_conversation") else None

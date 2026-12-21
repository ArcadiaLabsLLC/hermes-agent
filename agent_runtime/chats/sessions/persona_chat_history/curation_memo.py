"""The per-chat curation memo: one chat's curated transcript, kept under a digest of everything curation reads.

Separate because it is a cache with its own key and its own bound, apart from
the curation it spares (:func:`curation._safe_curated_messages` asks it first
and fills it after).
"""

from __future__ import annotations

import hashlib
from typing import Any

from agent_runtime.vocabulary import safe_assignment_text

__layer__ = "stores"
__all__ = [
    "_CURATION_MEMO",
    "_curation_memo_key",
]


# ── the per-chat curation memo (RT-FU-THE-AGENT-LIST-REBUILD-RE-READS-EVERY-CHAT-WORD-BY-WORD-EACH-TIME) ──
#
# Every roster build curates every stored row of every listed chat, though the frame keeps
# recency pointers and a 40-row tail: an unchanged chat paid the whole curation again on each
# build. The memo keeps one chat's curated answer under a digest of EVERYTHING the curation
# reads, so a chat whose rows, journal or settings moved by one byte is curated afresh:
#
# * the stored rows exactly as ``_read_raw_messages`` returned them (read on every call — the
#   key is never a counter or a timestamp that could miss an in-place rewrite);
# * the turn journal's file bytes for the chat AND for every ``history_source_session`` it
#   inherits records from, which hold each turn's state and its live ``elements`` (a turn in
#   flight rewrites its journal file as it streams, so a mid-turn change moves the key);
# * the native tip and the archived message ids ``history_turn_records`` filters by;
# * ``preview``, the redaction mode and the local-llama gate ``markers._is_local_llama_provider`` asks.
#
# A hit hands back a deep copy, so no reader can edit the memo through its answer.

#: Chats kept; above it the least recently used chat is dropped (the roster lists 50).
_CURATION_MEMO_CHATS = 256


class _CurationMemo:
    def __init__(self, capacity: int) -> None:
        import threading
        from collections import OrderedDict

        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, bool], tuple[bytes, Any]] = OrderedDict()
        self._capacity = capacity

    def get(self, session_id: str, key: tuple[bytes, bool]) -> Any:
        import copy

        with self._lock:
            entry = self._entries.get((session_id, key[1]))
            if entry is None or entry[0] != key[0]:
                return None
            self._entries.move_to_end((session_id, key[1]))
            value = entry[1]
        return copy.deepcopy(value)

    def put(self, session_id: str, key: tuple[bytes, bool], value: Any) -> None:
        import copy

        stored = copy.deepcopy(value)
        with self._lock:
            self._entries[(session_id, key[1])] = (key[0], stored)
            self._entries.move_to_end((session_id, key[1]))
            while len(self._entries) > self._capacity:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_CURATION_MEMO = _CurationMemo(_CURATION_MEMO_CHATS)


def _curation_memo_key(session_db: Any, session_id: str, raw_messages: Any, *, preview: bool) -> tuple[bytes, bool] | None:
    """``(digest, preview)`` over everything :func:`_safe_curated_messages` reads, or ``None`` (no memo)."""

    from agent_runtime.chat_turn import newest_mission_chat_turn_record, session_journal_bytes
    from agent_runtime.runtime_config import redaction_observe_enabled
    from agent_runtime.chats.sessions.persona_chat_history.history_evidence import history_source_sessions
    from agent_runtime.install_roots import runs_here

    session_key = safe_assignment_text(session_id, limit=240)
    if not session_key or not isinstance(raw_messages, list):
        return None
    digest = hashlib.blake2b(digest_size=32)

    def feed(label: str, value: Any) -> None:
        data = value if isinstance(value, bytes) else repr(value).encode("utf-8", "surrogatepass")
        digest.update(label.encode() + len(data).to_bytes(8, "little") + data)

    # MUTATION: drop this feed and test_a_chats_new_row_shows_through_the_curation_memo reddens.
    feed("rows", raw_messages)
    feed("preview", bool(preview))
    feed("redaction", redaction_observe_enabled())
    feed("llama", runs_here("agent_runtime.local_llm.manager"))
    # The newest record with no ended word reads ``executing`` or ``interrupted`` off the chat's root lease.
    feed("newest", (newest_mission_chat_turn_record(session_id=session_key) or {}).get("state"))
    sources: list[str] = []
    from agent_runtime.chats.sessions import session_store_reads
    if session_store_reads.is_store(session_db):
        tip = session_store_reads.resume_tip(session_db, session_id)
        feed("tip", tip)
        feed("archived", sorted(str(value) for value in session_store_reads.archived_history_message_ids(session_db, tip)))
        sources = history_source_sessions(session_db, session_id)
    for source in [session_key, *sources]:
        # MUTATION: drop this feed and test_a_turns_new_element_shows_through_the_curation_memo_mid_turn reddens.
        feed("journal:" + str(source), session_journal_bytes(safe_assignment_text(source, limit=240) or ""))
    return digest.digest(), bool(preview)

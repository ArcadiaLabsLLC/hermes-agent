"""The turns the session owner runs now, each with what its chat's own row says of it: the agent, the title, the model
and the message that started it.

The owner names the chats (``store.owner_work``); the rest is one read of the store each chat lives in. Nothing is
kept here. A chat whose store does not read is still a running turn, with less said about it.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import time
from typing import Any

from agent_runtime.running_work.running.rows import bounded_operator_text
from agent_runtime.store import OwnerChat, OwnerWork, chat_of_session_key, owner_profile_home, owner_work
from agent_runtime.vocabulary import safe_assignment_token

__layer__ = "stores"
__all__ = ["OwnerTurn", "chats_a_turn_ended_in", "owner_turns", "recorded_agent"]


@dataclass(frozen=True, slots=True)
class OwnerTurn:
    """``turn_id`` is the submission id its message carries (the admission's own where that is no plain word)."""

    chat: OwnerChat
    session_id: str
    turn_id: str
    admission_id: str = ""
    instance_id: str = ""
    persona_id: str = ""
    title: str = ""
    route: dict[str, str] | None = None
    started: float | None = None
    #: The id its message was sent under, as sent.
    submission_id: str = ""


def owner_turns() -> tuple[tuple[OwnerTurn, ...], bool]:
    """``(the owner's running turns, whether it answered)``."""

    work: OwnerWork = owner_work()
    return tuple(_turn(chat, at) for at, chat in enumerate(work.chats)), work.answered


def recorded_agent(session_key: str) -> tuple[str, str] | None:
    """``(persona id, instance id)`` the chat of an owner's session key records; None for any other key or chat."""

    profile, session = chat_of_session_key(session_key)
    if not profile:
        return None
    try:
        with _store(owner_profile_home(profile)) as conn:
            row = conn.execute("SELECT model_config FROM sessions WHERE id=?", (session,)).fetchone()
        config = _stamp(row and row[0])
    except (OSError, ValueError, sqlite3.Error):
        return None
    named = str(config.get("persona_id") or ""), str(config.get("persona_instance_id") or "")
    return named if all(named) else None


def chats_a_turn_ended_in(turn_id: str) -> tuple[str, ...]:
    """The chats whose turn ``turn_id`` (a row's id: its submission's, or its admission's) the owner ran to its end.
    A store that does not read answers nothing."""

    from agent_runtime.store import owner_homes

    chats: list[str] = []
    for home in owner_homes():
        try:
            with _store(home) as conn:
                rows = conn.execute(
                    "SELECT s.id, s.model_config FROM session_admissions a JOIN sessions s ON s.id=a.target_session_id "
                    "WHERE ? IN (a.request_id, a.admission_id) AND a.status IN ('terminal','unknown')",
                    (turn_id,)).fetchall()
            chats += [str(_stamp(config).get("mission_chat_root_id") or chat) for chat, config in rows]
        except (OSError, ValueError, sqlite3.Error):
            continue
    return tuple(chats)


def _store(home: Path) -> Any:
    from sqlite_support import read_only_db_uri

    return closing(sqlite3.connect(read_only_db_uri(home / "state.db"), uri=True, timeout=1.0))


def _stamp(raw: Any) -> dict[str, Any]:
    config = json.loads(raw or "{}")
    return config if isinstance(config, dict) else {}


def _turn(chat: OwnerChat, at: int) -> OwnerTurn:
    # The owner's clock, to the tenth: what stands until the turn's first row is written.
    counted = None if chat.elapsed is None else time.time() - chat.elapsed
    unread = OwnerTurn(chat, chat.session_id, chat.session_id or f"{chat.profile}-{at}", started=counted)
    if not chat.session_id:  # a side question names no chat
        return unread
    try:
        with _store(chat.home) as conn:
            row = conn.execute("SELECT title, model_config FROM sessions WHERE id=?", (chat.session_id,)).fetchone()
            # Messages that waited together run as one turn: the first names it, to the owner and to the app.
            # MUTATION: take the newest and the row of such a turn matches no message and no Stop.
            merged = conn.execute("SELECT admission_id, request_id, transcript_mark FROM session_admissions WHERE "
                                  "target_session_id=? AND status='started' ORDER BY seq", (chat.session_id,)).fetchall()
            turn = merged[0] if merged else None
            first = conn.execute("SELECT timestamp FROM messages WHERE session_id=? AND id>? ORDER BY id LIMIT 1",
                                 (chat.session_id, turn[2])).fetchone() if turn else None
        config = _stamp(row and row[1])
    except (OSError, ValueError, sqlite3.Error):
        return unread
    ran = config.get("gateway_runtime")  # the chat's last route: not this turn's after a switch
    provider = bounded_operator_text(ran.get("provider"), limit=120) if isinstance(ran, dict) else ""
    # MUTATION: skip the comparison and a turn on a newly picked model names the one before it.
    route = {"provider": provider, "model": chat.model} if provider and ran.get("model") == chat.model else None
    admission = turn[0] if turn else ""
    # A notice merged ahead of a person's message has no plain word for its id.
    request = next((sent for _, sent, _ in merged if sent and safe_assignment_token(sent) == sent), "")
    return OwnerTurn(
        chat, str(config.get("mission_chat_root_id") or chat.session_id),
        request or admission or chat.session_id,
        admission, str(config.get("persona_instance_id") or ""), str(config.get("persona_id") or ""),
        str((row and row[0]) or ""), route, first[0] if first else counted, turn[1] if turn else "")

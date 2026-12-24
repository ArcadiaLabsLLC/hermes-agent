"""The turns the session owner runs now, each with what its chat's own row says of it: the agent, the title, the model
and the message that started it.

The owner names the chats (``store.owner_work``); the rest is one read of the store each chat lives in. Of a running
turn nothing is kept; the ended ones of a store stay until its files move (:data:`_kept`). A chat whose store does not
read is still a running turn, with less said about it.
"""
from __future__ import annotations

from collections.abc import Iterable
from contextlib import closing
from collections import Counter
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any

from agent_runtime.vocabulary import bounded_operator_text, register_process_state
from agent_runtime.store import OwnerChat, OwnerWork, chat_of_session_key, owner_profile_home, owner_work, turn_name

__layer__ = "stores"
__all__ = ["OwnerTurn", "chats_a_turn_ended_in", "ended_owner_turns", "owner_turns", "recorded_agent",
           "sent_admission", "told_apart"]


_Ended = tuple["OwnerTurn", str, float]
#: Each store's ended turns as last read, ``home -> (its files as they were, since, limit, turns)``, for every reader and
#: whole: who may see one, and whether it is too old by now, is asked each time.
_kept: dict[Path, tuple[tuple, float, int, list[_Ended]]] = {}
register_process_state(__name__, _kept.clear, holds=("_kept",))
#: A file written this lately may be written again within one tick of its clock, and look the same.
_SETTLED_NS = 1_000_000_000


@dataclass(frozen=True, slots=True)
class OwnerTurn:
    """``turn_id`` is the submission id its message carries (the admission's own where that is no plain word, as
    ``work:…``); ``submission_id`` that id as it was sent."""

    chat: OwnerChat
    session_id: str
    turn_id: str
    admission_id: str = ""
    instance_id: str = ""
    persona_id: str = ""
    title: str = ""
    route: dict[str, str] | None = None
    started: float | None = None
    submission_id: str = ""
    automated: bool = False  # the owner sent it itself: a goal's next turn, a finished process


def ended_owner_turns(*, since: float, limit: int) -> list[_Ended]:
    """``(turn, how it ended, when)`` of the owner's turns that ended after ``since``, newest first, ``limit`` at most:
    read off its admissions, so an owner that is gone or was started again says the same. A turn that answered several
    messages is the first one's. A store that does not read answers nothing."""

    from agent_runtime.store import owner_homes

    ended: list[_Ended] = []
    homes = owner_homes()
    for gone in {*_kept} - {*homes}:
        _kept.pop(gone, None)
    for home in homes:
        try:
            ended += _ended_of(home, since, limit)
        except (OSError, ValueError, sqlite3.Error):
            _kept.pop(home, None)
    return sorted(ended, key=lambda item: item[2], reverse=True)[:limit]


def told_apart(running: Iterable[OwnerTurn], ended: Iterable[OwnerTurn]) -> tuple[list[OwnerTurn], list[OwnerTurn]]:
    """Both, with no id on two rows: a message's id is its sender's, so two chats may hold the same one, and a Stop by
    it would reach the wrong agent's turn. A turn goes by its admission's id where its own is another's too; a running
    one keeps its own beside ended ones."""

    running, ended = list(running), list(ended)
    live, every = Counter(turn.turn_id for turn in running), Counter(turn.turn_id for turn in (*running, *ended))

    def named(turn: OwnerTurn, shared: Counter[str]) -> OwnerTurn:
        # MUTATION: keep the id and test_every_agent_of_the_account finds, and stops, another agent's turn.
        return replace(turn, turn_id=turn.admission_id) if turn.admission_id and shared[turn.turn_id] > 1 else turn

    return [named(turn, live) for turn in running], [named(turn, every) for turn in ended]


def _ended_of(home: Path, since: float, limit: int) -> list[_Ended]:
    """The store's ended turns: those kept while its files stand as they were, else read. Opening a store costs more
    than all it is asked, and a list on a screen asks every agent's store each second."""

    files = _store_as_written(home)  # before the read: what is written during it is read again next time
    was, from_, most, turns = _kept.get(home, (None, 0.0, 0, []))
    # MUTATION: leave out ``was != files`` and test_a_reply_that_ends_between_two_asks shows at neither.
    if files is None or was != files or since < from_ or limit != most:
        _kept.pop(home, None)
        with _store(home) as conn:
            turns = _ended_in(conn, home, since, limit)
        if files is not None:
            _kept[home] = files, since, limit, turns
    # MUTATION: answer them all and the same test's reply outlives its half hour.
    return [turn for turn in turns if turn[2] >= since]


def _store_as_written(home: Path) -> tuple | None:
    """The store's two files as they stand, for telling whether anything was written since; None where that cannot be
    told. A commit moves the ``-wal`` alone, and that file is reused in place, so its size need not move."""

    if sys.platform == "win32":  # a file's time may stand still there while its writer has it open
        return None
    files = []
    for name in ("state.db", "state.db-wal"):
        try:
            found = (home / name).stat()
        except FileNotFoundError:
            files.append(None)
        else:
            files.append((found.st_mtime_ns, found.st_size, found.st_ino))
    newest = max((found[0] for found in files if found), default=0)
    return tuple(files) if newest + _SETTLED_NS < time.time_ns() else None


def _ended_in(conn: Any, home: Path, since: float, limit: int) -> list[_Ended]:
    turns = {}
    for chat, epoch, generation, *turn in conn.execute(
            "SELECT target_session_id, owner_epoch, generation, admission_id, request_id, principal_id, "
            "COALESCE(outcome, status), transcript_mark FROM session_admissions WHERE status IN ('terminal','unknown') "
            "AND transcript_mark IS NOT NULL AND intent='queue' ORDER BY seq DESC LIMIT ?", (limit,)):
        turns[chat, epoch, generation] = turn  # the first message of a turn is the last one read
    ended = []
    for (chat, _, _), (admission, request, principal, outcome, mark) in turns.items():
        # The turn's rows: from where it was claimed to where the chat's next one was.
        rows = ("FROM messages WHERE session_id=?1 AND id>?2 AND id<=COALESCE((SELECT MIN(transcript_mark) FROM "
                "session_admissions WHERE target_session_id=?1 AND transcript_mark>?2), 9e18) ORDER BY id ")
        last = conn.execute(f"SELECT timestamp {rows} DESC LIMIT 1", (chat, mark)).fetchone()
        if last is None or last[0] < since:
            continue
        first = conn.execute(f"SELECT timestamp {rows} LIMIT 1", (chat, mark)).fetchone()
        title, config = conn.execute("SELECT title, model_config FROM sessions WHERE id=?", (chat,)).fetchone()
        config = _stamp(config)
        ended.append((OwnerTurn(
            OwnerChat(home.name, home, chat), str(config.get("mission_chat_root_id") or chat),
            turn_name([(admission, request)])[0], admission,
            str(config.get("persona_instance_id") or ""), str(config.get("persona_id") or ""), title or "",
            started=first[0], submission_id=request, automated=_sent_by_the_owner(principal)), outcome, last[0]))
    return ended


def _sent_by_the_owner(principal: str) -> bool:
    return principal.startswith("automation:")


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


def sent_admission(session_id: str, submission_id: str) -> tuple[Path, str] | None:
    """``(home, admission id)`` of the message the chat got as ``submission_id``, waiting, running or over; None while
    its owner does not have it."""

    from agent_runtime.store import owner_homes

    for home in owner_homes():
        with _store(home) as conn:
            row = conn.execute("SELECT admission_id FROM session_admissions WHERE target_session_id=? AND request_id=?",
                               (session_id, submission_id)).fetchone()
        if row is not None:
            return home, row[0]
    return None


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
            merged = conn.execute("SELECT admission_id, request_id, transcript_mark, principal_id FROM session_admissions WHERE "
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
    return OwnerTurn(
        chat, str(config.get("mission_chat_root_id") or chat.session_id),
        turn_name((sent[0], sent[1]) for sent in merged)[0] or chat.session_id,
        turn[0] if turn else "", str(config.get("persona_instance_id") or ""), str(config.get("persona_id") or ""),
        str((row and row[0]) or ""), route, first[0] if first else counted,
        str(turn[1]) if turn else "", bool(merged) and all(_sent_by_the_owner(sent[3]) for sent in merged))

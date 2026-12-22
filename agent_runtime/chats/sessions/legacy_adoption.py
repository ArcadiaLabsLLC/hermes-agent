"""Moves an agent's older chat out of the chat head's store into its own profile's, where the session authority runs it.

A chat from before agents kept their chats in their own profile lies in the chat head's ``state.db``, which no
persona's owner reads. :func:`adopt_chat` moves one with upstream's ``lineage_adoption``: every row, its metadata (so
its account) and its goal go over, and the head's copy is archived, never deleted. A chat the old engine kept, there or
already in its profile's store, is settled once (:func:`_settle_old_chat`) so the session authority runs and lists it as that
engine did. Nothing sweeps at a start: whoever is about to list or run the chat asks.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from agent_runtime.agents import profile_agent
from agent_runtime.chats.sessions import chat_session_db
from agent_runtime.chats.sessions.chat_record import agent_chat_sql, chat_in
from agent_runtime.chats.sessions.persona_chat_continuity.lease import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.chats.sessions.persona_chat_session import chat_model_override_from_config, chat_session_model_config
from agent_runtime.upstream_doors import session_db_read_all
from persistence.conversation.sessions import END_REASON_ADOPTED

__layer__ = "lanes"
__all__ = ["ChatNotAdopted", "adopt_chat", "adopt_legacy_chats", "adopt_legacy_chats_rpc"]

logger = logging.getLogger(__name__)

#: A root's mark that :func:`_settle_old_chat` ran: a model or a hide chosen since is the person's own.
_SETTLED = "old_engine_settled"

#: Home's prepared chat (``home_next_chat``: an account's own independent chat) with a person's message in it. A group
#: discussion's member chat, also hidden, is not independent; Eternia offers no way to hide a chat.
_FINISHED_BUT_HIDDEN = """hidden=1 AND archived=0 AND json_valid(model_config)
    AND json_extract(model_config,'$.independent_conversation')=1
    AND COALESCE(json_extract(model_config,'$.client_scope'),'')<>''
    AND EXISTS (SELECT 1 FROM messages m WHERE m.session_id=sessions.id AND m.role='user'
                AND COALESCE(m.display_kind,'')<>'hidden')"""

#: How long a second caller waits for the first one's move of the same chat.
_WAIT_S = 10.0


class ChatNotAdopted(RuntimeError):
    """The chat's rows did not all reach its profile's store; the head's copy stands."""


def adopt_chat(profile_home: Path, session_id: str, *, wait_s: float | None = None) -> bool:
    """Whether the store of the profile at *profile_home* holds chat *session_id* now, moved there when the chat head
    held it for an agent, live or retired, of that profile. False when neither store has it for one.

    Safe to repeat and to call from two processes at once. Raises :class:`ChatNotAdopted` when the move fails, or
    ``PersonaChatBusyError`` while a turn runs in the chat (after *wait_s*): its lease is held for the whole move."""

    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, profile_scope

    lease = {"observer_kind": "adoption", "timeout_seconds": _WAIT_S if wait_s is None else wait_s}
    head = chat_session_db.chat_session_db_path().parent
    if _same_home(head, profile_home) or not _held_for(head, profile_home, session_id):
        if session_id in _unsettled(profile_home, session_id):
            with (persona_chat_root_lease(session_id, **lease),
                  open_persistence(profile_scope(home=profile_home)) as store):
                _settle_old_chat(store, head, session_id)
        return _holds(profile_home, session_id)
    with persona_chat_root_lease(session_id, **lease):
        if not _holds(head, session_id):  # another caller moved it meanwhile
            return _holds(profile_home, session_id)
        with (open_persistence(profile_scope(home=profile_home)) as store,
              open_persistence(profile_scope(home=head)) as donor):
            # The goal goes first: a move cut short is taken up again from the head's copy, until that one is archived.
            # MUTATION: skip this and test_an_older_chat_moves's chat loses its goal.
            for item in donor.lineage.chain(session_id):
                key = f"goal:{item}"
                if store.state_meta.get(key) is None and (goal := donor.state_meta.get(key)) is not None:
                    store.state_meta.set(key, goal)
            _settle_old_chat(donor, head, session_id)
            moved = adopt_session_lineage(store, donor, session_id)
            # ``donor_retired`` False: the head's copy grew after a move cut short, and those messages are there alone.
            if not moved["adopted"] or not moved["donor_retired"]:
                raise ChatNotAdopted(f"{session_id}: {moved.get('error') or moved.get('errors')}")
    return True


def _settle_old_chat(db: Any, head: Path, session_id: str) -> None:
    """Record in the chat's rows, once, what the old engine kept elsewhere. Its model: the one picked for this chat,
    else its agent's current one; unsettled, upstream freezes the route that last billed the chat, and refuses to open
    one that names no model. Its place in the lists: Home's prepared chat stayed hidden after the person wrote in it.
    A chat about to move is settled on the head's rows, so a move cut short repeats it."""

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.store import chat_root_config_lock
    from persistence.conversation.sessions import ReplaceSessionConfig

    if (db.sessions.get(session_id).model_config or {}).get(_SETTLED):
        return
    pick = chat_model_override_from_config(chat_session_model_config(db, session_id)) or {}
    if pick.get("model"):
        mark, model = {}, pick["model"]
        if pick["provider"]:
            mark["gateway_runtime"] = {"provider": pick["provider"], "model": model}
        if pick["reasoning_effort"]:
            mark["reasoning_config"] = {"enabled": True, "effort": pick["reasoning_effort"]}
    else:
        # The name only lets upstream open the chat; a chat that follows its agent never runs on it.
        mark, model = {"follow_profile_config": True}, load_agent_runtime_config(head / "config.yaml").default_model
    with chat_root_config_lock(session_id):
        if session_db_read_all(db, f"SELECT 1 FROM sessions WHERE id=? AND {_FINISHED_BUT_HIDDEN}", [session_id]):
            db.sessions.set_hidden(session_id, False)
        for item in reversed(db.lineage.chain(session_id)):  # the root, whose mark says settled, goes last
            row = db.sessions.get(item)
            name = model if pick.get("model") or not row.model else None
            if pick.get("model"):  # the endpoint that billed the last reply is not the pick's
                db.usage.set_billing_route(item, provider=pick["provider"] or "", base_url="")
            db.sessions.replace_session_config(item, ReplaceSessionConfig(
                model_config={**(row.model_config or {}), **mark, _SETTLED: True}, model=name or None))


def adopt_legacy_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.adopt {}``: :func:`adopt_legacy_chats` for this profile."""

    from hermes_constants import get_hermes_home

    return adopt_legacy_chats(Path(get_hermes_home()))


def adopt_legacy_chats(home: Path, *, wait_s: float | None = None) -> dict[str, list[str]]:
    """``{adopted, waiting}``: moves each chat the chat head still holds for the agents of the profile at *home* there,
    and settles the old engine's chats already there. ``waiting``: the ones a running turn or a failed move left, for
    the next call."""

    adopted, waiting = [], []
    moving = _legacy_chats(home)
    for session_id in [*moving, *_unsettled(home)]:
        try:
            if adopt_chat(home, session_id, wait_s=wait_s) and session_id in moving:
                adopted.append(session_id)
        except PersonaChatBusyError:
            waiting.append(session_id)
        except Exception as exc:  # health: allow BLE001 -- one chat that cannot move must not keep the others
            logger.warning("chat %s was not settled for the session authority: %s", session_id, type(exc).__name__)
            waiting.append(session_id)
    return {"adopted": adopted, "waiting": waiting}


def _legacy_chats(home: Path) -> list[str]:
    """The chats the chat head holds for the agents of the profile at *home*, oldest first."""

    head = chat_session_db.chat_session_db_path().parent
    if _same_home(head, home) or not (head / "state.db").is_file():
        return []
    from persistence_assembly import open_persistence_reader

    own: dict[str | None, bool] = {}
    with open_persistence_reader(head) as db:
        rows = session_db_read_all(db, f"SELECT id FROM sessions WHERE {agent_chat_sql()} ORDER BY started_at, id", [])
        chats = []
        for (session_id,) in rows:
            if (chat := chat_in(db, session_id)) is None or not chat.is_root:
                continue
            if chat.instance_id not in own:
                own[chat.instance_id] = profile_agent(home, chat.instance_id, retired=True) is not None
            if own[chat.instance_id]:
                chats.append(session_id)
    return chats


def _unsettled(home: Path, session_id: str | None = None) -> list[str]:
    """The old engine's chats in the store at *home*, or *session_id* alone when it is one, that were never settled."""

    from persistence_assembly import open_persistence_reader

    if not (home / "state.db").is_file():
        return []
    with open_persistence_reader(home) as db:
        rows = session_db_read_all(
            db, "SELECT id FROM sessions WHERE source=? AND COALESCE(end_reason,'')<>? AND json_valid(model_config) "
                f"AND json_extract(model_config,'$.{_SETTLED}') IS NULL AND id=COALESCE(?,id) ORDER BY started_at, id",
            [PERSONA_CHAT_SESSION_SOURCE, END_REASON_ADOPTED, session_id])
        return [item for (item,) in rows if (chat := chat_in(db, item)) is not None and chat.is_root]


def _holds(home: Path, session_id: str) -> bool:
    from persistence_assembly import open_persistence_reader

    if not (home / "state.db").is_file():
        return False
    with open_persistence_reader(home) as db:
        return chat_in(db, session_id) is not None


def _held_for(head: Path, home: Path, session_id: str) -> bool:
    from persistence_assembly import open_persistence_reader

    if not (head / "state.db").is_file():
        return False
    with open_persistence_reader(head) as db:
        chat = chat_in(db, session_id)
    # MUTATION: drop the profile compare and test_an_older_chat_moves's other profile takes the chat.
    return chat is not None and chat.is_root and profile_agent(home, chat.instance_id, retired=True) is not None


def _same_home(left: Path, right: Path) -> bool:
    return left.resolve() == right.resolve()

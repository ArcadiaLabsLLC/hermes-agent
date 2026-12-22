"""Moves an agent's older chat out of the chat head's store into its own profile's, where the session authority runs it.

A chat from before agents kept their chats in their own profile lies in the chat head's ``state.db``, which no
persona's owner reads. :func:`adopt_chat` moves one with upstream's ``lineage_adoption``: every row, its metadata (so
its account) and its goal go over, and the head's copy is archived, never deleted. Nothing converts a chat, and nothing
sweeps at a start: whoever is about to list or run the chat asks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.agents import profile_agent
from agent_runtime.chats.sessions import chat_session_db
from agent_runtime.chats.sessions.chat_record import agent_chat_sql, chat_in
from agent_runtime.chats.sessions.persona_chat_continuity.lease import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.chats.sessions.persona_chat_session import chat_model_override_from_config, chat_session_model_config
from agent_runtime.upstream_doors import session_db_read_all

__layer__ = "lanes"
__all__ = ["ChatNotAdopted", "adopt_chat", "adopt_legacy_chats_rpc"]

#: How long a second caller waits for the first one's move of the same chat.
_WAIT_S = 10.0


class ChatNotAdopted(RuntimeError):
    """The chat's rows did not all reach its profile's store; the head's copy stands."""


def adopt_chat(profile_home: Path, session_id: str) -> bool:
    """Whether the store of the profile at *profile_home* holds chat *session_id* now, moved there when the chat head
    held it for an agent, live or retired, of that profile. False when neither store has it for one.

    Safe to repeat and to call from two processes at once. Raises :class:`ChatNotAdopted` when the move fails, or
    ``PersonaChatBusyError`` while a turn runs in the chat: its lease is held for the whole move."""

    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, profile_scope

    head = chat_session_db.chat_session_db_path().parent
    if _same_home(head, profile_home) or not _held_for(head, profile_home, session_id):
        return _holds(profile_home, session_id)
    with persona_chat_root_lease(session_id, observer_kind="adoption", timeout_seconds=_WAIT_S):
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
            _keep_its_model_rule(donor, head, session_id)
            moved = adopt_session_lineage(store, donor, session_id)
            if not moved["adopted"]:
                raise ChatNotAdopted(f"{session_id}: {moved.get('error') or moved.get('errors')}")
    return True


def _keep_its_model_rule(donor: Any, head: Path, session_id: str) -> None:
    """Record, where upstream's adoption reads it, what the chat's next message runs on: the model picked for this
    chat, else its agent's current one. Unmarked, upstream freezes the route that last billed the chat, and refuses to
    open one that names no model. Written on the head's rows before they move, so a move cut short repeats it."""

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.store import chat_root_config_lock
    from persistence.conversation.sessions import ReplaceSessionConfig

    pick = chat_model_override_from_config(chat_session_model_config(donor, session_id)) or {}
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
        for item in donor.lineage.chain(session_id):
            row = donor.sessions.get(item)
            name = model if pick.get("model") or not row.model else None
            donor.sessions.replace_session_config(
                item, ReplaceSessionConfig(model_config={**(row.model_config or {}), **mark}, model=name or None))
            if pick.get("model"):  # the endpoint that billed the last reply is not the pick's
                donor.usage.set_billing_route(item, provider=pick["provider"] or "", base_url="")


def adopt_legacy_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.adopt {}`` -> ``{adopted, waiting}``: moves each chat the chat head still holds for this
    profile's agents here. ``waiting``: the ones a running turn or a failed move left, for the next call."""

    from hermes_constants import get_hermes_home

    home, adopted, waiting = Path(get_hermes_home()), [], []
    for session_id in _legacy_chats(home):
        try:
            if adopt_chat(home, session_id):
                adopted.append(session_id)
        except (ChatNotAdopted, PersonaChatBusyError):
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

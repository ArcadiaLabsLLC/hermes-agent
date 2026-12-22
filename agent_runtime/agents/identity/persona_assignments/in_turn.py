"""Which agents have a chat turn in flight, on either engine.

A turn of today's engine is in the turn journal (``store.instances_in_turn``). A turn on the session authority is
the owner's to say (``store.owner_work``): the chat's row names its agent (``persona_instance_id`` in the session's
``model_config``), and a chat with no such name counts for every instance of the agent that owns its profile.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing

from agent_runtime.agents.catalog import shipped_agent
from agent_runtime.agents.identity.persona_assignments.retired_ids import hidden_copy_agent
from agent_runtime.agents.locations import agent_path, persona_instance_path
from agent_runtime.store import OwnerChat, instances_in_turn, owner_work
from agent_runtime.vocabulary import PersonaInstance, read_json

__layer__ = "stores"
__all__ = ["agent_in_turn", "agents_in_turn"]


def agents_in_turn(instances: Iterable[PersonaInstance]) -> frozenset[str]:
    """The agents known to have a turn in flight, as a list or a working light shows them: the journal's, and those
    of ``instances`` the owner is running. An owner that does not answer lights nobody."""

    chats = owner_work().chats
    return instances_in_turn() | {instance.id for instance in instances if chats and _runs(instance, chats)}


def agent_in_turn(instance: PersonaInstance, *, but_in: str | None = None) -> bool:
    """Whether ``instance`` may have a turn in flight: what a guard asks, so an owner that does not answer is yes.
    ``but_in``: a chat whose own turn on the session owner does not count."""

    if instance.id in instances_in_turn():
        return True
    work = owner_work()
    return not work.answered or _runs(instance, tuple(chat for chat in work.chats if chat.session_id != but_in))


def _runs(instance: PersonaInstance, chats: tuple[OwnerChat, ...]) -> bool:
    unnamed = []
    for chat in chats:
        agent = _named_agent(chat)
        if agent == instance.id:
            return True
        if agent is None:
            unnamed.append(chat.profile)
    return bool(unnamed) and _may_run_in(instance.persona_id, unnamed)


def _named_agent(chat: OwnerChat) -> str | None:
    """The agent the chat's own row names, None when it names none that is here. An agent's bare name is no copy's."""

    from sqlite_support import read_only_db_uri

    try:
        with closing(sqlite3.connect(read_only_db_uri(chat.home / "state.db"), uri=True, timeout=1.0)) as conn:
            row = conn.execute("SELECT model_config FROM sessions WHERE id=?", (chat.session_id,)).fetchone()
        named = json.loads(row[0] or "{}").get("persona_instance_id") if row else None
        # MUTATION: ask the record alone and test_an_old_chat_on_a_bare_name finds the idle copy busy with its own turn.
        return named if isinstance(named, str) and named and (
            persona_instance_path(named).is_file() or hidden_copy_agent(named)) else None
    except (OSError, ValueError, AttributeError, sqlite3.Error):
        return None


def _may_run_in(persona_id: str, profiles: list[str]) -> bool:
    """Whether the agent's turns run in one of ``profiles``: the profile its record holds or, for a shipped agent, its
    build's. A record that cannot be read may run in any."""

    try:
        held = read_json(agent_path(persona_id)).get("hermes_profile")
    except Exception:
        return True
    shipped = shipped_agent(persona_id)
    own = {held, shipped.definition.get("hermes_profile") if shipped else None}
    return any(name and str(name).strip().lower() in profiles for name in own)

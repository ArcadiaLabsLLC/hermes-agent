"""Which agents have a chat turn in flight.

That is the session owner's to say (``store.owner_work``): the chat's row names its agent (``persona_instance_id`` in the session's
``model_config``), and a chat with no such name counts for every instance of the agent that owns its profile.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Iterable
from contextlib import closing
from pathlib import Path

from agent_runtime.agents.catalog import shipped_agent
from agent_runtime.agents.identity.persona_assignments.retired_ids import hidden_copy_agent
from agent_runtime.agents.locations import agent_path, persona_instance_path
from agent_runtime.store import OwnerChat, owner_work, shown_work
from agent_runtime.vocabulary import PersonaInstance, read_json, read_once, register_process_state

__layer__ = "stores"
__all__ = ["agent_in_turn", "agents_in_turn", "chats_agent_changed"]

#: Seconds a list goes by the agent a busy chat's row named. Ten busy chats are ten stores opened for each list otherwise.
#: A move made here is seen at once (:func:`chats_agent_changed`); the seconds are for a row written by another program.
_NAMED_FOR_S = 10.0
_named: dict[tuple[Path, str], tuple[float, str]] = {}
_changes = 0  # how often a chat went to another agent: what was read before is not kept after


def chats_agent_changed() -> None:
    """A chat's row was given another agent: what the lists remember of any chat is read anew."""

    global _changes
    _changes += 1
    _named.clear()


register_process_state(__name__, chats_agent_changed, holds=("_named", "_changes"))


def agents_in_turn(instances: Iterable[PersonaInstance]) -> frozenset[str] | None:
    """The agents with a turn in flight, as a list or a working light shows them: those of ``instances`` the owner is
    running. ``None`` when the owner does not answer: whether they work is not known, which is not "they are idle".
    Work that names no chat (a side question, a preview's restart) is nobody's turn here, and its end is told to nobody;
    a guard (:func:`agent_in_turn`) still counts it."""

    work = shown_work()
    if not work.answered:
        # MUTATION: answer an empty set and test_a_silent_owners_agents_and_chats_are_not_said_to_be_idle reads idle.
        return None
    # MUTATION: keep the nameless ones and test_a_side_question_lights_no_agent_but_still_guards_it lights every agent.
    chats = tuple(chat for chat in work.chats if chat.session_id)
    return frozenset(instance.id for instance in _running(instances, chats, _shown_agent))


def agent_in_turn(instance: PersonaInstance, *, but_in: str | None = None, offered: bool = False) -> bool:
    """Whether ``instance`` may have a turn in flight: what a guard asks, so an owner that does not answer is yes.
    ``but_in``: a chat whose own turn does not count. ``offered``: a list says what could be done now, and the deed asks
    for itself; who works is the owner's answer of this moment as well, which agent a chat belongs to is remembered."""

    work = owner_work()
    return not work.answered or bool(_running((instance,), tuple(
        chat for chat in work.chats if chat.session_id != but_in), _shown_agent if offered else None))


def _running(instances: Iterable[PersonaInstance], chats: tuple[OwnerChat, ...],
             named_by: Callable[[OwnerChat], str | None] | None = None) -> list[PersonaInstance]:
    ask = named_by or _named_agent
    named = [(read_once((ask.__name__, chat.home, chat.session_id), lambda: ask(chat)), chat.profile)
             for chat in chats]
    agents, unnamed = {agent for agent, _ in named}, [profile for agent, profile in named if agent is None]
    return [instance for instance in instances
            if instance.id in agents or unnamed and _may_run_in(instance.persona_id, unnamed)]


def _shown_agent(chat: OwnerChat) -> str | None:
    """For a list and a working light. A guard reads the row itself."""

    key, now = (chat.home, chat.session_id), time.monotonic()
    at, named = _named.get(key, (0.0, ""))
    # MUTATION: read each time and test_a_busy_chats_agent_is_read_once_for_many_lists counts one per list.
    if named and now - at < _NAMED_FOR_S:
        return named
    for old in [old for old, (at, _) in tuple(_named.items()) if now - at >= _NAMED_FOR_S]:
        _named.pop(old, None)
    changes = _changes
    # MUTATION: keep it whatever happened meanwhile and the test's chat moved while its row was read stays its old agent's.
    if (read := _named_agent(chat)) and changes == _changes:
        _named[key] = now, read
    return read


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

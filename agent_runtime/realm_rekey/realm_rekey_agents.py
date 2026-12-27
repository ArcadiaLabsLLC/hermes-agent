"""The agents' half of a realm re-key (RT-REKEY-LOCAL-COPY-GETS-NEW-AGENTS).

Manual: ``docs/agent-runtime-harness/03-transport-and-wire.md`` § Leaving and joining. An agent's id is the team's
identity and its chats are named after it, so the team's agents cannot follow the local copy: they PARK
(``persona_instances_parked/<old realm>/``, the row moved whole — never a retire, whose tombstone would stop a
re-join's pull bringing the agent back) and the local copy gets a new agent of the same persona for each, minted
through the door a first-time joiner's pull uses (``replicate_instance``: the definition
copied, the runtime state born fresh, no chat until somebody writes). ``agent_runtime.realm_rekey.realm_rekey`` owns the map, the journal
and the order; this module is its ``agents`` step. The restore a re-join runs before its pull is the pull's own
(``persona_instance_sync.pull.restore_parked_agents``).

What names an agent in the local copy — the desk (``office/<ws>/actors/``: actor key, file name, the agent
item's id), the flow graph it owns (``flow_graphs/runtime_<agent>.json``), a schedule, an open Work claim
(``persona:<agent>``) — is re-pointed by the generic content and rename steps through :func:`agent_forms` /
:func:`agent_name_forms`.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.agents import persona_instance_path
from agent_runtime.realm_kit import parked_agents_dir
from agent_runtime.vocabulary import DELIBERATE_PLACEMENT_SUFFIX, PERSONA_INSTANCE_ID_PREFIX
from agent_runtime.office import actor_file_token
from agent_runtime.vocabulary import safe_assignment_token

__layer__ = "lanes"
__all__ = [
    "RekeyAgentBusy",
    "agent_forms",
    "agent_name_forms",
    "agents_of",
    "fresh_agent_id",
    "step_agents",
]

#: The local half a new agent of the same persona keeps from the one it replaces: both are this machine's own
#: answers about the agent (a custom name, a local context-file path), not chat or run state.
_KEPT_LOCAL_FIELDS = ("display_name_custom", "slot_context_custom")
_GRAPH_PREFIX = "runtime_"


class RekeyAgentBusy(RuntimeError):
    """An agent of the map has a live run binding: the re-key runs only when idle, and waits (journal ``running``)."""


def fresh_agent_id(old: str, persona_id: str) -> str:
    """A new deliberate-placement id for the same desk: ``personainst_qa_agent_2`` → ``personainst_qa_agent_<hex8>``."""
    stem = DELIBERATE_PLACEMENT_SUFFIX.sub("", old)
    if stem == old:  # an id minted before the placement shape was required
        stem = f"{PERSONA_INSTANCE_ID_PREFIX}{safe_assignment_token(persona_id) or 'persona'}"
    return f"{stem}_agent_{uuid.uuid4().hex[:8]}"


def agents_of(realm_id: str, workspace_ids: set[str]) -> dict[str, str]:
    """Private instances keep their ids here even when placed in a re-keyed workspace."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import is_machine_local_instance

    return {
        item.id: item.persona_id for item in PersonaInstanceStore().list_all()
        if not is_machine_local_instance(item) and (item.workspace_id in workspace_ids or item.realm_id == realm_id)
    }


def _placement(agent_id: str) -> str:
    return agent_id.removeprefix(PERSONA_INSTANCE_ID_PREFIX)


def agent_forms(agents: dict[str, str]) -> dict[str, str]:
    """Every whole token that names an agent: its id, its placement id (the scene item's id where the app
    minted it) and its flow graph's stored id (``runtime_<agent>``; ``runtime:<agent>`` splits on the colon)."""
    forms: dict[str, str] = {}
    for old, new in agents.items():
        forms.update({old: new, _placement(old): _placement(new), _GRAPH_PREFIX + old: _GRAPH_PREFIX + new})
    return forms


def agent_name_forms(agents: dict[str, str]) -> dict[str, str]:
    """File stems that name an agent and are not the id itself: a long actor key's capped file token."""
    return {actor_file_token(old): actor_file_token(new) for old, new in agents.items()}


def _read_row(path: Path):
    from agent_runtime.agents import decode_stored_instance

    return decode_stored_instance(json.loads(path.read_text(encoding="utf-8")))


def step_agents(root: Path, mapping: Any) -> None:
    """Park each of the team's agents, then mint the local copy's agent for it. Runs FIRST, before any id is rewritten: once the
    team's rows are out of ``persona_instances/`` the generic steps can treat that folder as the local copy's.
    Re-run after a kill it mints only what is missing and parks only what is still in place."""
    from agent_runtime.agents import PersonaInstanceRetireError, PersonaInstanceStore
    from agent_runtime.realm_families import apply_replicated_steering, park_replica, project_persona_instance, replicate_instance

    store = PersonaInstanceStore()
    parked_dir = parked_agents_dir(mapping.realm_old)
    parents: dict[str, list[str]] = {}
    for old, new in mapping.agents.items():
        live, parked = persona_instance_path(old), parked_dir / persona_instance_path(old).name
        source = live if live.exists() else parked
        if not source.exists():
            continue  # retired while the realm was local: nothing to park, no desk to re-seat
        team = _read_row(source)
        if live.exists():  # parked before its replacement is minted, so a working agent holds the step whole
            try:
                park_replica(store, old, parked_dir)
            except PersonaInstanceRetireError as exc:
                raise RekeyAgentBusy(f"realm re-key: {old} has a live run binding; the re-key runs only when idle") from exc
        parents[new] = [mapping.agents.get(parent, parent) for parent in team.steered_by]
        if not persona_instance_path(new).exists():
            body = project_persona_instance(team, settings_travel=True)
            body.pop("steered_by", None)  # edges are applied below, once every new agent exists
            body["id"] = new  # its realm and workspace are re-pointed with every other row, by the content step
            replicate_instance(store, body, realm_id=mapping.realm_new, settings_travel=True)
            kept = {name: getattr(team, name) for name in _KEPT_LOCAL_FIELDS if getattr(team, name, None)}
            if kept:
                store.patch_fields(new, **kept)
    for new, steered_by in parents.items():
        if steered_by:
            apply_replicated_steering(store, new, steered_by, realm_id=mapping.realm_new)

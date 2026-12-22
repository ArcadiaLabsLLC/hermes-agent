"""Client-neutral projection of the existing persona-instance directory.

Two per-instance use facts ride each entry, each derived from its one owner, never stored here:
``last_used_at`` (the newest chat turn's start, from the turn journal; ``None`` when it has none)
and ``in_running_group_chat`` (a seat in a room that has not ended, from the discussion run store;
``None`` when this process holds no discussion service and cannot say).
Each row also carries the instance's mission, ``state``, ``goal_id`` and ``current_chat_goal``, from the
one builder the frame's summary row spreads (``persona_instance_mission_fields``), so Eternia reads every
agent's mission account-wide by this one call.
"""
from __future__ import annotations

from collections.abc import Callable

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import Refusal
from agent_runtime.agents.create.bundled_agents.update import sync_shipped_agents
from agent_runtime.agents.shipped_records import directory_fields
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.install_roots import read_install_identity
from agent_runtime.store import last_turn_started_by_instance
from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore
from agent_runtime.agents.identity.persona_assignments.summary import persona_instance_mission_fields
from agent_runtime.agents.identity.persona_lifecycle import is_runtime_persona
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.install_roots import active_profile_name
from agent_runtime.agents.profiles.profile_persona_discovery import reconcile_profile_personas

__layer__ = "stores"


class InstanceCatalogUnavailable(Refusal, ValueError):
    """An incomplete roster must not masquerade as an empty directory."""

    code = "unavailable"

    @property
    def reason(self) -> str:
        return str(self)


def prepare_instance_catalog(seated: Callable[[str], frozenset[str] | None] = lambda _install_id: None,
                             as_read: Callable[[list], list] = list) -> dict:
    """Discover profiles and list the install's instances without starting work (no hidden copy is made).

    *seated* answers an install's instances seated in a running room, or ``None`` when it cannot say;
    the RPC door passes the discussion run store's answer (a lane, above this store), and with *as_read* the roster
    as the asking account reads it (``chat_views.as_read_by``)."""
    install_id = read_install_identity(roots.store_root()).install_id
    if not install_id:
        raise InstanceCatalogUnavailable("installation_unavailable")
    store = PersonaInstanceStore()
    _read_instances(store)
    config = load_agent_runtime_config()
    reconcile_profile_personas(config)
    sync_shipped_agents()
    personas = {p.id: p for p in ensure_persisted_personas(config) if is_runtime_persona(p)}
    last_used = last_turn_started_by_instance()
    seated_ids = seated(install_id)
    return {"install_id": install_id, "instance_conversations": 1, "agents": [
        {**_project(instance, personas.get(instance.persona_id), install_id),
         "last_used_at": last_used.get(instance.id),
         "in_running_group_chat": None if seated_ids is None else instance.id in seated_ids}
        for instance in as_read(_read_instances(store))
    ]}


def _read_instances(store):
    scan = store.scan_all()
    if scan.unreadable:
        raise InstanceCatalogUnavailable("instance_roster_unreadable")
    return scan.instances


def _project(instance, persona, install_id: str) -> dict:
    binding = resolve_persona_profile(persona) if persona is not None else None
    ready = binding is not None and binding.readiness == "ready"
    return {
        "install_id": install_id,
        "instance_id": instance.id,
        "persona_id": instance.persona_id,
        "display_name": instance.display_name,
        "workspace_id": instance.workspace_id,
        # Retired with the canonical predicate (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT): no
        # instance is an agent's hidden copy. Kept False for the codec that requires the key.
        "canonical": False,
        "profile": (binding.hermes_profile or active_profile_name()) if binding else None,
        "profile_home": str(binding.profile_home) if binding and binding.profile_home else None,
        "available": ready,
        "reason": None if ready else (binding.readiness if binding else "persona_not_found"),
        **directory_fields(persona, (instance,)),
        # MUTATION: drop this and test_a_directory_row_carries_its_instances_mission reddens.
        **persona_instance_mission_fields(instance),
    }

"""May this agent copy be deleted, and what goes with it: the plan, read-only.

Asked twice: when an agent's actions are offered (``agents.identity.actions``, with one read snapshot for all of
them) and again by the delete itself (``agent_copy_delete``, always with a new snapshot), so the offer and the write
refuse for the same reasons. The rules and their rows are in that module's docstring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hermes_cli.profiles import get_profile_dir

from agent_runtime.agents.create.bundled_agents.realm import is_shipped_id, shipped_profile_tokens
from agent_runtime.agents.create.bundled_agents.resolve import shipped_reference
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.persona_lifecycle import is_agent_copy
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.locations import AGENT_OWNER_FILE, agent_path
from agent_runtime.install_roots import active_profile_name
from agent_runtime.install_roots import roots
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.runtime_config import persona_records_from_config
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, Refusal

__layer__ = "stores"
__all__ = ["AgentDeleteRefused", "DeleteInventory", "DeletePlan"]


class AgentDeleteRefused(Refusal, ValueError):
    """A typed refusal; ``reason`` is the wire string, ``data`` rides beside it."""

    def __init__(self, reason: str, message: str, **data: Any):
        super().__init__(message)
        self.reason = reason
        self.data = data


@dataclass(slots=True)
class DeletePlan:
    persona: AgentPersona
    instances: list[PersonaInstance]
    profile_kept: str | None
    others: list[str] = field(default_factory=list)


def _is_copy(persona: AgentPersona) -> bool:
    return is_agent_copy(persona)


@dataclass(frozen=True)
class DeleteInventory:
    """One read snapshot for offer calculation. Writes always obtain a new snapshot."""

    roster: dict[str, AgentPersona]
    declared: set[str]
    scan: Any
    realms: list
    workspaces: list


def _realm_hold(persona: AgentPersona, instances: list[PersonaInstance], *,
                inventory: DeleteInventory | None = None) -> dict[str, str] | None:
    """Where a realm holds ``persona``, or ``None``. Local only: a realm's agent is never deleted here."""

    realms = inventory.realms if inventory else RealmStore().list_all(include_archived=True)
    for realm in realms:
        # Only a selection the realm publishes holds it; a ``workspace``-mode list is dormant
        # and already reports an id it cannot find as ``missing``.
        if realm.agent_publish_mode == "selected" and persona.id in (realm.agent_selection or []):
            return {"realm_id": realm.id, "held_by": "agent_selection"}
    shared = {realm.id for realm in realms if realm.server_id}
    if not shared:
        return None
    workspaces = inventory.workspaces if inventory else WorkspaceStore().list_all(include_archived=True)
    shared_workspaces = {ws.id: ws for ws in workspaces if ws.realm_id in shared}
    for workspace in shared_workspaces.values():
        if persona.id in (workspace.agent_ids or []):
            return {"realm_id": str(workspace.realm_id), "held_by": "workspace_roster", "workspace_id": workspace.id}
    for instance in instances:
        if instance.realm_id in shared or instance.workspace_id in shared_workspaces:
            realm_id = instance.realm_id if instance.realm_id in shared else shared_workspaces[instance.workspace_id].realm_id
            return {"realm_id": str(realm_id), "held_by": "realm_desk", "persona_instance_id": instance.id}
    return None


def _profile_verdict(persona: AgentPersona, roster: list[AgentPersona]) -> tuple[str | None, list[str]]:
    """``(None, [])`` when the profile is the copy's own to remove, else why it stays and who uses it."""

    profile = persona.hermes_profile
    if not profile or profile == "default":
        return "no_own_profile", []
    if roots.safe_path_token(profile) in shipped_profile_tokens() or profile == active_profile_name():
        return "not_its_own", []
    home = Path(get_profile_dir(profile))
    marker = home / AGENT_OWNER_FILE
    if home.is_symlink() or not home.is_dir() or marker.is_symlink() or not marker.is_file():
        return "not_its_own", []
    # MUTATION: return (None, []) here, dropping the in-use check, and
    # test_a_profile_another_agent_uses_stays reddens.
    others = sorted(p.id for p in roster if p.id != persona.id and p.hermes_profile == profile)
    return ("in_use", others) if others else (None, [])


def _delete_plan(persona_id: str, inventory: DeleteInventory | None = None) -> DeletePlan:
    if inventory is None:
        cfg = load_agent_runtime_config()
        roster = ensure_persisted_personas(cfg)
        persona = next((p for p in roster if p.id == persona_id), None)
        declared = {p.id for p in persona_records_from_config(cfg)}
    else:
        roster = list(inventory.roster.values())
        persona = inventory.roster.get(persona_id)
        declared = inventory.declared
    if persona is None:
        raise AgentDeleteRefused("persona_not_found", "That agent does not exist.", persona_id=persona_id)
    # MUTATION: drop this guard and test_a_shipped_agent_is_refused reddens.
    if is_shipped_id(persona.id) or shipped_reference(persona) is not None:
        raise AgentDeleteRefused(
            "shipped_agent", f"{persona.display_name} ships with Eternia and cannot be deleted.", persona_id=persona_id,
        )
    # MUTATION: drop ``not _is_copy(persona)`` and test_an_agent_that_is_not_a_copy_is_refused reddens.
    if persona_id in declared or not agent_path(persona_id).is_file() or not _is_copy(persona):
        raise AgentDeleteRefused(
            "not_a_copy", f"{persona.display_name} is not a copy you made; only a copy can be deleted.",
            persona_id=persona_id,
        )
    scan = inventory.scan if inventory else PersonaInstanceStore().scan_all()
    if scan.unreadable:
        raise AgentDeleteRefused(
            "instances_unreadable", "Some agent records could not be read; nothing was deleted.", persona_id=persona_id,
        )
    mine = [i for i in scan.instances if i.persona_id == persona_id]
    hold = _realm_hold(persona, mine, inventory=inventory)
    # MUTATION: drop this guard and test_an_agent_a_realm_selection_holds_is_refused reddens.
    if hold is not None:
        raise AgentDeleteRefused(
            "held_by_realm",
            f"A realm holds {persona.display_name}; remove it from the realm's agents first.",
            persona_id=persona_id, **hold,
        )
    store = PersonaInstanceStore()
    busy = next((i for i in mine if store.turn_in_flight(i)), None)
    if busy is not None:
        raise AgentDeleteRefused(
            "instance_active", f"{persona.display_name} is working; stop its run first.",
            persona_id=persona_id, persona_instance_id=busy.id,
        )
    kept, others = _profile_verdict(persona, roster)
    return DeletePlan(persona, mine, kept, others)

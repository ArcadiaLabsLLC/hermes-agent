"""Realm and shared profile references for the Agent Identity action decisions.

A workspace assignment, a placed agent and a published selection are independent
evidence. Local use in a realm and distribution of a definition to a peer
are separate questions, particularly for agents shipped by reference.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from agent_runtime.agents.create.agent_copy_delete import DeleteInventory
from agent_runtime.agents.create.bundled_agents import shipped_reference
from agent_runtime.office import OfficeStore
from agent_runtime.realms import realm_agents_show
from agent_runtime.vocabulary import AgentPersona, PersonaInstance

__layer__ = "lanes"


def unknown_impact() -> dict[str, Any]:
    return {
        "known": False,
        "reason": "impact_unknown",
        "shared_across_realms": None,
        "affects_other_realms": None,
        "affected_realm_ids": None,
        "affects_other_personas": None,
        "audience": "unknown",
    }


class RealmImpact:
    """A call-local inventory. The Realms door owns all effective selection decisions."""

    def __init__(self, inventory: DeleteInventory, *, disclose: bool):
        self.disclose = disclose
        self.complete = not inventory.scan.unreadable
        self.realm_ids = {realm.id for realm in inventory.realms}
        self.shared = {realm.id for realm in inventory.realms if realm.server_id}
        self.workspace_realms = {ws.id: ws.realm_id for ws in inventory.workspaces}
        self.references: dict[str, set[str]] = defaultdict(set)
        self.owners: dict[str, set[str]] = defaultdict(set)
        self.seat_realms: dict[str, set[str]] = defaultdict(set)
        self.missing: set[str] = set()
        self._index(inventory)

    def _index(self, inventory: DeleteInventory) -> None:
        for persona in inventory.roster.values():
            if persona.hermes_profile:
                self.owners[persona.hermes_profile].add(persona.id)
        for instance in inventory.scan.instances:
            if instance.profile_id:
                self.owners[instance.profile_id].add(instance.persona_id)
            realm = self.workspace_realms.get(instance.workspace_id) or instance.realm_id
            if instance.realm_id and realm != instance.realm_id:
                self.complete = False
            if realm:
                self.seat_realms[instance.id].add(realm)
                self.references[instance.persona_id].add(realm)
        for realm_id in self.realm_ids:
            selection = realm_agents_show(realm_id)
            if selection["id"] != realm_id:
                self.complete = False
                continue
            self.missing.update(selection["missing"])
            for persona_id in set(selection["published"]).union(selection["required"]):
                self.references[persona_id].add(realm_id)
        office = OfficeStore()
        for workspace in inventory.workspaces:
            realm_id = workspace.realm_id
            if not realm_id:
                continue
            for persona_id in workspace.agent_ids or ():
                self.references[persona_id].add(realm_id)
            scan = office.scan_actors(workspace.id)
            if scan.unreadable:
                self.complete = False
            for actor in scan.actors:
                if actor.persona_id:
                    self.references[actor.persona_id].add(realm_id)
                    if actor.backing_profile:
                        self.owners[actor.backing_profile].add(actor.persona_id)
                if actor.persona_instance_id:
                    self.seat_realms[actor.persona_instance_id].add(realm_id)

    def for_subject(self, persona: AgentPersona, instance: PersonaInstance | None = None, *,
                    kind: str | None = None) -> dict[str, Any]:
        """An instance changes one seat. An avatar changes every binding of its profile."""
        profile = (instance.profile_id if instance else None) or persona.hermes_profile
        owners = self.owners.get(profile, set()) | {persona.id}
        own = self.references.get(persona.id, set())
        # A persona can have a profile in common with agents in other realms.
        all_refs = set().union(*(self.references.get(owner, set()) for owner in owners))
        if not self.complete or not all_refs <= self.realm_ids or self.missing.intersection(owners):
            return unknown_impact()
        affected = own
        if kind == "profile":
            affected = all_refs
        elif instance is not None:
            affected = self.seat_realms.get(instance.id, set())
            if len(affected) > 1:
                return unknown_impact()
        # A shipped definition stays local even where the reference travels.
        shared = affected & self.shared if instance or not shipped_reference(persona) else set()
        audience = "local"
        if shared:
            audience = "shared" if shared == affected else "mixed"
        return {
            "known": True,
            "reason": None,
            "shared_across_realms": len(all_refs) > 1,
            "affects_other_realms": len(affected) > 1,
            "affected_realm_ids": sorted(affected) if self.disclose else None,
            "affects_other_personas": kind == "profile" and len(owners) > 1,
            "audience": audience,
        }

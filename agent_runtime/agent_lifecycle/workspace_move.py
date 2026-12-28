"""An agent's instance goes to another workspace, of its own realm or another's, as itself: its id, and with it its
chats, its model and a bot that answers as it, stay.
"""

from __future__ import annotations

from types import SimpleNamespace

from agent_runtime.agent_lifecycle.phases import placement_actor_payload, placement_position_policy

__layer__ = "stores"
__all__ = ["AgentBusy", "move_to_workspace"]


class AgentBusy(Exception):
    """The agent answers somebody right now."""


def move_to_workspace(instance_id: str, workspace_id: str) -> str | None:
    """Move the instance; the workspace it left, or None when it was there already. Raises ``KeyError`` for a workspace
    that is not there or is archived, :class:`AgentBusy`, and what the office store refuses with."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.office import OfficeStore
    from agent_runtime.store import WorkspaceStore

    store, office = PersonaInstanceStore(), OfficeStore()
    instance = store.get(instance_id)
    there = next((each for each in WorkspaceStore().list_all() if each.id == workspace_id), None)
    if there is None:
        raise KeyError(workspace_id)
    if instance.workspace_id == there.id:
        return None
    # MUTATION: leave it out and test_a_bots_agent_goes_to_another_workspace moves one in the middle of an answer.
    if store.turn_in_flight(instance):
        raise AgentBusy(instance_id)
    seat = SimpleNamespace(persona_instance_id=instance.id, persona_id=instance.persona_id, workspace_id=there.id,
                           folder="Agents", position=None)
    # Its new place first: a refusal there leaves it where it was. It may have stood there before.
    office.upsert_actor(there.id, placement_actor_payload(seat, display_name=instance.display_name),
                        position_policy=placement_position_policy(seat), resurrect=True)
    left, instance.workspace_id, instance.realm_id = instance.workspace_id, there.id, there.realm_id
    # The project folders it worked in, and who leads it, are the old workspace's.
    instance.assigned_slots, instance.primary_slot, instance.slot_context_files, instance.steered_by = [], None, {}, []
    store.update(instance)
    # MUTATION: leave its old places and test_a_bots_agent_goes_to_another_workspace finds it in both.
    for workspace in office.list_workspaces():
        for actor in office.scan_actors(workspace).actors:
            if workspace != there.id and actor.persona_instance_id == instance.id:
                office.remove_actor(workspace, actor.actor_key, reason="moved to another workspace")
    return left

"""Who points at a skill once it is shared into a realm, or once the realm is left.

A realm's own workspaces and agents point at the realm's copy, because its other members have only that one. Everybody
else keeps the person's own skill (owner ruling 2026-12-25: sharing makes a linked copy, and your own stays where it is).
An agent's skill list is one for the whole machine, so an agent that also works outside the realm keeps its list and only
its seats in the realm get one of their own. When the realm is left, whatever points at its copy of a skill of the person's
goes back to the person's own (:func:`back_to_own_skills`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from agent_runtime.agents import AgentStore, PersonaInstanceStore, agent_path, persona_instance_path
from agent_runtime.realm_git import skill_folder_content
from agent_runtime.realm_kit import RealmSyncError, copied_skills
from agent_runtime.realms.membership.skill_share import package_to_share, repointed_skill_list
from agent_runtime.skills import resolve_skill_pointer
from agent_runtime.store import RealmStore, WorkspaceStore, workspace_path
from agent_runtime.vocabulary import SkillPointer, SkillPointerError, parse_skill_pointer

__layer__ = "stores"
__all__ = ["SkillRepoint", "back_to_own_skills", "own_skill_has", "own_skill_of", "repoint_for_share"]


@dataclass(frozen=True, slots=True)
class SkillRepoint:
    """The records whose skill list changes, each with the list it gets."""

    workspaces: dict[str, list[str]] = field(default_factory=dict)
    personas: dict[str, list[str]] = field(default_factory=dict)
    instances: dict[str, list[str]] = field(default_factory=dict)

    @property
    def agents(self) -> int:
        return len(self.personas) + len(self.instances)

    @property
    def files(self) -> list[Path]:
        return [*(agent_path(key) for key in self.personas), *(persona_instance_path(key) for key in self.instances),
                *(workspace_path(key) for key in self.workspaces)]

    def write(self) -> None:
        for key, skills in self.workspaces.items():
            workspace = WorkspaceStore().get(key)
            workspace.skills = skills
            WorkspaceStore().save(workspace)
        for key, skills in self.personas.items():
            persona = AgentStore().get(key)
            persona.skills = skills
            AgentStore().save(persona)
        for key, skills in self.instances.items():
            PersonaInstanceStore().patch_fields(key, skill_overrides=skills)


def _instances():
    scan = PersonaInstanceStore().scan_all()
    if scan.unreadable:
        raise RealmSyncError("share_incomplete", "Cannot verify the instance inventory.")
    return scan.instances


def _changed(rows, skills_of, old: SkillPointer, new: SkillPointer) -> dict[str, list[str]]:
    lists = {row.id: repointed_skill_list(skills_of(row) or (), old, new) for row in rows}
    return {key: skills for key, skills in lists.items() if skills is not None}


def repoint_for_share(realm_id: str, old: SkillPointer, new: SkillPointer) -> SkillRepoint:
    """The realm's own workspaces and agents, from ``old`` to ``new``; nobody outside the realm."""
    from agent_runtime.realm_sync import realm_agent_selection_state

    workspaces, instances = WorkspaceStore().list_all(include_archived=True), _instances()
    own = {workspace.id for workspace in workspaces if workspace.realm_id == realm_id}
    seats = [seat for seat in instances if seat.workspace_id in own]
    others = [realm.id for realm in RealmStore().list_all() if realm.id != realm_id]
    outside = {seat.persona_id for seat in instances if seat.workspace_id not in own}
    outside.update(*(realm_agent_selection_state(other)["published"] for other in others))
    here = {seat.persona_id for seat in seats}.union(realm_agent_selection_state(realm_id)["published"])
    lists = _changed(AgentStore().list_all(), lambda persona: persona.skills, old, new)
    # MUTATION: leave ``outside`` out and test_an_agent_that_also_works_elsewhere_keeps_the_persons_own reddens.
    whole = {key: skills for key, skills in lists.items() if key in here - outside}
    inherits = {seat.id: lists[seat.persona_id] for seat in seats
                if seat.skill_overrides is None and seat.persona_id in lists.keys() - whole.keys()}
    return SkillRepoint(
        _changed((workspace for workspace in workspaces if workspace.id in own), lambda row: row.skills, old, new),
        whole, inherits | _changed(seats, lambda seat: seat.skill_overrides, old, new))


def own_skill_of(realm_id: str, skill: str) -> SkillPointer | None:
    """The person's own skill the realm's ``skill`` was copied from, while it is still here."""
    try:
        origin = parse_skill_pointer((dict(copied_skills(realm_id)).get(skill) or {}).get("pointer") or "")
    except SkillPointerError:
        return None
    return origin if origin.realm_id is None and resolve_skill_pointer(origin).status != "missing" else None


def own_skill_has(realm_id: str, skill: str, content: str | None) -> bool:
    """Whether the person's own skill holds ``content``, or held it when the realm's copy was made and went on since."""
    own = own_skill_of(realm_id, skill)
    # MUTATION: answer ``own is not None`` and test_leaving_takes_nothing_of_a_skill_you_shared misses the edited copy.
    return own is not None and content in ((dict(copied_skills(realm_id)).get(skill) or {}).get("content"),
                                           skill_folder_content(package_to_share(own)))


def back_to_own_skills(realm_id: str) -> None:
    """The realm is being left: whoever points at its copy of a skill of the person's points at that one again, wherever
    they work. A seat that cannot be read holds up no leave."""
    for skill, _record in copied_skills(realm_id):
        if own := own_skill_of(realm_id, skill):
            copy = SkillPointer(skill, realm_id)
            SkillRepoint(
                _changed(WorkspaceStore().list_all(include_archived=True), lambda row: row.skills, copy, own),
                _changed(AgentStore().list_all(), lambda persona: persona.skills, copy, own),
                _changed(PersonaInstanceStore().list_all(), lambda seat: seat.skill_overrides, copy, own)).write()

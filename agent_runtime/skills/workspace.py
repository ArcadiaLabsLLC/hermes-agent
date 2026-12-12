"""A workspace's own skills, each a pointer to where it lives: read, add and remove. A write touches the
workspace only, never its realm."""

from __future__ import annotations

from dataclasses import dataclass

from agent_runtime.vocabulary import NotFound, SkillPointer, SkillPointerError, Workspace, parse_skill_pointer
from agent_runtime.skills.pointers import skill_pointers
from agent_runtime.skills.refusals import SkillGrantReason, SkillGrantRefused
from agent_runtime.store import WorkspaceStore

__layer__ = "stores"


@dataclass(frozen=True, slots=True)
class WorkspaceSkills:
    workspace_id: str
    realm_id: str | None
    skills: tuple[SkillPointer, ...]
    changed: bool = False


def _workspace_or_refused(workspace_id: str) -> Workspace:
    try:
        return WorkspaceStore().get(str(workspace_id or ""))
    except NotFound:
        raise SkillGrantRefused(SkillGrantReason.WORKSPACE_NOT_FOUND, "no such workspace") from None


def _pointer(skill: str) -> SkillPointer:
    """One skill pointer (``local/<skill>`` or ``realm/<realm>/<skill>``), or the ``invalid_request`` refusal;
    a bare name is refused, never guessed."""
    try:
        return parse_skill_pointer(str(skill))
    except SkillPointerError:
        raise SkillGrantRefused(
            SkillGrantReason.INVALID, f"skill must be a pointer, local/<skill> or realm/<realm>/<skill>: {skill!r}",
        ) from None


def _answer(workspace: Workspace, *, changed: bool = False) -> WorkspaceSkills:
    return WorkspaceSkills(workspace.id, workspace.realm_id, skill_pointers(workspace.skills), changed)


def workspace_skills(workspace_id: str) -> WorkspaceSkills:
    return _answer(_workspace_or_refused(workspace_id))


def agent_skill_pointers(skills: object, workspace_id: str | None) -> tuple[SkillPointer, ...]:
    """An agent's skill pointers for a turn: its effective list (persona, instance overlay applied) and then
    its workspace's own list; an unknown or absent workspace adds nothing."""
    workspace_entries: list[str] = []
    if workspace_id:
        try:
            workspace_entries = list(WorkspaceStore().get(str(workspace_id)).skills)
        except NotFound:
            pass
    return skill_pointers([*(skills or ()), *workspace_entries])


def add_workspace_skill(workspace_id: str, skill: str) -> WorkspaceSkills:
    """Add a skill pointer to the workspace's own list."""
    workspace, pointer = _workspace_or_refused(workspace_id), _pointer(skill)
    changed = pointer not in skill_pointers(workspace.skills)
    if changed:
        workspace.skills = sorted({*workspace.skills, str(pointer)})
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)


def remove_workspace_skill(workspace_id: str, skill: str) -> WorkspaceSkills:
    workspace, pointer = _workspace_or_refused(workspace_id), _pointer(skill)
    changed = str(pointer) in workspace.skills
    if changed:
        workspace.skills = [s for s in workspace.skills if s != str(pointer)]
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)

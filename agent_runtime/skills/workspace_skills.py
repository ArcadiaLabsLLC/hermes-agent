"""A workspace's own skills: read, add (which also puts the skill in the workspace's realm) and remove.

Removing a skill from a workspace leaves the realm's list alone: other workspaces of the realm may
have added it too, and the realm's list is changed through ``runtime.realm.skills.set``.
"""

from __future__ import annotations

from dataclasses import dataclass

from agent_runtime.vocabulary import NotFound
from agent_runtime.vocabulary import Workspace
from agent_runtime.skills.refusals import SkillGrantReason, SkillGrantRefused
from agent_runtime.store import RealmStore, WorkspaceStore, _normalize_skill_selection

__layer__ = "stores"


@dataclass(frozen=True, slots=True)
class WorkspaceSkills:
    workspace_id: str
    realm_id: str | None
    skills: tuple[str, ...]
    changed: bool = False
    realm_added: bool = False


def _workspace_or_refused(workspace_id: str) -> Workspace:
    try:
        return WorkspaceStore().get(str(workspace_id or ""))
    except NotFound:
        raise SkillGrantRefused(SkillGrantReason.WORKSPACE_NOT_FOUND, "no such workspace") from None


def skill_slug(skill: str) -> str:
    """One skill slug in the realm list's shape, or the ``invalid_request`` refusal."""
    try:
        (slug,) = _normalize_skill_selection([skill])
    except ValueError as exc:
        raise SkillGrantRefused(SkillGrantReason.INVALID, str(exc)) from None
    return slug


def _answer(workspace: Workspace, *, changed: bool = False, realm_added: bool = False) -> WorkspaceSkills:
    return WorkspaceSkills(workspace.id, workspace.realm_id, tuple(workspace.skills), changed, realm_added)


def workspace_skills(workspace_id: str) -> WorkspaceSkills:
    return _answer(_workspace_or_refused(workspace_id))


def add_workspace_skill(workspace_id: str, skill: str) -> WorkspaceSkills:
    """Add a skill to the workspace and to its realm's list (the realm first, so a refused realm
    write leaves the workspace as it was)."""
    workspace, slug = _workspace_or_refused(workspace_id), skill_slug(skill)
    realm_added = False
    if workspace.realm_id:
        try:
            _realm, realm_added = RealmStore().add_skill(workspace.realm_id, slug)
        except NotFound:
            raise SkillGrantRefused(SkillGrantReason.REALM_NOT_FOUND, "the workspace's realm is gone") from None
    changed = slug not in workspace.skills
    if changed:
        workspace.skills = sorted({*workspace.skills, slug})
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed, realm_added=realm_added)


def remove_workspace_skill(workspace_id: str, skill: str) -> WorkspaceSkills:
    workspace, slug = _workspace_or_refused(workspace_id), skill_slug(skill)
    changed = slug in workspace.skills
    if changed:
        workspace.skills = [s for s in workspace.skills if s != slug]
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)

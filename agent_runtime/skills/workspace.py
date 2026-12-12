"""A workspace's own skills: read, add and remove. A write touches the workspace only, never its realm."""

from __future__ import annotations

from dataclasses import dataclass

from agent_runtime.vocabulary import NotFound
from agent_runtime.vocabulary import Workspace
from agent_runtime.skills.refusals import SkillGrantReason, SkillGrantRefused
from agent_runtime.store import WorkspaceStore

__layer__ = "stores"


@dataclass(frozen=True, slots=True)
class WorkspaceSkills:
    workspace_id: str
    realm_id: str | None
    skills: tuple[str, ...]
    changed: bool = False


def _workspace_or_refused(workspace_id: str) -> Workspace:
    try:
        return WorkspaceStore().get(str(workspace_id or ""))
    except NotFound:
        raise SkillGrantRefused(SkillGrantReason.WORKSPACE_NOT_FOUND, "no such workspace") from None


def skill_slug(skill: str) -> str:
    """One skill slug (non-empty, no leading dot, no path separator, its own ``safe_path_token`` form), or
    the ``invalid_request`` refusal."""
    from agent_runtime.install_roots import safe_path_token

    slug = str(skill).strip()
    if not slug or slug.startswith(".") or "/" in slug or "\\" in slug or slug != safe_path_token(slug):
        raise SkillGrantRefused(SkillGrantReason.INVALID, f"malformed skill slug: {slug or skill!r}")
    return slug


def _answer(workspace: Workspace, *, changed: bool = False) -> WorkspaceSkills:
    return WorkspaceSkills(workspace.id, workspace.realm_id, tuple(workspace.skills), changed)


def workspace_skills(workspace_id: str) -> WorkspaceSkills:
    return _answer(_workspace_or_refused(workspace_id))


def add_workspace_skill(workspace_id: str, skill: str) -> WorkspaceSkills:
    """Add a skill to the workspace's own list."""
    workspace, slug = _workspace_or_refused(workspace_id), skill_slug(skill)
    changed = slug not in workspace.skills
    if changed:
        workspace.skills = sorted({*workspace.skills, slug})
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)


def remove_workspace_skill(workspace_id: str, skill: str) -> WorkspaceSkills:
    workspace, slug = _workspace_or_refused(workspace_id), skill_slug(skill)
    changed = slug in workspace.skills
    if changed:
        workspace.skills = [s for s in workspace.skills if s != slug]
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)

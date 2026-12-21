"""A workspace's own skills, each a pointer to where it lives: read, add and remove. A write touches the
workspace only, never its realm's skills folder.

A realm's workspace record is a realm sync artifact (its ``skills`` reach the team on the next publish), so
a change to it is made only by someone who may publish that realm: the realms door's answer
(``realm_sync.may_publish``), refused ``publish_right_required`` with the realm's own code as ``detail``. A
workspace in no realm is this machine's own and is not checked, as slot declarations are not."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from agent_runtime.vocabulary import NotFound, SkillPointer, SkillPointerError, Workspace, parse_skill_pointer
from agent_runtime.skills.pointers import resolve_skill_pointer, skill_pointers
from agent_runtime.skills.refusals import SkillGrantReason, SkillGrantRefused
from agent_runtime.store import WorkspaceStore

if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential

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


def _require_publish_right(workspace: Workspace, credential: RealmSyncCredential | None) -> None:
    """Return when the caller may change ``workspace``'s own list: it is in no realm, or the caller may publish
    its realm. Otherwise ``publish_right_required`` (``realm_not_found`` for a realm this machine lost)."""
    if not workspace.realm_id:
        return
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_membership import may_publish
    from agent_runtime.store import RealmStore

    try:
        realm = RealmStore().get(workspace.realm_id)
    except NotFound:
        raise SkillGrantRefused(SkillGrantReason.REALM_NOT_FOUND, "the workspace's realm is gone") from None
    try:
        may_publish(realm, credential)
    except RealmSyncError as exc:
        raise SkillGrantRefused(SkillGrantReason.PUBLISH_RIGHT_REQUIRED,
                                "only someone who may publish the workspace's realm changes its skills",
                                detail=exc.code) from None


def add_workspace_skill(workspace_id: str, skill: str,
                        credential: RealmSyncCredential | None = None) -> WorkspaceSkills:
    """Add a skill pointer to the workspace's own list: the pointed skill must resolve where it points."""
    workspace, pointer = _workspace_or_refused(workspace_id), _pointer(skill)
    # MUTATION: drop this check and test_a_realm_workspace_skill_change_needs_the_publish_right reddens.
    _require_publish_right(workspace, credential)
    # MUTATION: drop this check and test_adding_a_skill_that_is_not_there_is_refused reddens.
    if resolve_skill_pointer(pointer).candidate is None:
        raise SkillGrantRefused(SkillGrantReason.SKILL_NOT_FOUND, f"no skill {pointer.skill!r} where {skill!r} points")
    changed = pointer not in skill_pointers(workspace.skills)
    if changed:
        workspace.skills = sorted({*workspace.skills, str(pointer)})
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)


def remove_workspace_skill(workspace_id: str, skill: str,
                           credential: RealmSyncCredential | None = None) -> WorkspaceSkills:
    """Remove a skill pointer from the workspace's own list (a pointer whose skill is gone included)."""
    workspace, pointer = _workspace_or_refused(workspace_id), _pointer(skill)
    # MUTATION: drop this check and test_a_realm_workspace_skill_change_needs_the_publish_right reddens.
    _require_publish_right(workspace, credential)
    changed = str(pointer) in workspace.skills
    if changed:
        workspace.skills = [s for s in workspace.skills if s != str(pointer)]
        workspace = WorkspaceStore().save(workspace)
    return _answer(workspace, changed=changed)

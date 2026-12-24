"""Authorize and review the full install-wide consequences of sharing a skill."""
from __future__ import annotations

from agent_runtime.agents import AgentStore, PersonaInstanceStore, agent_path, persona_instance_path
from agent_runtime.realms.membership.skill_repoint import repoint_agent_skill
from agent_runtime.realms.membership.skill_share import (
    copy_skill_into_realm, realm_folder_skills, share_skill_into_realm, skill_share_plan,
)
from agent_runtime.store import WorkspaceStore, workspace_path
from agent_runtime.vocabulary import SkillPointerError, parse_skill_pointer, skill_pointer_row
from agent_runtime.realm_git import compare, digest, seal, tips, tree_digest
from agent_runtime.realm_sync import transaction
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_git import sync_repo_path
from agent_runtime.realm_sync import invalid, text
from .realm_selection import require_publish

__layer__ = "lanes"


def _references(realm, pointer):
    old = str(pointer)
    workspaces = WorkspaceStore().list_all(include_archived=True)
    agents = [agent_path(item.id) for item in AgentStore().list_all() if old in (item.skills or ())]
    scan = PersonaInstanceStore().scan_all()
    if scan.unreadable:
        raise RealmSyncError("share_incomplete", "Cannot verify the instance inventory.")
    owners = {ws.id: ws.realm_id for ws in workspaces}
    affected = {ws.id for ws in workspaces if old in (ws.skills or ())}
    for item in scan.instances:
        if old in (item.skill_overrides or ()):
            agents.append(persona_instance_path(item.id))
            if item.workspace_id and owners.get(item.workspace_id, "") not in (None, realm.id):
                raise RealmSyncError("publish_right_required", "Another realm owns a reference.")
    if any(owners[key] not in (None, realm.id) for key in affected):
        raise RealmSyncError("publish_right_required", "Another realm owns a reference.")
    return agents, [workspace_path(key) for key in sorted(affected)]


def skills(name, scope, p, credential):
    from agent_runtime.realm_git import realm_has_clone
    realm = scope.realm
    if name == "skills.list":
        return scope.result() | dict(realm_id=realm.id, cloned=realm_has_clone(realm),
                                     skills=realm_folder_skills(realm.id))
    require_publish(realm, credential)
    try:
        pointer = parse_skill_pointer(text(p, "pointer"))
    except SkillPointerError:
        invalid("pointer")
    source, destination, new = skill_share_plan(pointer, realm.id)
    copied = pointer.realm_id is not None  # a realm keeps its folder, and nothing that points at it moves
    agents, workspaces = ([], []) if copied else _references(realm, pointer)
    files = agents + workspaces
    tree = tree_digest(source)
    revision = seal("share", scope.key, str(pointer), str(source), str(destination), tree,
                    tips(sync_repo_path(realm)), sorted((str(path), digest(path)) for path in files))
    result = scope.result("install_references") | dict(old=skill_pointer_row(pointer), new=skill_pointer_row(new),
                                                      dry_run=p["dry_run"], copied=copied)
    if p["dry_run"]:
        if "expected_share_revision" in p:
            invalid("expected_share_revision")
        return dict(result, share_revision=revision, agents_affected=len(agents), workspaces_affected=len(workspaces))
    compare(p.get("expected_share_revision"), revision, "row_changed")

    def verify(folder):
        if tree_digest(folder) != tree:
            raise RealmSyncError("row_changed", "The skill changed during sharing.")

    with transaction(realm.id, "share", files):
        moved = copy_skill_into_realm(pointer, realm.id, verify=verify) if copied else share_skill_into_realm(
            pointer, realm.id, repoint_agents=repoint_agent_skill, verify=verify,
            expected_counts=(len(agents), len(workspaces)))
    return dict(result, agents_repointed=moved.agents_repointed, workspaces_repointed=moved.workspaces_repointed)

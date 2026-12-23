"""A workspace has its own skills: list, add and remove write the workspace only and never its realm (no
realm grants its skills: RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES). A realm's workspace changes
only for someone who may publish the realm, and add takes only a skill that is there
(RT-PKG-A-WORKSPACES-SKILLS-CHANGE-ONLY-FOR-SOMEONE-WHO-MAY-PUBLISH-ITS-REALM).

Tested at the consumer's door, the serve's methods; witnesses are the stores, never the reply alone.
"""

from __future__ import annotations

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.vocabulary import to_jsonable
from agent_runtime.store import RealmStore, WorkspaceStore


ROW = {"pointer": "local/research", "skill": "research", "source": "local"}


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": method, "params": params})


@pytest.fixture(autouse=True)
def _research_skill():
    manifest = get_shared_skills_dir() / "research" / "SKILL.md"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("---\nname: research\ndescription: dig\n---\ndig\n", encoding="utf-8")


def _realm_workspace():
    realm = RealmStore().create(name="Studio")
    workspace = WorkspaceStore().create(name="Roadmap", realm_id=realm.id)
    return realm, workspace


def test_a_workspace_skill_is_the_workspaces_alone():
    """KILLING MUTATION (run 2026-12-11): skip the ``WorkspaceStore().save`` in ``add_workspace_skill`` -> the
    stored workspace lacks ``research``, red."""
    realm, workspace = _realm_workspace()
    realm_before = to_jsonable(RealmStore().get(realm.id))
    reply = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="local/research")
    assert reply["result"] == {"workspace_id": workspace.id, "realm_id": realm.id, "skills": [ROW],
                               "added": True}
    assert WorkspaceStore().get(workspace.id).skills == ["local/research"]
    assert _rpc("runtime.workspace.skills.list", workspace_id=workspace.id)["result"]["skills"] == [ROW]
    removed = _rpc("runtime.workspace.skills.remove", workspace_id=workspace.id, skill="local/research")["result"]
    assert (removed["skills"], removed["removed"]) == ([], True)
    assert WorkspaceStore().get(workspace.id).skills == []
    assert to_jsonable(RealmStore().get(realm.id)) == realm_before


def test_a_bad_skill_or_an_unknown_workspace_changes_nothing():
    _realm, workspace = _realm_workspace()
    bad = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="../escape")
    assert bad["error"]["data"]["reason"] == "invalid_request"
    gone = _rpc("runtime.workspace.skills.add", workspace_id="ws_nobody", skill="local/research")
    assert gone["error"]["data"]["reason"] == "workspace_not_found"
    assert WorkspaceStore().get(workspace.id).skills == []


def test_adding_a_skill_that_is_not_there_is_refused():
    """KILLING MUTATION (run 2026-12-12): drop the ``resolve_skill_pointer`` check in ``add_workspace_skill`` ->
    the pointer is stored, red."""
    _realm, workspace = _realm_workspace()
    for pointer in ("local/nothing-here", "realm/realm_nobody/research"):
        reply = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill=pointer)
        assert reply["error"]["data"]["reason"] == "skill_not_found"
    assert WorkspaceStore().get(workspace.id).skills == []


def test_a_realm_workspace_skill_change_needs_the_publish_right(monkeypatch):
    """Without the realm's publish right add and remove refuse ``publish_right_required`` (the realm's own code as
    ``detail``) and change nothing; with it they land; a workspace in no realm is this machine's own.

    KILLING MUTATION (run 2026-12-12): drop the ``_require_publish_right`` call in ``add_workspace_skill`` (and,
    separately, in ``remove_workspace_skill``) -> the change lands without the right, red."""
    from agent_runtime.realm_kit import MembershipDecision, RealmMembershipProvider

    _realm, workspace = _realm_workspace()
    allowed = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="local/research")
    assert allowed["result"]["added"] is True  # positive control: the server-less realm's local allow stub
    monkeypatch.setattr(RealmMembershipProvider, "authorize",
                        lambda self, realm, action: MembershipDecision(False, "role_insufficient", "no"))
    removed = _rpc("runtime.workspace.skills.remove", workspace_id=workspace.id, skill="local/research")
    assert removed["error"]["data"] == {"reason": "publish_right_required", "detail": "role_insufficient"}
    assert WorkspaceStore().get(workspace.id).skills == ["local/research"]
    stored = WorkspaceStore().get(workspace.id)
    stored.skills = []
    WorkspaceStore().save(stored)
    added = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="local/research")
    assert added["error"]["data"]["reason"] == "publish_right_required"
    assert WorkspaceStore().get(workspace.id).skills == []
    own = WorkspaceStore().create(name="Mine")  # in no realm: this machine's own, never asked
    assert _rpc("runtime.workspace.skills.add", workspace_id=own.id, skill="local/research")["result"]["added"]


def test_a_credential_that_is_not_one_is_refused():
    _realm, workspace = _realm_workspace()
    reply = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="local/research",
                 credential={"schema_version": 0})
    assert reply["error"]["data"]["reason"] == "invalid_request"
    assert WorkspaceStore().get(workspace.id).skills == []

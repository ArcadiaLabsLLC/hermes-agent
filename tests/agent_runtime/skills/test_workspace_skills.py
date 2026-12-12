"""A workspace has its own skills: list, add and remove write the workspace only and never its realm (no
realm grants its skills: RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES).

Tested at the consumer's door, the serve's methods; witnesses are the stores, never the reply alone.
"""

from __future__ import annotations

from agent_runtime import serve_rpc
from agent_runtime.vocabulary import to_jsonable
from agent_runtime.store import RealmStore, WorkspaceStore


ROW = {"pointer": "local/research", "skill": "research", "source": "local"}


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": method, "params": params})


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

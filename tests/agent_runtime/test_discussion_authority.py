"""Exercise the dispatcher and the workspace owners at the private discussion boundary."""
from types import SimpleNamespace

import pytest

from agent_runtime.serve import RpcContext, handle_request
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_COMPUTER, STDIO_OWNER, RpcCaller
from tests.agent_runtime.peer_calls._bound_computer import caller_context
from tests.agent_runtime.test_discussion_edits import OWNER, OTHER, _save
from tests.agent_runtime.test_discussion_runtime import engine, begin, wait_until


def _request(context, operation, **params):
    return handle_request(dict(jsonrpc="2.0", id=1, method="runtime.discussion."+operation,
                               params=dict(workspace_id="ws", **params)), context)


@pytest.mark.parametrize("device", [True, False])
def test_paired_identity_controls_private_rows(engine, device, monkeypatch):
    from agent_runtime.serve.rpc.serve_rpc import channel
    service, _ = engine
    assert "result" in _save(service, owner=OTHER)
    if device:
        monkeypatch.setattr(channel, "_device_identity", lambda _: ("phone", OWNER))
        caller = RpcCaller(kind=CALLER_DEVICE, device_id="dev_phone", device_tier="console")
    else:
        caller = RpcCaller(kind=CALLER_COMPUTER, transport="gateway", connection_key="lane-1",
                           computer_id="cmp-1", computer_grant="account")
    context = caller_context(caller, account=OWNER, discussions=lambda: service)
    foreign = _request(context, "table.list", client_scope=OTHER)
    assert foreign["error"]["data"]["reason"] == "device_account_mismatch"
    empty = _request(context, "table.list")
    assert empty["result"]["records"] == [], empty
    assert _request(context, "table.get", table_id="t")["error"]["data"]["reason"] == "definition_not_found"
    assert "result" in _save(service, owner=OWNER)
    assert _request(context, "table.get", table_id="t")["result"]["record"]["revision"] == 1


def test_operator_reads_and_stops_but_cannot_create(engine):
    service, _ = engine
    run = begin(service)
    context = RpcContext(caller=STDIO_OWNER, discussions=lambda: service)
    rid = run["run_id"]
    wait_until(lambda: service.runs.get(rid)["phase"] == "open")
    assert _request(context, "run.list")["result"]["runs"][0]["run_id"] == rid
    seen = _request(context, "run.get", run_id=rid)["result"]["run"]
    assert seen["run_id"] == rid
    for operation, args in (("run.start", dict(table_id="table", expect_revision=1, topic="test")),
                            ("table.delete", dict(table_id="table", expect_revision=1))):
        result = _request(context, operation, idempotency_key="operator", **args)
        assert result["error"]["data"] == {"reason": "scope_denied"}
    assert "result" in _request(context, "run.stop", run_id=rid, expect_revision=seen["revision"],
                                idempotency_key="stop")


def test_project_membership_is_batched_and_local_files_stay_private(monkeypatch):
    from agent_runtime import realms
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.workspaces.project_files.agent_tree import account_workspaces, project_permitted

    workspaces = {key: SimpleNamespace(id=key, name=key, created_at=1, realm_id=None if key=="local" else "r", archived=key=="old")
                  for key in ("local", "a", "b", "old", "removed")}
    realm = SimpleNamespace(id="r", server_id="server", archived=False,
                            workspace_ids=set(workspaces), deleted_workspace_ids={"removed"})
    monkeypatch.setattr(WorkspaceStore, "list_all", lambda self, *, include_archived=False:
                        [w for w in workspaces.values() if include_archived or not w.archived])
    monkeypatch.setattr(WorkspaceStore, "get", lambda self, key: workspaces[key])
    monkeypatch.setattr(RealmStore, "list_all", lambda self: [realm])
    monkeypatch.setattr(RealmStore, "get", lambda self, key: realm)
    revoked, decisions = set(), []

    def authorize(r, op):
        decisions.append((r.id, op))
        return SimpleNamespace(allowed=op=="pull")

    monkeypatch.setattr(realms, "read_realm_revocation", lambda key: True if key in revoked else None)
    monkeypatch.setattr(realms, "load_realm_sync_credential", lambda *, expected_scope: expected_scope)
    monkeypatch.setattr(realms, "select_membership_provider", lambda r, c:
                        SimpleNamespace(authorize=authorize) if c == OWNER else None)
    visible = account_workspaces(OWNER)
    assert set(visible) == {"local", "a", "b", "old"}
    assert visible["a"].current(write=False)
    realm.server_id = "replacement"
    assert not visible["a"].current(write=False)
    realm.server_id = "server"
    assert decisions == [("r", "pull")]
    reader = SimpleNamespace(scope=OWNER, operator=False)
    assert not project_permitted("local", reader, write=False)
    assert project_permitted("a", reader, write=False)
    assert not project_permitted("a", reader, write=True)
    assert not account_workspaces(OWNER, workspace_id="a", write=True)
    assert set(account_workspaces(OTHER)) == {"local"}
    revoked.add("r")
    assert not visible["a"].current(write=False)
    assert set(account_workspaces(OWNER)) == {"local"}
    assert not project_permitted("a", reader, write=False)

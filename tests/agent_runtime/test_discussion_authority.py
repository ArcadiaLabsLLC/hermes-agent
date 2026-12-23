"""Exercise the dispatcher and the workspace owners at the private discussion boundary."""

import pytest

from agent_runtime.serve_methods import RpcContext, handle_request
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_COMPUTER, STDIO_OWNER, RpcCaller
from tests.agent_runtime.peer_calls._bound_computer import caller_context
from tests.agent_runtime.test_discussion_edits import OWNER, OTHER, _save
from tests.agent_runtime.test_discussion_runtime import engine, begin, wait_until


def _request(context, operation, **params):
    return handle_request(dict(jsonrpc="2.0", id=1, method="runtime.discussion."+operation,
                               params=dict(workspace_id="ws", **params)), context)


@pytest.mark.parametrize("device", [True, False])
def test_paired_identity_controls_private_rows(engine, device, monkeypatch):
    from agent_runtime.serve_methods.serve_rpc import caller_scope
    service, _ = engine
    assert "result" in _save(service, owner=OTHER)
    if device:
        monkeypatch.setattr(caller_scope, "device_identity", lambda _: ("phone", OWNER))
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


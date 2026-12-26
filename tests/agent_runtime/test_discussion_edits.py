"""The authenticated definition RPCs share one journal, scope and notification stream."""
from contextlib import closing
import sqlite3

import pytest

from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS
from agent_runtime.serve_methods import RpcContext, handle_request
from agent_runtime.rpc_methods import discussion
from agent_runtime.vocabulary import STDIO_OWNER
from tests.agent_runtime.asked_lanes import all_told
from tests.agent_runtime.test_discussion_definitions import table_value
from tests.agent_runtime.test_discussion_runtime import engine

OWNER, OTHER = "a"*64, "b"*64
TABLE = table_value()
PRESET = dict(name="Workshop", preferred_capacity="auto", configuration=TABLE["configuration"])


def _call(service, operation, *, owner=OWNER, watch=None, **values):
    context = RpcContext(caller=STDIO_OWNER, discussions=lambda: service,
                         connection_key=watch[0] if watch else None, emit=watch[1].append if watch else None)
    params = {"workspace_id": "ws", "client_scope": owner, **values}
    return handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion."+operation,
                           "params": params}, context)


def _save(service, key="first", **kwargs):
    return _call(service, "table.save", table_id="t", expect_revision=0, idempotency_key=key,
                 spec=TABLE, **kwargs)


def test_private_definitions_do_not_cross_an_account_or_admission(engine):
    service, _ = engine
    assert _save(service)["result"]["record"]["revision"] == 1
    assert _call(service, "preset.save", preset_id="p", spec=PRESET, idempotency_key="recipe",
                 expect_revision=0)["result"]["record"]["revision"] == 1
    for kind, target in (("table", "t"), ("preset", "p")):
        assert _call(service, kind+".list", owner=OTHER)["result"]["records"] == []
        fields = {kind+"_id": target}
        reads = [("get", {})] if kind == "table" else []  # a preset is read by its list alone
        for op, params in (*reads, ("delete", dict(idempotency_key="remove", expect_revision=1))):
            error = _call(service, kind+"."+op, owner=OTHER, **fields, **params)["error"]
            assert error["code"] == 4001
            assert error["data"] == {"reason": "definition_not_found", "field": kind+"_id"}
    start = dict(table_id="t", expect_revision=1, idempotency_key="start", topic="Private")
    assert _call(service, "run.start", owner=OTHER, **start)["error"]["data"]["reason"] == "definition_not_found"
    assert _save(service, owner=OTHER)["result"]["record"]["revision"] == 1
    load = dict(table_id="t", preset_id="p", expect_preset_revision=1, expect_revision=1, idempotency_key="load")
    assert _call(service, "table.load_preset", owner=OTHER, **load)["error"]["data"]["field"] == "preset_id"
    assert _call(service, "table.get", table_id="t", owner=OWNER)["result"]["record"]["revision"] == 1


def test_every_edit_replays_the_frozen_result_and_only_commits_notify(engine):
    service, _ = engine
    watch, foreign = (object(), []), (object(), [])
    try:
        for scope, sink in ((OWNER, watch), (OTHER, foreign)):
            assert _call(service, "subscribe", owner=scope, watch=sink)["result"]["definition_seq"] == 0
        inputs = [
            ("table.save", dict(table_id="t", expect_revision=0, spec=TABLE)),
            ("preset.save", dict(preset_id="p", expect_revision=0, spec=PRESET)),
            ("table.load_preset", dict(table_id="t", expect_revision=1, preset_id="p", expect_preset_revision=1)),
            ("preset.delete", dict(preset_id="p", expect_revision=1)),
            ("table.revert", dict(table_id="t", expect_revision=2)),
            ("table.custom", dict(table_id="t", expect_revision=3)),
            ("table.delete", dict(table_id="t", expect_revision=4)),
        ]
        committed = []
        for i, (method, args) in enumerate(inputs, 1):
            args["idempotency_key"] = str(i)
            result = _call(service, method, **args)
            kind, action = method.split(".")
            target = dict(kind=kind, workspace_id="ws", definition_id=args[kind+"_id"],
                          revision=args["expect_revision"]+1)
            if action == "delete":
                assert result["result"]["deleted"] == target
            else:
                assert result["result"]["record"]["revision"] == target["revision"]
            all_told()
            assert watch[1][-1]["params"] == dict(target, definition_seq=i, deleted=action=="delete")
            assert len(watch[1]) == i
            assert _call(service, method, **dict(args, idempotency_key="fresh"+str(i)))["error"]["data"][
                "reason"] == "stale_revision"
            all_told()
            assert len(watch[1]) == i and not foreign[1]
            committed.append(result)
        for (method, args), original in zip(inputs, committed, strict=True):
            assert _call(service, method, **args) == original
            error = _call(service, method, **dict(args, expect_revision=12))["error"]
            assert error["code"] == 4090
            assert error["data"] == {"reason": "idempotency_conflict", "field": "idempotency_key"}
        all_told()
        assert len(watch[1]) == 7
        DISCUSSION_SUBSCRIPTIONS.release(watch[0])
        _save_new = _call(service, "table.save", table_id="u", expect_revision=0, spec=TABLE, idempotency_key="u")
        assert "result" in _save_new
        assert _call(service, "subscribe", watch=watch)["result"]["definition_seq"] == 8
        assert [r["definition_id"] for r in _call(service, "table.list")["result"]["records"]] == ["u"]
        all_told()
        assert len(watch[1]) == 7 and not foreign[1]
    finally:
        for key, _ in (watch, foreign):
            DISCUSSION_SUBSCRIPTIONS.release(key)


def test_revocation_stops_replay_and_delivery(engine, monkeypatch):
    service, _ = engine
    watch = (object(), [])
    allowed = discussion.authorize_call
    revoked = set()

    def authorize(tier, caller, *, method):
        from types import SimpleNamespace
        if method in revoked:
            return SimpleNamespace(ok=False)
        return allowed(tier, caller, method=method)

    monkeypatch.setattr(discussion, "authorize_call", authorize)
    try:
        assert _call(service, "subscribe", watch=watch)["result"]["definition_seq"] == 0
        revoked.add("runtime.discussion.subscribe")
        assert "result" in _save(service)
        all_told()
        assert not watch[1] and not DISCUSSION_SUBSCRIPTIONS.watching("ws")
        revoked.add("runtime.discussion.table.save")
        assert _save(service)["error"]["data"] == {"reason": "scope_denied"}
    finally:
        DISCUSSION_SUBSCRIPTIONS.release(watch[0])


def test_receipt_and_target_abort_together(engine):
    service, _ = engine
    with closing(sqlite3.connect(service.db_path)) as conn, conn:
        conn.execute("""CREATE TRIGGER refuse_receipt BEFORE UPDATE ON mc_discussion_edits
            BEGIN SELECT RAISE(ABORT,'break before commit'); END""")
    assert _save(service)["error"]["data"]["reason"] == "storage_unavailable"
    assert _call(service, "table.list")["result"]["records"] == []
    with closing(sqlite3.connect(service.db_path)) as conn, conn:
        assert conn.execute("SELECT count(*) FROM mc_discussion_edits").fetchone()[0] == 0
        conn.execute("DROP TRIGGER refuse_receipt")
    assert _save(service)["result"]["record"]["revision"] == 1


def test_edit_reserves_under_immediate_writer(engine, monkeypatch):
    service, _ = engine
    statements = []
    connect = service.definitions._connect

    def trace():
        conn = connect()
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(service.definitions, "_connect", trace)
    assert "result" in _save(service)
    start = statements.index("BEGIN IMMEDIATE")
    reserve = next(i for i, sql in enumerate(statements) if "INSERT INTO mc_discussion_edits" in sql)
    effect = next(i for i, sql in enumerate(statements) if "INSERT INTO mc_discussion_definitions" in sql)
    assert start < reserve < effect < statements.index("COMMIT", effect)


def test_principal_and_archival_are_enforced(engine, monkeypatch):
    from agent_runtime.chats import ChatPrincipal
    from agent_runtime.discussions import execute_discussion, DiscussionError
    from types import SimpleNamespace
    service, context = engine
    assert "result" in _save(service)
    for principal in (None, ChatPrincipal(client_scope=OTHER), ChatPrincipal()):
        with pytest.raises(DiscussionError, match="scope denied"):
            execute_discussion(service, "table.get", dict(workspace_id="ws", table_id="t", client_scope=OWNER),
                               actor_id="operator", principal=principal)
    archived = SimpleNamespace(id="ws", name="Ws", archived=True, realm_id=None, created_at=1)
    monkeypatch.setattr(context, "workspace", lambda _: archived)
    assert _call(service, "table.get", table_id="t")["result"]["record"]["revision"] == 1
    assert _save(service)["error"]["data"]["reason"] == "workspace_archived"
    monkeypatch.setattr(context, "authorized_workspaces", lambda *args, **kwargs: {})
    hidden = _save(service)["error"]["data"]
    assert hidden == {"reason": "workspace_not_found", "field": "workspace_id"}
    assert _call(service, "run.list")["result"]["runs"] == []


def test_revocation_cancels_before_next_native_turn(engine, monkeypatch):
    from tests.agent_runtime.test_discussion_runtime import begin, wait_until
    service, context = engine
    allowed = context.authorized_workspaces
    # Admission has a grant. The first background dispatch observes its loss.
    def authorize(owner, **kwargs):
        import threading
        if threading.current_thread() is not threading.main_thread():
            return {}
        return allowed(owner, **kwargs)

    monkeypatch.setattr(context, "authorized_workspaces", authorize)
    run = begin(service)
    wait_until(lambda: context.calls or service.runs.get(run["run_id"])["phase"] == "paused")
    assert not context.calls
    assert [task["status"] for task in service.view("ws", run["run_id"])["tasks"]] == ["cancelled"]

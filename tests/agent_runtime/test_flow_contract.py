"""Revision 18 at the public console boundary, including cross-account notices."""
import json

from agent_runtime.agents import PersonaInstanceStore, persona_instances_dir
from agent_runtime.flow_charts import FlowGraphStore
from agent_runtime.realm_families.flow_graph_sync import apply_flow_graph_pull
from agent_runtime.serve import release_all, serve_rpc
from agent_runtime.store import EventLog
from agent_runtime.workspaces import Access, AccessCheck
from tests.agent_runtime.test_chat_list_moves_push import _Watcher
from tests.agent_runtime.test_flow_chart_and_steering_reads import _call, _chart, _result
from tests.agent_runtime.test_flow_graph import _three_instances
from tests.agent_runtime.test_flow_graph_sync_pull import GRAPH_ID, OWNER, _body, _publish
from tests.waiting import wait_until

APPLY = "runtime.flow.apply"
GET = "runtime.flow.get"
LIST = "runtime.flow.list"
CHANGED = "flow_graph.changed"
ACCOUNT = "a" * 64


def _grant(monkeypatch, decide):
    """Stand in for the workspace access rule's answer (``workspaces.AccessCheck``): *decide(reader, write)*."""

    def answer(self, _subject):
        return Access.ALLOWED if self.reader.unbounded or decide(self.reader, self.write) else Access.DENIED

    monkeypatch.setattr(AccessCheck, "workspace", answer)
    monkeypatch.setattr(AccessCheck, "instance", answer)


def _changes():
    return [e.payload for e in EventLog().tail(100) if e.type == CHANGED]


def _save(graph, expected=None, **extra):
    return _result(APPLY, dict(graph=graph, expected_revision=expected, **extra))


def test_guard_and_disk_cutover(isolate_agent_runtime_root):
    graph = _body()
    for bad in ({}, {"expected_revision": True}, {"expected_revision": 1.0}, {"expected_revision": 0},
                {"expected_revision": None, "dry_run": True}, {"expected_revision": None, "request_id": ""}):
        assert _call(APPLY, dict(graph=graph, **bad))["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
    assert not _changes()
    assert _save(graph)["revision"] == 1
    path = isolate_agent_runtime_root / "flow_graphs" / f"{GRAPH_ID}.json"
    legacy = json.loads(path.read_bytes())
    del legacy["revision"]
    path.write_text(json.dumps(legacy), encoding="utf-8")
    before = path.read_bytes()
    assert _result(GET, {"graph_id": GRAPH_ID})["revision"] == 1
    assert _result(LIST)["flow_charts"][0]["revision"] == 1
    for expected in (None, 3):
        error = _call(APPLY, {"graph": _body(x=30), "expected_revision": expected})["error"]
        assert error["code"] == serve_rpc.ERR_CONFLICT
        assert error["data"]["reason"] == "stale_revision"
        assert error["data"]["current_revision"] == 1
    assert path.read_bytes() == before
    assert len(_changes()) == 1
    assert _save(_body(x=33), 1)["revision"] == 2
    assert json.loads(path.read_bytes())["revision"] == 2
    FlowGraphStore().archive(GRAPH_ID, isolate_agent_runtime_root / "archive")
    assert _save(graph)["revision"] == 3


def test_stale_never_enters_steering(monkeypatch):
    store, a, b, c = _three_instances()
    _save(_chart(a.id))
    calls = []
    toggle = PersonaInstanceStore.toggle_steering_owner

    def observe(*args, **kwargs):
        calls.append(args)
        return toggle(*args, **kwargs)

    monkeypatch.setattr(PersonaInstanceStore, "toggle_steering_owner", observe)
    reply = _call(APPLY, {"graph": _chart(a.id, c.id), "expected_revision": None})
    assert calls == [] and not store.get(c.id).steered_by
    assert reply["error"]["data"]["reason"] == "stale_revision"
    assert len(_changes()) == 1


def test_retry_is_the_original_outcome(monkeypatch):
    store, a, b, c = _three_instances()
    chart = _chart(a.id, c.id)
    first = _save(chart, request_id="same")
    assert first["changed_count"] == 1
    writes = []
    original = FlowGraphStore._replace

    def record(*args):
        writes.append(args)
        return original(*args)

    monkeypatch.setattr(FlowGraphStore, "_replace", record)
    calls = []
    monkeypatch.setattr(PersonaInstanceStore, "toggle_steering_owner", lambda *args, **kw: calls.append(args))
    assert _save(json.dumps(chart, sort_keys=True), request_id="same") == first
    assert not writes and not calls and len(_changes()) == 1
    for changed, revision in ((dict(chart, zoom=4), None), (chart, 1), (_chart(b.id), None)):
        params = dict(graph=changed, expected_revision=revision, request_id="same")
        reply = _call(APPLY, params)
        assert reply.get("error", {}).get("data", {}).get("reason") == "idempotency_conflict"
    assert not writes and not calls and len(_changes()) == 1
    assert store.get(c.id).steered_by == [a.id]


def test_scope_precedes_conflict_and_replay(monkeypatch):
    _, a, b, c = _three_instances()
    chart = _chart(a.id, c.id)
    graph_id = chart["graph_id"]
    _save(chart, request_id="shared")
    _grant(monkeypatch, lambda reader, write: False)
    scope = {"client_scope": ACCOUNT}
    assert _result(LIST, scope)["flow_charts"] == []
    assert _call(GET, dict(scope, graph_id=graph_id))["error"]["data"]["reason"] == "scope_denied"
    params = dict(scope, graph=chart, expected_revision=None, request_id="shared")
    assert _call(APPLY, params)["error"]["data"]["reason"] == "scope_denied"
    assert len(_changes()) == 1
    _grant(monkeypatch, lambda reader, write: reader.scope == ACCOUNT and not write)
    assert _result(GET, dict(scope, graph_id=graph_id))["revision"] == 1
    assert _call(APPLY, params)["error"]["data"]["reason"] == "scope_denied"
    _grant(monkeypatch, lambda reader, write: reader.scope == ACCOUNT)
    assert _call(APPLY, params)["error"]["data"]["reason"] == "stale_revision"
    assert _result(APPLY, dict(params, expected_revision=1))["revision"] == 2
    assert _save(chart, request_id="shared")["revision"] == 1


def test_only_readers_hear_committed_layout_and_adoption(tmp_path, monkeypatch):
    _, a, b, c = _three_instances()
    chart = _chart(a.id)
    granted = {ACCOUNT}
    _grant(monkeypatch, lambda reader, write: reader.scope in granted)
    local, allowed, denied = (_Watcher("flow-local", None), _Watcher("flow-a", ACCOUNT), _Watcher("flow-b", "b" * 64))

    def notices(reader):
        return [frame["params"] for frame in reader.frames if frame["method"] == CHANGED]

    try:
        _save(chart)
        _save(dict(chart, zoom=5), 1, request_id="layout")
        _save(dict(chart, zoom=5), 1, request_id="layout")
        assert "error" in _call(APPLY, dict(graph=chart, expected_revision=1))
        wait_until(lambda: len(notices(allowed)) >= 2, timeout=8)
        granted.clear()
        _save(dict(chart, zoom=6), 2)
        pull = apply_flow_graph_pull("realm_a", _publish(tmp_path, _body()), live_instance_ids={OWNER})
        assert pull.adopted == [GRAPH_ID]
        wait_until(lambda: len(notices(local)) >= 4, timeout=8)
        expected = [{"graph_id": f"runtime_{a.id}", "owner_instance_id": a.id, "revision": n} for n in (1, 2, 3)]
        expected.append({"graph_id": GRAPH_ID, "owner_instance_id": OWNER, "revision": 1})
        assert _changes() == expected
        assert notices(local) == expected
        assert notices(allowed) == expected[:2]
        assert not notices(denied)
    finally:
        for watcher in (local, allowed, denied):
            release_all(watcher.context.connection_key)
        from agent_runtime.serve.socket import list_changes

        wait_until(lambda: list_changes._follower is None, timeout=5)


def test_scan_coverage_and_departure_fail_closed(monkeypatch):
    store, a, b, c = _three_instances()
    chart = _chart(a.id, c.id)
    _save(chart)

    from agent_runtime.store import WorkspaceStore

    empty = WorkspaceStore().create(name="Empty").id

    def read():
        return _result("runtime.persona.instance.steering", {"workspace_id": empty})

    assert read()["complete"] is True
    (persona_instances_dir() / "broken.json").write_text("{", encoding="utf-8")
    for reason in ("instance_scan_partial", "instance_scan_unavailable"):
        result = read()
        assert result["complete"] is False and result["reason"] == reason
        reply = _call(APPLY, {"graph": _chart(a.id), "expected_revision": 1})
        assert reply.get("error", {}).get("data", {}).get("reason") == reason
        assert store.get(c.id).steered_by == [a.id]
        assert len(_changes()) == 1

        def unavailable(self):
            raise OSError("instance directory unavailable")

        monkeypatch.setattr(PersonaInstanceStore, "scan_all", unavailable)


def test_third_chart_and_typed_edges():
    from tests.agent_runtime.persona_instance_mint import mint_instance

    store, a, b, c = _three_instances()
    d = mint_instance("profile:four", store=store)
    for lead in (a, b, d):
        assert _save(_chart(lead.id, c.id))["failed_count"] == 0
    assert store.get(c.id).steered_by == [a.id, b.id, d.id]
    assert len(_result(LIST, {"instance_id": c.id})["flow_charts"]) == 3
    chart = _chart(c.id, a.id, "personainst_unknown")
    chart["nodes"].append({"id": "empty"})
    chart["edges"].extend([{"from": "empty", "to": "n1"}, {"from": "n1", "to": "n2"}])
    result = _save(chart)
    assert result["failed_count"] == 2
    assert {entry["reason"] for entry in result["reconciled"]} == {"cycle", "unknown_instance"}
    assert [edge["reason"] for edge in result["ignored_non_owner_edges"]] == ["unbound_source", "non_owner_blueprint"]


def test_owner_toggle_locks_the_read_and_write(monkeypatch):
    from agent_runtime.vocabulary import file_locks
    from agent_runtime.store import lock_dir

    store, a, b, c = _three_instances()
    get, write = store.get, store.write
    calls = []

    def observe(verb):
        # A second nonblocking opener must encounter the actual OS mutex.
        with (lock_dir() / "steering.lock").open("a+b", buffering=0) as probe:
            try:
                file_locks.try_lock_exclusive(probe)
            except file_locks.LockUnavailable:
                calls.append(verb)
            else:
                file_locks.unlock(probe)

    def read(key):
        if key == c.id:
            observe("read")
        return get(key)

    def save(instance):
        observe("write")
        return write(instance)

    monkeypatch.setattr(store, "get", read)
    monkeypatch.setattr(store, "write", save)
    assert store.toggle_steering_owner(c.id, a.id, present=True)["changed"]
    assert calls and calls[0] == "read" and "write" in calls


def test_unreadable_chart_is_never_absent(isolate_agent_runtime_root, tmp_path):
    path = isolate_agent_runtime_root / "flow_graphs" / f"{GRAPH_ID}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"{")
    assert "error" in _call(APPLY, {"graph": _body(), "expected_revision": None})
    pull = apply_flow_graph_pull("realm_a", _publish(tmp_path, _body()), live_instance_ids={OWNER})
    assert pull.refused and not pull.adopted
    assert path.read_bytes() == b"{" and not _changes()


def test_reap_holds_a_chart_on_incomplete_inventory():
    from agent_runtime.agents.identity.persona_instance_graph_prune import prune_owner_less_flow_graphs

    store, a, b, child = _three_instances()
    _save(_body(extra_node=child.id))
    (persona_instances_dir() / "broken.json").write_text("{", encoding="utf-8")
    report = prune_owner_less_flow_graphs(store=store, live_instance_ids={a.id, b.id, child.id}, apply=True)
    assert not report["pruned"] and report["held"][0]["reason"] == "instance_scan_partial"
    assert FlowGraphStore().get(GRAPH_ID)["revision"] == 1

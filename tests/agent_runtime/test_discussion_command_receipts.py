"""Room command reconciliation at the RPC boundary and the non-replayable queue handoff."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from tests.agent_runtime.discussion_principal import call as execute_discussion
from agent_runtime.discussions import DiscussionError
from tests.agent_runtime.test_discussion_runtime import begin, engine, wait_until

pytestmark = pytest.mark.timeout(120)


def _get(service, rid, **params):
    return execute_discussion(service, "run.get", {"client_scope": "a"*64, "workspace_id": "ws", "run_id": rid, **params},
                              actor_id="operator")


def test_lookup_is_independent_of_page_and_recent_window(engine):
    service, _ = engine
    rid = begin(service)["run_id"]
    with closing(service.runs.connect()) as conn, conn:
        conn.executemany("""INSERT INTO mc_discussion_commands VALUES(?,?,'send','digest','{}',?,?)""",
                         [(rid, f"key-{n}", "failed:member_not_found" if n == 0 else "done", n)
                          for n in range(65)])
    assert "command_result" not in _get(service, rid)
    detail = _get(service, rid, idempotency_key="key-0", since_seq=1, limit=1)
    assert len(detail["commands"]) == 64
    assert all(row["command_key"] != "key-0" for row in detail["commands"])
    assert detail["command_result"] == {"command_key": "key-0", "operation": "send", "state": "failed",
        "reason": "member_not_found", "run_revision": detail["run"]["revision"]}
    missing = _get(service, rid, idempotency_key="key-00")
    assert missing["command_result"] == {"command_key": "key-00", "operation": None, "state": "not_recorded",
        "reason": None, "run_revision": missing["run"]["revision"]}
    with pytest.raises(DiscussionError, match="run not found"):
        _get(service, rid, client_scope="b"*64, idempotency_key="key-0")


def test_stop_cancels_unclaimed_response_and_only_one_claim_wins(engine):
    service, _ = engine
    run = begin(service)
    rid = run["run_id"]
    store = service.runs
    barrier = Barrier(2)

    def claim():
        barrier.wait(timeout=10)
        return store.claim_response(rid, "winner")

    with service._lock:
        for key in ("winner", "late"):
            store.request(rid, "ws", key=key, operation="respond",
                          expect_revision=store.get(rid)["revision"], body={"actor_id": "a"})
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(claim) for _ in range(2)]
            assert sorted(f.result(timeout=20) for f in futures) == [False, True]
        store.request(rid, "ws", key="halt", operation="stop",
                      expect_revision=store.get(rid)["revision"], body={"actor_id": "a"})
        assert not store.claim_response(rid, "late")
        assert _get(service, rid, idempotency_key="late")["command_result"]["state"] == "cancelled_by_stop"
        assert _get(service, rid, idempotency_key="winner")["command_result"]["state"] == "unknown"


def test_lost_native_ack_never_retries_after_the_attempt_boundary(engine, monkeypatch):
    service, context = engine
    context.hold.set()
    rid = begin(service)["run_id"]
    calls = []

    def lost_ack(row, request_id, choice):
        calls.append((row["native_id"], request_id, choice))
        raise RuntimeError("lost acknowledgement")

    monkeypatch.setattr(service.execution, "respond_approval", lost_ack)
    try:
        assert context.entered.wait(timeout=20)
        task = wait_until(lambda: next((row for row in _get(service, rid)["tasks"] if row.get("native_id")), None))
        params = {"client_scope": "a"*64, "workspace_id": "ws", "run_id": rid, "expect_revision": service.runs.get(rid)["revision"],
                  "idempotency_key": "lost", "request_id": "card", "result": {"choice": "deny"},
                  **{k: task[k] for k in ("task_id", "native_id", "generation")}}
        for _ in range(2):
            detail = execute_discussion(service, "run.respond", params, actor_id="operator")
            assert detail["command_result"]["state"] == "unknown"
        assert calls == [(task["native_id"], "card", "deny")]
        assert _get(service, rid, idempotency_key="lost")["command_result"]["state"] == "unknown"
    finally:
        context.hold.clear()

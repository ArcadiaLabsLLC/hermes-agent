"""An open Eternia hears a discussion start or move by push (``runtime.discussion.subscribe`` / ``.changed``).

Row RT-FU-HERMES-TELLS-A-CONNECTED-ETERNIA-WHEN-A-WORKSPACES-DISCUSSION-CHANGES. A real
``DiscussionService`` runs a real room on the fake model; the subscription is taken over a real
serve socket, and the notifications are the frames that socket carries.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chats import ChatPrincipal
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.serve.rpc.serve_rpc import discussion as discussion_methods
from agent_runtime.serve import DISCUSSION_CHANGED_METHOD, DISCUSSION_SUBSCRIPTIONS
from agent_runtime.discussions import DiscussionService
from tests.agent_runtime.test_discussion_runtime import (
    ExecutionContext,
    begin,
    command,
    room_timings,
    settled,
    wait_until,
)
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

pytestmark = pytest.mark.timeout(180)

@pytest.fixture
def engine(tmp_path):
    context = ExecutionContext(tmp_path)
    service = DiscussionService(context, feed=DISCUSSION_SUBSCRIPTIONS, **room_timings())
    service.start()
    yield service, context
    service.close()


CHANGE_KEYS = {"workspace_id", "run_id", "revision", "phase", "latest_seq"}


def _serve(service, ctx, monkeypatch) -> None:
    """The serve binds this service (its RPC handlers reach it), and the fixture's context knows a second workspace."""
    import agent_runtime.discussions as discussions_door
    monkeypatch.setattr(discussions_door, "bind_discussions", lambda *_a, **_k: service, raising=False)
    known = ctx.workspace
    monkeypatch.setattr(ctx, "workspace", lambda w: SimpleNamespace(id=w, archived=False, realm_id=None, created_at=1) if w == "other" else known(w))


def _subscribe(connection, rid: str, workspace_id: str) -> dict:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.discussion.subscribe",
                     "params": {"workspace_id": workspace_id, "client_scope": "a"*64}})
    return _read_rpc(connection, rid)


def _changes(connection, run_id: str, *, until) -> list[dict]:
    """The ``changed`` frames for ``run_id`` until one satisfies ``until``."""
    seen: list[dict] = []
    for _ in range(500):
        frame = connection.read_frame()
        assert frame is not None, "connection closed"
        if frame.get("method") != DISCUSSION_CHANGED_METHOD:
            continue
        if "definition_seq" in frame["params"]:
            assert frame["params"]["kind"] == "table"
            continue
        assert frame["params"]["run_id"] == run_id
        seen.append(frame["params"])
        if until(frame["params"]):
            return seen
    raise AssertionError(f"no matching change in {seen}")


def test_a_subscribed_socket_hears_each_change_once_and_another_workspace_hears_none(
        engine, monkeypatch, isolate_agent_runtime_root):
    """Killing mutation: drop ``self.announce`` from ``prepare`` -> the room's messages and phases never arrive."""
    service, ctx = engine
    _serve(service, ctx, monkeypatch)

    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="elsewhere") as (elsewhere, _):
        answer = _subscribe(watcher, "sub", "ws")["result"]
        assert answer["subscribed"] is True and answer["runs"] == []
        assert _subscribe(elsewhere, "sub-other", "other")["result"]["runs"] == []

        run = begin(service)
        opened = _changes(watcher, run["run_id"], until=lambda c: c["phase"] == "open" and c["latest_seq"])
        wait_until(lambda: settled(service, run))
        view = service.view("ws", run["run_id"])
        moved = _changes(watcher, run["run_id"], until=lambda c: c["latest_seq"] == view["log"]["latest_seq"])
        command(service, run, "end")
        ended = _changes(watcher, run["run_id"], until=lambda c: c["phase"] == "ended")

        # A second subscriber joining now is told what is live, in the notification's shape.
        late = _subscribe(elsewhere, "sub-late", "ws")["result"]["runs"]

    changes = opened + moved + ended
    assert all(set(change) == CHANGE_KEYS for change in changes)  # ids and counters only: no text
    assert [c["revision"] for c in changes] == sorted(c["revision"] for c in changes)
    assert {"open", "ended"} <= {c["phase"] for c in changes}
    assert late == []  # the run ended, so nothing is live
    # The departed connections hold no subscription.
    wait_until(lambda: not DISCUSSION_SUBSCRIPTIONS.has_subscribers())


def test_a_live_run_is_in_the_subscribe_answer_and_the_other_workspace_got_no_frame(
        engine, monkeypatch, isolate_agent_runtime_root):
    service, ctx = engine
    _serve(service, ctx, monkeypatch)

    with running_serve() as handle, client(handle, name="elsewhere") as (elsewhere, _):
        _subscribe(elsewhere, "sub-other", "other")
        run = begin(service)
        wait_until(lambda: settled(service, run))
        with client(handle, name="late") as (late, _):
            [live] = _subscribe(late, "sub", "ws")["result"]["runs"]
        # A round trip on the other connection: every frame before its reply is what it was sent.
        elsewhere.send({"jsonrpc": "2.0", "id": "ping", "method": "runtime.discussion.capabilities", "params": {}})
        frames = []
        while (frame := elsewhere.read_frame()) is not None and frame.get("id") != "ping":
            frames.append(frame)

    assert live["run_id"] == run["run_id"] and live["phase"] == "open" and set(live) == CHANGE_KEYS
    assert not [f for f in frames if f.get("method") == DISCUSSION_CHANGED_METHOD]


def test_a_caller_with_no_push_channel_is_refused(engine, monkeypatch):
    service, _ctx = engine
    registered: dict = {}

    def method(name, *, tier):
        return lambda fn: registered.setdefault(name, fn)

    discussion_methods.register(method, lambda rid, result: {"result": result},
                 lambda rid, code, message, data: {"error": {"code": code, "data": data}})
    context = SimpleNamespace(principal=ChatPrincipal(client_scope="a"*64), caller=STDIO_OWNER, launcher_request=None,
                              connection_key=None, emit=None, discussions=lambda: service)

    reply = registered["runtime.discussion.subscribe"](1, {"workspace_id": "ws", "client_scope": "a"*64}, context)

    assert reply["error"]["data"] == {"reason": "no_push_channel"}

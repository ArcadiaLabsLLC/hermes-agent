"""p10-messaging M5: the bridge is a serve lane — it starts with the Work engine, stops on the drain, and is off
unless the setting AND the token say otherwise.

The transport is a fake (``TRANSPORTS`` row swapped; never the network); the binding/operator/credential stores,
the kept messages and the harness config are the real ones on this test's isolated home. The last test runs the
real ``serve_loop`` in service mode (the harness of ``test_serve_service_mode.py``) and drains it over the socket.
"""

from __future__ import annotations

import threading
import time
from queue import Queue
from types import SimpleNamespace

import httpx
import pytest

from agent_runtime.install_roots import roots as install_roots_paths
from agent_runtime.messaging import credentials
from agent_runtime.messaging import messaging_status, run_messaging_verb
from agent_runtime.messaging import serve_lane
from agent_runtime.messaging import Platform
from agent_runtime.messaging import Operator, OperatorStore
from agent_runtime.messaging import LaneReason, LaneState, MessagingLane, start_messaging_bridge
from agent_runtime.messaging import InboundMessage, MessageRef, SendResult
from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor
from tests.waiting import wait_until

TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijk"
TG = Platform.TELEGRAM


class FakeTransport:
    """A transport that records what the lane did to it; ``deliver`` plays the poller."""

    def __init__(self, token: str) -> None:
        if not token:
            raise ValueError("a bot token is required")
        self.token = token
        self.on_update = None
        self.starts = 0
        self.stops = 0
        self.sent: list[tuple[str, str]] = []

    def start(self, on_update) -> None:
        self.starts += 1
        self.on_update = on_update

    def stop(self) -> None:
        self.stops += 1

    @property
    def polling(self) -> bool:
        return self.starts > self.stops

    def deliver(self, text: str, update_id: int = 1000) -> None:
        self.on_update(InboundMessage(update_id, "-1001", None, "42", "Max", "7", text))

    def send(self, chat, text, thread=None, reply_to=None):
        self.sent.append((chat, text))
        return SendResult((MessageRef(chat, str(len(self.sent))),))

    def send_card(self, chat, text, buttons, thread=None):
        return MessageRef(chat, "card")

    def edit(self, ref, text, buttons=None):
        return None

    def typing(self, chat, thread=None):
        return None

    def answer_callback(self, callback_id, text=""):
        return None


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a messaging test reached the network")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)


@pytest.fixture
def built(monkeypatch):
    made: list[FakeTransport] = []

    def factory(token, scope):
        transport = FakeTransport(token)
        made.append(transport)
        return transport
    monkeypatch.setitem(serve_lane.TRANSPORTS, TG, factory)
    monkeypatch.setattr(serve_lane, "_current", None)
    return made


class _Instances:
    def get(self, instance_id):
        return SimpleNamespace(id=instance_id, persona_id="alice", display_name="Alice",
                               runtime_root=str(install_roots_paths.store_root()))


def _session():
    turns = PersonaTurnExecutor(instances=_Instances())
    return SimpleNamespace(drain_state=None, liveness_stop=threading.Event(), work_executor=turns,
                           serve_request_home=None)


def _enable(on: bool = True) -> None:
    run_messaging_verb("platform.enable" if on else "platform.disable", {"platform": "telegram"}, by="test")


def _lane_word(lane: MessagingLane) -> tuple[str, str | None]:
    row = lane.state()["telegram"]
    return row["state"], row["reason"]


def test_the_lane_stays_off_while_messaging_is_disabled(built):
    """Killing mutation: ``_wanted`` drops its ``messaging_enabled`` check → a transport is built and polls
    with the setting false (``built`` non-empty) → red."""
    credentials.set_token(TG, TOKEN)
    lane = MessagingLane(_session())
    lane.tick()
    assert built == []
    assert _lane_word(lane) == (LaneState.OFF.value, LaneReason.DISABLED.value)


def test_a_missing_token_is_reported_never_raised(built):
    """Killing mutation: ``_wanted`` drops its ``bot_token`` check → the lane builds a transport over an empty
    token, which raises (``start_failed``) instead of reporting ``credential_absent`` → red."""
    _enable()
    lane = MessagingLane(_session())
    monkey_current = serve_lane._current
    serve_lane._current = lane
    try:
        lane.tick()
        assert built == []
        assert _lane_word(lane) == (LaneState.OFF.value, LaneReason.CREDENTIAL_ABSENT.value)
        telegram = messaging_status({}, "test")["platforms"]["telegram"]
        assert telegram["credential"] == "absent"
        assert telegram["lane"] == {"state": "off", "reason": "credential_absent"}
    finally:
        serve_lane._current = monkey_current


def test_drain_stops_polling(built, monkeypatch):
    """Killing mutation: ``_wanted`` ignores ``drain_state`` → the transport is never stopped and an update
    the poller still holds is kept for a turn after the drain began → red.

    The bridge outlives the polling: a turn already sent still answers until ``liveness_stop``, when the bridge
    stops."""
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    credentials.set_token(TG, TOKEN)
    OperatorStore().allow(Operator(TG, "42", "Max", "test", "2026-10-19T00:00:00+00:00"))
    _enable()
    session = _session()
    lane = MessagingLane(session)
    lane.tick()
    [transport] = built
    assert transport.polling and _lane_word(lane) == (LaneState.RUNNING.value, None)

    session.drain_state = object()
    lane.tick()
    assert not transport.polling
    assert _lane_word(lane) == (LaneState.DRAINING.value, LaneReason.DRAINING.value)
    transport.deliver("hello after the drain")  # an update the long poll was already holding
    turns = lane._running[TG].bridge._on_the_owner
    assert turns.notes() == [] and transport.sent == []

    def answered(text):
        """What the owner answered one message with, for the bridge to send."""
        turns._dir().mkdir(parents=True, exist_ok=True)
        turns._write(turns._dir() / "7.json", {
            "state": "reply", "at": time.time_ns(), "persona_instance_id": "inst-alice", "submission_id": "msg:telegram:7",
            "chat_id": "-1001", "thread_id": None, "message_id": "7", "update_id": 7, "reply": text})

    answered("still answered")
    wait_until(lambda: transport.sent, what="the reply sent while draining")
    assert [text for _chat, text in transport.sent] == ["still answered"]

    session.liveness_stop.set()
    lane.close()
    answered("after the bridge stopped")
    turns._wake.set()
    assert not turns._thread.is_alive()
    assert [text for _chat, text in transport.sent] == ["still answered"]


def test_enable_and_disable_reach_the_running_lane(built):
    """Killing mutation: ``_platform_switch`` writes the setting without ``poke()`` → the lane (60 s tick) does
    not start within the wait → red."""
    credentials.set_token(TG, TOKEN)
    session = _session()
    lane = start_messaging_bridge(session, tick_seconds=60.0)
    try:
        lane.poke()  # the first tick otherwise waits one interval
        wait_until(lambda: lane.state().get("telegram"), what="the first tick")
        assert _lane_word(lane) == (LaneState.OFF.value, LaneReason.DISABLED.value)
        _enable()
        wait_until(lambda: built and built[0].polling, timeout=5, what="the lane started on enable")
        _enable(False)
        wait_until(lambda: not built[0].polling, timeout=5, what="the lane stopped on disable")
        assert _lane_word(lane) == (LaneState.OFF.value, LaneReason.DISABLED.value)
    finally:
        session.liveness_stop.set()
        lane.poke()
        lane.thread.join(5)


def test_a_service_serve_runs_the_lane_and_a_socket_drain_stops_it(built):
    """The real ``serve_loop`` under ``--service``: the lane starts with the Work engine, the starter detaches,
    ``serve connect --drain`` stops the polling and ends the runtime.

    Killing mutation: drop the ``start_messaging_bridge`` call from ``start_serve_work_engine`` → no transport
    is ever built → red."""
    from tests.agent_runtime.test_serve_service_mode import _drain_over_socket, _serve

    credentials.set_token(TG, TOKEN)
    _enable()
    with _serve(service=True) as handle:
        wait_until(lambda: built and built[0].polling, timeout=20, what="the serve's messaging lane polling")
        handle.pipe.close()  # the OS scheduler's starter walks away; the service parks
        lane = serve_lane.current()
        assert lane is not None and _lane_word(lane) == (LaneState.RUNNING.value, None)
        verdict = _drain_over_socket(handle)
        assert verdict["event"] == "drain_complete"
        handle.thread.join(20)
        assert not handle.thread.is_alive()
    wait_until(lambda: not built[0].polling, timeout=5, what="polling stopped by the drain")


def test_the_tick_follows_a_root_the_launcher_moved(built, monkeypatch):
    """A launcher ``/new`` re-points the instance's chat root; no platform message arrives. Killing mutation:
    drop the ``approvals.refresh()`` arm from ``_reconcile`` → the cards stay on the old root → red."""
    from agent_runtime.messaging import Binding, BindingStore

    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    credentials.set_token(TG, TOKEN)
    _enable()
    roots = {"current": "persona_chat_root_before"}
    from agent_runtime import agents

    monkeypatch.setattr(agents, "PersonaInstanceStore", _Instances)
    monkeypatch.setattr(agents, "resolve_default_chat_session_id_for_instance", lambda store, **_: roots["current"])
    session = _session()
    BindingStore().set(Binding(TG, "-1001", None, "inst-alice", "test", "2026-10-19T00:00:00+00:00"))
    lane = MessagingLane(session)
    try:
        lane.tick()
        cards = lane._running[TG].bridge.approvals
        assert set(cards._roots) == {"persona_chat_root_before"}
        roots["current"] = "persona_chat_root_after"  # the launcher's /new
        lane.tick()
        assert set(cards._roots) == {"persona_chat_root_after"}
    finally:
        lane.close()


def test_credential_changes_reconcile_and_publish_without_waiting_for_the_tick(built):
    """Killing mutations: omit either credential poke, or keep a poller on the replaced token."""
    from agent_runtime.serve import handle_request
    from agent_runtime.serve import RpcContext

    _enable()
    session = _session()
    lane = start_messaging_bridge(session, tick_seconds=60.0)
    notices = Queue()
    try:
        lane.poke()
        wait_until(lambda: lane.state().get("telegram"), what="enabled lane has reconciled")
        context = RpcContext(connection_key="console", emit=notices.put)

        def call(verb, **params):
            return handle_request({"jsonrpc": "2.0", "method": f"runtime.messaging.{verb}",
                                   "id": verb, "params": params}, context)["result"]

        initial = call("status")
        assert call("status.subscribe") == initial | {"subscribed": True}
        assert initial["platforms"]["telegram"]["lane"] == {"state": "off", "reason": "credential_absent"}
        assert call("credential.set", platform="telegram", token=TOKEN)["credential"] == "present"
        assert notices.get(timeout=5) == {"jsonrpc": "2.0", "method": "runtime.messaging.lane.changed",
                                         "params": {"platform": "telegram", "lane": {"state": "running", "reason": None}}}
        [first] = built
        assert first.polling

        replacement = "123456789:AAFakeReplacementTokenOnly_abcdefghijk"
        call("credential.set", platform="telegram", token=replacement)
        wait_until(lambda: len(built) == 2 and built[1].polling, timeout=5, what="the replacement starts")
        assert not first.polling and built[1].token == replacement
        call("credential.set", platform="telegram", token=replacement)
        lane.tick()
        assert len(built) == 2 and built[1].polling
        assert notices.empty()

        call("credential.clear", platform="telegram")
        assert notices.get(timeout=5)["params"] == {
            "platform": "telegram", "lane": {"state": "off", "reason": "credential_absent"},
        }
        assert not built[1].polling
        assert call("status.unsubscribe") == {"subscribed": False}
    finally:
        session.liveness_stop.set()
        lane.poke()
        lane.thread.join(5)
        assert not lane.thread.is_alive()


def test_a_connected_socket_receives_the_lane_when_the_bot_finishes_starting(built):
    """The messaging setup's own serve RPCs deliver the post-enable state to their actual socket."""
    from tests.agent_runtime.test_serve_service_mode import _client, _serve

    with _serve(service=True) as handle, _client(handle) as (connection, hello):
        assert hello["event"] == "hello_ok"
        lane = serve_lane.current()
        assert lane is not None

        def read(wanted):
            for _ in range(30):
                frame = connection.read_frame()
                if frame is None:
                    break
                if wanted(frame):
                    return frame
            pytest.fail("the serve did not send the expected RPC frame")

        def call(verb, **params):
            connection.send({"jsonrpc": "2.0", "id": verb, "method": f"runtime.messaging.{verb}",
                             "params": params})
            return read(lambda frame: frame.get("id") == verb)["result"]

        assert call("credential.set", platform="telegram", token=TOKEN)["credential"] == "present"
        wait_until(lambda: lane.state().get("telegram"), timeout=10, what="the disabled lane's first tick")
        assert call("status.subscribe") == call("status") | {"subscribed": True}
        connection.send({"jsonrpc": "2.0", "id": "enable", "method": "runtime.messaging.platform.enable",
                         "params": {"platform": "telegram"}})
        changed = read(lambda frame: frame.get("method") == "runtime.messaging.lane.changed")
        assert changed["params"] == {"platform": "telegram", "lane": {"state": "running", "reason": None}}
        assert built and built[0].polling
        assert call("status.unsubscribe") == {"subscribed": False}

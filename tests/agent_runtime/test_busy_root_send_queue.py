"""A send to a busy chat root is accepted and queued, never refused ``chat_busy``.

Owner ruling 2026-10-10 (``docs/agent-runtime-harness/archive/busy-root-queue-2026-10-10.md``):
the operator's message is persisted, answered "queued", run after the current turn
in arrival order, and its settle is recorded when it RUNS — so first-settle-wins
(``chat_turn_settles.record_settle``) stays correct. The lease, the handler and the
journal are the production ones (the ``test_chat_lease_finalization_tail`` rig);
only the provider is stubbed.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import chat_root_send_queue
from agent_runtime.chat_turn import chat_turn_settles
from agent_runtime.chat_turn import RunnerPolicy
from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
from tests._downstream._seams import run_queued_sends_once
from tests.agent_runtime.test_chat_lease_finalization_tail import (
    ROOT,
    _args,
    _envelopes,
    _install_chat_lane,
)
from agent_runtime.chat_turn import with_turn_request
from agent_runtime.serve_process.queued_turn_origin import serve_turn_request
from tests.chat_turn_request import unserved_turn

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _count_provider_calls(monkeypatch) -> list[str]:
    calls: list[str] = []

    class _Provider:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, **kwargs):
            calls.append(message)
            return SimpleNamespace(
                final_response="the queued reply", input_tokens=1, output_tokens=2,
                total_tokens=3, raw={},
            )

    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _Provider)
    return calls


def _door(handler, ran: list[str]):
    """The mission-chat door's contract: run in-process, take the payload off the sink."""

    def run_turn(args, request):
        payloads: list[dict] = []
        args.payload_sink = payloads.append
        ran.append(args.client_message_id)
        return handler._cmd_mission_chat_message(with_turn_request(args, request)), (payloads[-1] if payloads else None)

    return RunnerPolicy(run_turn=run_turn)


def _send(handler, cmid: str, capsys, *, message: str = "please answer") -> tuple[int, dict]:
    args = _args(cmid)
    args.message = message
    # As the serve's route sends it: the turn request read from whatever serve frames are bound.
    code = handler._cmd_mission_chat_message(with_turn_request(args, serve_turn_request()))
    frames = [f for f in _envelopes(capsys) if f.get("capability_id") == "mission.chat.message"]
    return code, frames[-1]


def test_a_busy_root_queues_the_send_then_runs_and_settles_it(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)
    ran: list[str] = []

    with persona_chat_root_lease(ROOT, owner_id="held-by-the-test", observer_kind="cli"):
        code, answer = _send(handler, "cm-busy-1", capsys)
        assert run_queued_sends_once(_door(handler, ran))["busy"] == 1, "ran under a held lease"

    assert code == 0, answer
    assert answer["queued"] is True and answer["ok"] is True
    assert "error_kind" not in answer, f"a queued send must not carry a refusal: {answer}"
    assert answer["execution_state"] == "accepted"
    assert answer["queue_position"] == 1
    assert answer["client_message_id"] == "cm-busy-1"
    assert answer["root_chat_session_id"] == ROOT
    # The "queued" answer is not the turn's settle: recording it would make it the
    # first settle and swallow the real one.
    # The serve worker's ``finally`` records a settle from this very answer.
    assert chat_turn_settles.record_settle(
        client_message_id="cm-busy-1", session_id=ROOT, request_id="serve-rid",
        exit_code=code, outcome=chat_turn_settles.outcome_from_payload(answer),
    ) is None
    assert calls == []

    tally = run_queued_sends_once(_door(handler, ran))

    assert tally["dispatched"] == 1, tally
    assert ran == ["cm-busy-1"] and len(calls) == 1
    assert chat_root_send_queue.find(ROOT, "cm-busy-1") is None, "the entry outlived its turn"
    settles = [s for s in chat_turn_settles.list_settles() if s.client_message_id == "cm-busy-1"]
    assert len(settles) == 1, settles
    assert settles[0].exit_code == 0 and settles[0].refusal_class is None
    assert settles[0].session_id == ROOT
    assert settles[0].request_id == "queued:cm-busy-1"
    assert settles[0].state == chat_turn_settles.STATE_PENDING


def test_a_queued_send_survives_a_restart_and_still_runs(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)

    with persona_chat_root_lease(ROOT, observer_kind="cli"):
        _send(handler, "cm-restart", capsys)
    # The serve that queued it died mid-run: the entry is on disk, marked running.
    chat_root_send_queue.mark(ROOT, "cm-restart", state=chat_root_send_queue.STATE_RUNNING)

    # A fresh runner (nothing in memory, only the store) picks it up.
    ran: list[str] = []
    assert run_queued_sends_once(_door(handler, ran))["dispatched"] == 1
    assert ran == ["cm-restart"] and len(calls) == 1
    assert not chat_root_send_queue.has_entries(ROOT)


def test_the_same_client_message_id_twice_while_queued_is_one_turn(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)

    with persona_chat_root_lease(ROOT, observer_kind="cli"):
        _, first = _send(handler, "cm-twice", capsys)
        _, second = _send(handler, "cm-twice", capsys)
    # Lease free now, but the id is still waiting: the gate answers from its entry.
    code, third = _send(handler, "cm-twice", capsys)

    assert first["idempotent_replay"] is False
    assert second["idempotent_replay"] is True and third["idempotent_replay"] is True
    assert code == 0 and third["queued"] is True
    assert first["queued_at"] == second["queued_at"] == third["queued_at"]
    assert len(chat_root_send_queue._entries(ROOT)) == 1
    assert calls == [], "a re-presented queued id ran a turn of its own"

    ran: list[str] = []
    run_queued_sends_once(_door(handler, ran))
    run_queued_sends_once(_door(handler, ran))
    assert ran == ["cm-twice"] and len(calls) == 1


def test_queued_sends_run_in_arrival_order_even_when_the_lease_frees_between(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)

    with persona_chat_root_lease(ROOT, observer_kind="cli"):
        _, a = _send(handler, "cm-a", capsys, message="first")
        _, b = _send(handler, "cm-b", capsys, message="second")
    # The lease is free, but two sends are waiting: a third must not overtake them.
    code, c = _send(handler, "cm-c", capsys, message="third")

    assert (a["queue_position"], b["queue_position"], c["queue_position"]) == (1, 2, 3)
    assert code == 0 and c["queued"] is True and calls == []

    ran: list[str] = []
    for _ in range(3):
        run_queued_sends_once(_door(handler, ran))
    assert ran == ["cm-a", "cm-b", "cm-c"]
    assert calls == ["first", "second", "third"]


def test_a_relay_send_to_a_busy_root_keeps_its_chat_busy_refusal():
    """Agent relays and delivery forges name their sender's root; both retry from
    a queue of their own (``dispatch_store``) or need the reply in the calling
    turn, so ``chat_busy`` keeps its meaning there."""

    from agent_runtime.chat_turn.engine.turn_pipeline.chat_send_queue import _busy_root_queues

    assert _busy_root_queues(SimpleNamespace(requested_by_session=None)) is True
    assert _busy_root_queues(SimpleNamespace()) is True
    assert _busy_root_queues(SimpleNamespace(requested_by_session="persona_chat_sender")) is False


# --------------------------------------------------------------------------- #
# A queued turn streams like a sent one, and roots never wait on each other    #
# --------------------------------------------------------------------------- #


class _Frames:
    detached = False

    def __init__(self) -> None:
        self.frames: list[dict] = []

    def emit(self, frame: dict) -> None:
        self.frames.append(frame)


class _Socket:
    def __init__(self) -> None:
        self.frames: list[dict] = []

    def broadcast(self, frame: dict) -> int:
        self.frames.append(frame)
        return 1


def _serve_session():
    import threading

    from agent_runtime.serve_process.frames import _LineFrameProxy
    from agent_runtime.serve_process.settle_push import SettlePush

    class _Session(SettlePush):
        def _another_serve_owns_this_root(self) -> bool:
            return False  # this fixture is the only serve over its store

    session = _Session()
    session.service = False
    session.frames = _Frames()
    session.lane_lock = threading.Lock()
    session.socket_server = _Socket()
    session.stdout_proxy = _LineFrameProxy(session.frames, "line")
    session.stderr_proxy = _LineFrameProxy(session.frames, "stderr")
    return session


def _frame_types(lines) -> list[str]:
    import json

    types = []
    for line in lines:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("type"):
            types.append(value["type"])
    return types


def test_a_queued_turn_streams_the_same_frames_a_sent_turn_does_to_a_subscriber(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    import dataclasses
    import sys

    from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy

    handler = _install_chat_lane(monkeypatch)
    _count_provider_calls(monkeypatch)

    # The reference: the same turn sent directly, streamed.
    direct = _args("cm-direct")
    direct.stream = True
    assert handler._cmd_mission_chat_message(unserved_turn(direct)) == 0
    direct_types = _frame_types(capsys.readouterr().out.splitlines())
    assert "chat.final" in direct_types and len(direct_types) > 1, direct_types

    with persona_chat_root_lease(ROOT, observer_kind="cli"):
        _send(handler, "cm-stream", capsys)

    session = _serve_session()
    ran: list[str] = []
    policy = dataclasses.replace(
        queued_turn_runner_policy(session), run_turn=_door(handler, ran).run_turn
    )
    with pytest.MonkeyPatch.context() as patched:
        # The serve's stdout IS the line proxy; the turn's prints reach the sink through it.
        patched.setattr(sys, "stdout", session.stdout_proxy)
        assert run_queued_sends_once(policy)["dispatched"] == 1

    subscriber = session.socket_server.frames
    assert subscriber, "no frame of the queued turn reached a stream subscriber"
    assert {frame["id"] for frame in subscriber} == {"queued:cm-stream"}
    lines = [frame["line"] for frame in subscriber if frame.get("event") == "line"]
    assert _frame_types(lines) == direct_types, (
        "a queued turn must stream exactly the frames a directly sent turn does"
    )
    assert subscriber[-1] == {"id": "queued:cm-stream", "event": "exit", "code": 0}
    # The stdio writer (a launcher reading the pipe) got the same stream.
    assert session.frames.frames == subscriber


class _Connection:
    def __init__(self, key: str, transport: str = "socket") -> None:
        from agent_runtime.serve_process.constants import GATEWAY_TRANSPORT

        self.key = key
        self.transport = transport
        self.authenticated = True
        if transport == GATEWAY_TRANSPORT:  # a gateway connection is a proven paired device
            self.device_id, self.device_tier = f"dev-{key}", "console"
        self.frames: list[dict] = []

    @property
    def owner(self) -> str:
        """The routing key the serve files this connection under (``RpcCaller.route_owner``)."""

        from agent_runtime.serve import caller_for_connection

        return caller_for_connection(self).route_owner()

    def emit(self, frame: dict) -> None:
        self.frames.append(frame)


def _origin_session(monkeypatch, *, answerers: set[str], connections: list[_Connection]):
    """A serve session with the argv lanes' link rule and live connection sinks."""

    from agent_runtime.serve_process import lanes, queued_turn_origin
    from agent_runtime.serve_process.frames import _SafeSink
    from agent_runtime.serve_process.settle_push import SettlePush

    monkeypatch.setattr(lanes, "answers_launcher_requests", answerers.__contains__)
    monkeypatch.setattr(queued_turn_origin, "answers_launcher_requests", answerers.__contains__)
    monkeypatch.setattr(lanes, "latest_answerer",
                        lambda owners: next((o for o in reversed(list(owners)) if o in answerers), None))

    class _Session(SettlePush, lanes.ArgvLanes):
        def _another_serve_owns_this_root(self) -> bool:
            return False  # this fixture is the only serve over its store

    base = _serve_session()
    session = _Session()
    session.__dict__.update(base.__dict__)
    import threading

    session.connection_sinks_lock = threading.Lock()
    session.connection_sinks = {c.owner: _SafeSink(c) for c in connections}
    return session


def _queue_from(handler, capsys, connection, cmid: str) -> None:
    """Queue a send as the serve would run it: on a request from *connection*."""

    from agent_runtime.serve_process.frames import _request_id, _request_sink, _SafeSink

    rid_token, sink_token = _request_id.set("req-1"), _request_sink.set(_SafeSink(connection))
    try:
        with persona_chat_root_lease(ROOT, observer_kind="cli"):
            _send(handler, cmid, capsys)
    finally:
        _request_sink.reset(sink_token)
        _request_id.reset(rid_token)


@pytest.mark.parametrize(
    "case, gateway, sender_answers, sender_gone, expect_sink",
    [
        ("sender-still-attached", False, True, False, "sender"),
        ("sender-attached-not-a-launcher", False, False, False, None),
        ("sender-gone-falls-back-to-stdio", False, True, True, "stdio"),
        ("paired-device", True, False, False, "stdio"),
    ],
)
def test_a_queued_send_gets_the_same_app_function_tools_as_a_direct_send(
    case, gateway, sender_answers, sender_gone, expect_sink, monkeypatch, capsys,
    isolate_agent_runtime_root,
):
    import dataclasses

    from agent_runtime.chat_tools import launcher_app_functions
    from agent_runtime.serve_process import queued_turn_origin
    from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy

    handler = _install_chat_lane(monkeypatch)
    _count_provider_calls(monkeypatch)
    from agent_runtime.serve_process.constants import GATEWAY_TRANSPORT

    sender = _Connection("sock-7", GATEWAY_TRANSPORT if gateway else "socket")
    answerers = {"stdio", *([sender.owner] if sender_answers else [])}
    session = _origin_session(monkeypatch, answerers=answerers, connections=[sender])
    refreshed: list = []
    monkeypatch.setattr(queued_turn_origin, "refresh_app_function_tools", refreshed.append)

    _queue_from(handler, capsys, sender, "cm-link")
    origin = chat_root_send_queue.find(ROOT, "cm-link").args[chat_root_send_queue.ORIGIN_ARG]
    assert origin == {"owner": sender.owner, "gateway": gateway}

    # The reference: the link the argv lanes bind for the same send run directly.
    direct = session._launcher_link(sender.owner, gateway, session.connection_sinks[sender.owner])
    sender_sink = session.connection_sinks[sender.owner]
    if sender_gone:
        session.connection_sinks.clear()
    seen: list = []
    requests: list = []
    door = _door(handler, []).run_turn

    def run_turn(args, request):
        seen.append(launcher_app_functions.current_launcher_link())
        requests.append(request)
        return door(args, request)

    policy = dataclasses.replace(queued_turn_runner_policy(session), run_turn=run_turn)
    assert run_queued_sends_once(policy)["dispatched"] == 1
    # The streamed queued turn runs as the serve request its stream binds, not as an unserved one.
    assert [request.request_id for request in requests] == ["queued:cm-link"]
    queued = seen[0]
    if expect_sink is None:
        assert queued is None and direct is None and refreshed == []
        return
    assert queued is not None, "a queued turn ran with no app-function link"
    wanted = sender_sink if expect_sink == "sender" else session.frames
    assert (queued.sink, queued.origin) == (wanted, "paired_device" if gateway else "local")
    if not sender_gone:
        assert (queued.sink, queued.origin) == (direct.sink, direct.origin), "not the direct turn's link"
    assert refreshed == [queued], "the queued turn's tools were not refreshed as a direct turn's are"
    assert launcher_app_functions.current_launcher_link() is None


@pytest.mark.parametrize("gateway", [True, False])
def test_a_queued_send_from_a_paired_device_receives_its_frames_and_settle(
    gateway, monkeypatch, capsys, isolate_agent_runtime_root
):
    import dataclasses
    import sys

    from agent_runtime.serve_process.constants import GATEWAY_TRANSPORT
    from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy

    handler = _install_chat_lane(monkeypatch)
    _count_provider_calls(monkeypatch)
    device = _Connection("gw-3", GATEWAY_TRANSPORT if gateway else "socket")
    session = _origin_session(monkeypatch, answerers=set(), connections=[device])
    session.serve_request_home = None
    session.boot_id = "boot-test"
    session._service_log = lambda record: None

    _queue_from(handler, capsys, device, "cm-device")
    policy = dataclasses.replace(
        queued_turn_runner_policy(session), run_turn=_door(handler, []).run_turn
    )
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(sys, "stdout", session.stdout_proxy)
        assert run_queued_sends_once(policy)["dispatched"] == 1
    assert session._push_due_settles() == 1
    monkeypatch.setattr(chat_turn_settles, "due_settles",
                        lambda at=None: chat_turn_settles.list_settles(state="pending"))
    session._push_due_settles()  # a retry of the unacked settle never re-sends to the device

    if not gateway:
        # A local socket client hears the turn on the control channel, as before.
        assert device.frames == []
        return
    lines = [f["line"] for f in device.frames if f.get("event") == "line"]
    assert "chat.final" in _frame_types(lines), "the paired device never heard its queued turn"
    assert {"id": "queued:cm-device", "event": "exit", "code": 0} in device.frames
    settles = [f for f in device.frames if f.get("event") == "turn_settled"]
    assert len(settles) == 1, "the paired device did not get its settle exactly once"
    assert settles[0]["client_message_id"] == "cm-device"
    assert settles[0]["request_id"] == "queued:cm-device"
    # The launcher's control channel still has both.
    assert any(f.get("event") == "turn_settled" for f in session.socket_server.frames)


def test_a_blocked_turn_on_one_root_does_not_hold_a_queued_send_on_another(
    isolate_agent_runtime_root,
):
    import threading

    from agent_runtime.chat_turn import QueuedSendRunner

    root_a, root_b = "persona_chat_root_a", "persona_chat_root_b"
    chat_root_send_queue.enqueue(root_a, "cm-a1", {})
    chat_root_send_queue.enqueue(root_b, "cm-b1", {})
    chat_root_send_queue.enqueue(root_a, "cm-a2", {})
    a_started, release_a, b_done = threading.Event(), threading.Event(), threading.Event()
    ran: list[str] = []

    def run_turn(args, request):
        ran.append(args.client_message_id)
        if args.client_message_id == "cm-a1":
            a_started.set()
            assert release_a.wait(10)
        if args.client_message_id == "cm-b1":
            b_done.set()
        return 0, {"ok": True}

    runner = QueuedSendRunner(RunnerPolicy(root_is_idle=lambda root: True, run_turn=run_turn))
    try:
        runner.dispatch_once()
        assert a_started.wait(5)
        assert b_done.wait(5), "root B's queued send waited behind root A's running turn"
        # b_done fires inside run_turn; B's worker still settles and releases after it.
        for _ in range(100):
            if root_b not in runner.busy_roots():
                break
            threading.Event().wait(0.05)
        assert runner.busy_roots() == {root_a}, "root B's turn did not finish while root A's ran"
        # Root A is still running cm-a1: its next send must wait for it, in order.
        tally = runner.dispatch_once()
        assert tally["occupied"] == 1 and tally["dispatched"] == 0, tally
        assert "cm-a2" not in ran
        release_a.set()
        for _ in range(100):
            if root_a not in runner.busy_roots():
                break
            threading.Event().wait(0.05)
        runner.dispatch_once()
    finally:
        release_a.set()
        runner.shutdown(wait=True)
    assert [cmid for cmid in ran if cmid.startswith("cm-a")] == ["cm-a1", "cm-a2"]
    assert not chat_root_send_queue.has_entries(root_a)
    assert not chat_root_send_queue.has_entries(root_b)


# --------------------------------------------------------------------------- #
# Only an OPERATOR send queues; the drain waits for a running queued turn       #
# --------------------------------------------------------------------------- #


def test_an_in_process_door_caller_with_no_sender_root_is_refused_not_queued(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """A discussion member turn (``discussions/native.py``) has no
    ``requested_by_session`` but takes its reply on a ``payload_sink`` inside its
    own call. Queued, it would read "uncertain" and the turn would run later
    outside the discussion's scope — it keeps ``chat_busy``."""

    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)

    with persona_chat_root_lease(ROOT, owner_id="held-by-the-test", observer_kind="cli"):
        discussion = _args("cm-discussion")
        discussion.requested_by = "discussion:run-1"
        payloads: list[dict] = []
        discussion.payload_sink = payloads.append
        code = handler._cmd_mission_chat_message(unserved_turn(discussion))
        # Positive control: the same send with no sink (an operator's) queues.
        control_code, control = _send(handler, "cm-operator", capsys)

    assert code == 2 and payloads, payloads
    assert payloads[-1].get("error_kind") == "chat_busy", payloads[-1]
    assert chat_root_send_queue.find(ROOT, "cm-discussion") is None
    assert control_code == 0 and control["queued"] is True
    assert calls == []


def test_the_runner_reports_a_running_queued_turn_until_it_ends(isolate_agent_runtime_root):
    import threading

    from agent_runtime.chat_turn import QueuedSendRunner

    chat_root_send_queue.enqueue("persona_chat_root_d", "cm-d1", {})
    started, release = threading.Event(), threading.Event()

    def run_turn(args, request):
        started.set()
        assert release.wait(10)
        return 0, {"ok": True}

    runner = QueuedSendRunner(RunnerPolicy(root_is_idle=lambda root: True, run_turn=run_turn))
    try:
        assert runner.inflight_request_ids() == []
        runner.dispatch_once()
        assert started.wait(5)
        assert runner.inflight_request_ids() == ["queued:cm-d1"]
        release.set()
        for _ in range(100):
            if not runner.inflight_request_ids():
                break
            threading.Event().wait(0.05)
        assert runner.inflight_request_ids() == []
    finally:
        release.set()
        runner.shutdown(wait=True)


def test_a_drain_waits_for_a_running_queued_turn(monkeypatch, isolate_agent_runtime_root):
    """A queued turn has no serve request, so the drain's inflight table cannot
    see it; it must still count as a chat turn in flight, or the drain completes
    and the serve exits over a live turn."""

    import threading

    from agent_runtime.chat_turn import chat_root_send_runner
    from tests.agent_runtime.test_serve_drain_accounting import _Pipe, _Sink, _run_serve

    release = threading.Event()

    class _Runner:
        def inflight_request_ids(self):
            return [] if release.is_set() else ["queued:cm-drain"]

    monkeypatch.setattr(chat_root_send_runner, "start_queued_send_runner", lambda **_: _Runner())
    pipe, sink = _Pipe(), _Sink()
    result = _run_serve(pipe, sink, dispatch=lambda argv: 0)
    try:
        sink.wait_for("ready")
        pipe.send({"op": "drain", "deadline_seconds": 30})
        sink.wait_for("draining")
        threading.Event().wait(0.5)
        assert "drain_complete" not in sink.events(), "the drain finished over a running queued turn"
        release.set()
        assert sink.wait_for("drain_complete")
    finally:
        release.set()
        pipe.close()
        result["thread"].join(20)


@pytest.mark.parametrize("serve_live", [False, True])
def test_a_one_shot_cli_send_says_it_waits_for_the_runtime(
    monkeypatch, capsys, isolate_agent_runtime_root, serve_live
):
    """Owner ruling 2026-10-10 (L5.11): only a serve runs queued sends, so a CLI send
    queued with no serve running answers "queued until the runtime starts" — it does
    not run the send itself. With a live serve on the store the usual answer stands."""

    from agent_runtime.chat_turn.engine.turn_pipeline import chat_send_queue

    monkeypatch.setattr(chat_send_queue, "_live_serve_on_this_store", lambda: serve_live)
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)
    with persona_chat_root_lease(ROOT, observer_kind="cli"):
        code, answer = _send(handler, "cm-oneshot", capsys)

    assert code == 0 and answer["queued"] is True and calls == []
    assert answer["waiting_for_runtime"] is (not serve_live)
    assert ("until the Hermes runtime starts" in answer["next_expected"]) is (not serve_live)


def test_no_registered_serve_reads_as_no_runtime(isolate_agent_runtime_root):
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_send_queue

    assert chat_send_queue._live_serve_on_this_store() is False


# --------------------------------------------------------------------------- #
# The runner tells ``on_settle`` once, after the settle, never for "queued"     #
# --------------------------------------------------------------------------- #


def test_on_settle_is_called_once_after_a_terminal_settle_and_not_for_queued(isolate_agent_runtime_root):
    """Work plan §6.3: the serve's Work executor reads its runs' endings from this hook, so it must
    fire only for a TERMINAL settle, after the settle record is durable, and exactly once."""

    root = "persona_chat_root_settle_hook"
    chat_root_send_queue.enqueue(root, "cm-hook", {})
    answers = iter([(0, {"queued": True}), (0, {"ok": True, "reply": "done"})])
    told: list[tuple[str, int, dict | None, bool]] = []

    def on_settle(entry, exit_code, payload):
        settled = chat_turn_settles.read_settle(chat_turn_settles.settle_id_for(root, entry.client_message_id))
        told.append((entry.client_message_id, exit_code, payload, settled is not None))

    policy = RunnerPolicy(root_is_idle=lambda _root: True, run_turn=lambda args, request: next(answers), on_settle=on_settle)
    run_queued_sends_once(policy)
    assert told == [], "a 'queued' answer is not a settle"
    assert chat_root_send_queue.find(root, "cm-hook") is not None

    run_queued_sends_once(policy)
    assert told == [("cm-hook", 0, {"ok": True, "reply": "done"}, True)]
    assert chat_root_send_queue.find(root, "cm-hook") is None

    # A raising hook is the hook's problem: the runner still removes the entry.
    chat_root_send_queue.enqueue(root, "cm-hook-2", {})
    broken = RunnerPolicy(root_is_idle=lambda _root: True, run_turn=lambda args, request: (0, {"ok": True}),
                          on_settle=lambda *_: 1 / 0)
    run_queued_sends_once(broken)
    assert chat_root_send_queue.find(root, "cm-hook-2") is None


def test_a_queued_turn_that_raises_settles_on_the_first_raise(isolate_agent_runtime_root):
    """RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE: a raising turn is run once, settles
    ``chat_turn_may_have_run`` with its error, tells ``on_settle`` once and leaves the queue. Killing mutation
    (run 2026-12-20): re-queue the entry in ``_run_entry``'s raise arm -> this test red (the entry stays, no settle)."""

    root = "persona_chat_root_raises"
    chat_root_send_queue.enqueue(root, "cm-raises", {})
    runs: list[str] = []
    told: list[tuple[str, int]] = []

    def run_turn(args, request):
        runs.append(args.client_message_id)
        raise RuntimeError("the turn broke")

    policy = RunnerPolicy(root_is_idle=lambda _root: True, run_turn=run_turn,
                          on_settle=lambda entry, code, _payload: told.append((entry.client_message_id, code)))
    run_queued_sends_once(policy)
    run_queued_sends_once(policy)
    assert runs == ["cm-raises"], "a raising turn is run once, never again"
    assert told == [("cm-raises", 2)]
    assert chat_root_send_queue.find(root, "cm-raises") is None
    settled = chat_turn_settles.read_settle(chat_turn_settles.settle_id_for(root, "cm-raises"))
    assert settled.frame()["refusal_class"] == "chat_turn_may_have_run"
    assert "RuntimeError" in settled.frame()["summary"]


def test_a_queued_turn_refused_before_sending_settles_with_its_refusal_block(isolate_agent_runtime_root):
    """RT-FU-A-TURN-SETTLE-CARRIES-THE-PROVIDERS-REFUSAL: the queued writer (``chat_root_send_runner``) reads the
    same terminal payload, so its settle carries the block too. Killing mutation (run 2026-11-21): ``_outcome_from``
    not reading the block -> this test red."""

    from agent_runtime.chat_turn import ProviderRefusal

    root = "persona_chat_root_refused"
    block = ProviderRefusal(status_code=0, failure_reason="api_key_control_character",
                            message="the key holds a control character").as_dict()
    chat_root_send_queue.enqueue(root, "cm-refused", {})
    policy = RunnerPolicy(root_is_idle=lambda _root: True, run_turn=lambda args, request: (1, {
        "ok": False, "error_kind": "chat_turn_provider_unavailable", "provider_refusal": block}))
    run_queued_sends_once(policy)
    settled = chat_turn_settles.read_settle(chat_turn_settles.settle_id_for(root, "cm-refused"))
    assert settled.provider_refusal == block
    assert settled.frame()["provider_refusal"]["failure_reason"] == "api_key_control_character"

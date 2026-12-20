"""Gateway Stage 7 -- the sender's half: an install-qualified request.

Two things are pinned here and they are the whole stage on this side of the wire.

**Deterministic refusals cost nothing.** An unknown install, a revoked edge, an ambiguous name and a
malformed qualifier are all pure functions of THIS install's peer store, so they are answered before
anything is sent: no peer call starts and nothing is queued.

**One peer call, and its answer is the reply.** A request to a paired install is ONE
``peer.agent_chat.execute`` call on a thread of its own (``remote.start_far_request``); whatever comes back
-- the turn's answer, a refusal, an install that did not answer, a replayed turn -- is sent to the sender as
the request's one reply. There is no retry loop and no record (row
``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``); the ``turn_request_id`` is still derived
from the request id, so a re-presented request replays on the far install instead of running twice.

The far install is a fake connection here, deliberately. What is under test is the LEG: what goes out, and
what reply each kind of answer becomes. The real wire is proven end to end by
``test_gateway_peer_cross_install_chat_e2e``, which runs two serve children.
"""

from __future__ import annotations

import json
import threading

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.chat_turn.engine import chat_root_send_queue as send_queue
from agent_runtime.devices.gateway_peers import record_peer, revoke_peer
from agent_runtime.running_work.dispatch.agent_chat_dispatch import remote
from agent_runtime.vocabulary import install_peer_dialler
from tests.agent_runtime.dispatch_turn_stub import replies_on, requests_in_flight, the_sender_is
from tests._downstream.load_wait import wait_for
from tools.agent_chat_tool import agent_chat_send

SENDER_ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"
SENDER = ("neko_supervisor", "personainst_neko")


@pytest.fixture
def store_home(tmp_path, monkeypatch):
    home = tmp_path / "bg-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    return home


@pytest.fixture
def runtime_root(tmp_path, monkeypatch):
    """A peer store of this install's own, reached the way production reaches it.

    The env layer wins in ``resolve_runtime``, so pinning ``HERMES_AGENT_RUNTIME_ROOT`` makes
    ``gateway_targets.peer_store_root()`` answer here -- and exercises that resolver rather than stubbing it.
    """

    root = tmp_path / "runtime"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(root))
    # The install's personas live in its runtime root, and a local send's admission asks the turn's own
    # resolver, which reads them: the samples the module's mark persisted went to the root this fixture
    # replaced, so they are persisted here too.
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.persona_samples import sample_personas

    for persona in sample_personas():
        AgentStore().save(persona)
    return root


@pytest.fixture
def sender(monkeypatch):
    the_sender_is(monkeypatch, SENDER_ROOT, SENDER)


@pytest.fixture
def far_calls(monkeypatch):
    """Record the peer calls a send would start, without making them: ``(dispatch_id, spec, request)``."""

    calls: list[tuple[str, dict, dict]] = []
    monkeypatch.setattr(remote, "start_far_request",
                        lambda dispatch_id, spec, request, reply: calls.append((dispatch_id, spec, request)))
    return calls


def _pair(root, *, install_id: str, name: str, machine_id: str = "mach_b0001") -> None:
    record_peer(
        root,
        peer_install_id=install_id,
        secret="a" * 64,
        display_name=name,
        endpoints=[{"host": "127.0.0.1", "port": 9000}], machine_id=machine_id,
    )


def _address(machine: str = "mach_b0001", instance: str = "personainst_dev", namespace: str | None = None) -> str:
    """An agent's address as its lookup row carries it; our own namespace unless one is named."""

    from agent_runtime.vocabulary import Kind
    from agent_runtime.install_roots import here

    return f"machine:{machine}/namespace:{namespace or here().get(Kind.NAMESPACE)}/persona-instance:{instance}"


def _send(**overrides):
    payload = {
        "target": _address(),
        "message": "Run the launcher suite on your machine and report failures.",
        "requested_by_session": SENDER_ROOT,
    }
    payload.update(overrides)
    return json.loads(agent_chat_send(**payload))


def _nothing_was_sent(far_calls) -> bool:
    return far_calls == [] and send_queue.roots_with_entries() == []


# -- the send: one route from the address; every refusal starts nothing ------
# KILLING MUTATIONS (lane w1127m-hmaddr3, each seen red): the route's namespace check dropped
# (test_an_address_in_another_namespace_is_refused_before_any_dial), the route's machine-id check
# dropped (test_an_address_naming_a_paired_machine_by_its_name_is_refused), ``addressing`` answering
# ``unsupported_persona`` for a bare unknown name (test_a_bare_unknown_name_is_not_here_and_reaches_no_peer).


@pytest.mark.parametrize(
    ("target", "reason"),
    [
        # The retired install-qualified spelling: no legacy path, even with a peer named "workstation".
        ("@workstation/dev", "not_an_address"),
        ("@workstation/personainst_dev", "not_an_address"),
        # Names a machine and namespace but no agent.
        ("machine:mach_b0001/namespace:base", "malformed_address"),
        ("persona-instance:personainst_dev", "not_an_address"),
        ("machine:/namespace:x/persona-instance:y", "not_an_address"),
        ("machine:mach_b0001/namespace:base/persona-instance:personainst_dev/chat:c1", "malformed_address"),
    ],
)
def test_text_that_is_no_agent_address_refuses_before_anything_is_sent(
    store_home, runtime_root, sender, far_calls, target, reason
):
    _pair(runtime_root, install_id="install-b", name="workstation")

    result = _send(target=target)

    assert result["ok"] is False
    assert result["error_kind"] == reason
    assert _nothing_was_sent(far_calls)


def test_an_address_on_an_unpaired_machine_refuses_and_sends_nothing(store_home, runtime_root, sender, far_calls):
    _pair(runtime_root, install_id="install-b", name="workstation")

    result = _send(target=_address(machine="mach_z0001"))

    assert result["error_kind"] == "machine_not_paired"
    assert _nothing_was_sent(far_calls)


def test_an_address_in_another_namespace_is_refused_before_any_dial(store_home, runtime_root, sender, far_calls):
    """No request crosses accounts: a paired machine in another namespace is not ours to reach."""

    _pair(runtime_root, install_id="install-b", name="workstation")

    result = _send(target=_address(namespace="someone-elses"))

    assert result["error_kind"] == "other_namespace"
    assert _nothing_was_sent(far_calls)


def test_an_address_naming_a_paired_machine_by_its_name_is_refused(store_home, runtime_root, sender, far_calls):
    """An address names a machine by its id; the edge's display name or install id is not a machine."""

    _pair(runtime_root, install_id="install-b", name="workstation")

    for machine in ("workstation", "install-b"):
        result = _send(target=_address(machine=machine))
        assert result["error_kind"] == "machine_not_paired"
    assert _nothing_was_sent(far_calls)


def test_a_revoked_edge_refuses_with_its_own_reason(store_home, runtime_root, sender, far_calls):
    _pair(runtime_root, install_id="install-b", name="workstation")
    revoke_peer(runtime_root, "install-b")

    result = _send()

    assert result["error_kind"] == "peer_revoked"
    assert _nothing_was_sent(far_calls)


def test_two_edges_on_one_machine_refuse_and_hand_back_both_ids(store_home, runtime_root, sender, far_calls):
    _pair(runtime_root, install_id="install-b", name="workstation")
    _pair(runtime_root, install_id="install-c", name="laptop")

    result = _send()

    assert result["error_kind"] == "ambiguous_peer_install"
    assert result["candidates"] == ["install-b", "install-c"]
    assert _nothing_was_sent(far_calls)


def test_a_bare_name_and_a_local_address_stay_on_this_machine(store_home, runtime_root, sender, far_calls):
    """A bare name never reaches the peer resolver, and an address on this machine is here."""

    from agent_runtime.vocabulary import Kind
    from agent_runtime.install_roots import here
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    _pair(runtime_root, install_id="install-b", name="workstation")
    handle = mint_placed_instance("dev").id
    for target in ("dev", _address(machine=here().get(Kind.MACHINE), instance=handle)):
        result = _send(target=target)
        assert result["ok"] is True, result
    assert far_calls == []
    entries = requests_in_flight()
    assert len(entries) == 2
    assert entries[1].args["persona_instance_id"] == handle


def test_a_bare_unknown_name_is_not_here_and_reaches_no_peer(store_home, runtime_root, sender, far_calls):
    """Owner 2026-12-04: a name with no machine resolves on this machine only, even when a paired
    machine has an agent by that name."""

    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    _pair(runtime_root, install_id="install-b", name="workstation")
    mint_placed_instance("dev")

    result = _send(target="Nobody Here")

    assert result["error_kind"] == "not_here"
    assert "machine=" in result["error"]
    assert _nothing_was_sent(far_calls)


# -- the send: a paired target is one peer call ------------------------------


def test_a_paired_send_starts_one_peer_call_that_names_the_id_not_the_name(store_home, runtime_root, sender, far_calls):
    _pair(runtime_root, install_id="install-b", name="workstation")

    result = _send(notify_operator=True)

    assert (result["ok"], result["dispatched"], result["session_id"]) == (True, True, None)
    assert "reply" not in result
    ((dispatch_id, spec, request),) = far_calls
    assert dispatch_id == result["dispatch_id"]
    assert spec["remote_install_id"] == "install-b"
    assert spec["remote_display_name"] == "workstation"
    assert spec["remote_target"] == "personainst_dev"
    assert spec["client_message_id"] == f"agent-dispatch-{dispatch_id}"
    assert request["sender_root"] == SENDER_ROOT and request["notify_operator"] is True
    # The request lives on the far install: nothing of it is queued here.
    assert send_queue.roots_with_entries() == []


# -- the leg: what each answer becomes ---------------------------------------


class _FakeConnection:
    """One dialled edge. Answers exactly the frames it was constructed with."""

    def __init__(self, frames: list[dict]):
        self._frames = list(frames)
        self.sent: list[dict] = []
        self.timeouts: list[float] = []
        self.closed = False

    def send(self, message):
        self.sent.append(message)

    def read_frame(self):
        return self._frames.pop(0) if self._frames else None

    def set_timeout(self, seconds):
        self.timeouts.append(seconds)

    def close(self):
        self.closed = True


def _ack(rid: str, request_id: str = "chat-1") -> dict:
    return {
        "jsonrpc": "2.0",
        "id": rid,
        "result": {"accepted": True, "request_id": request_id, "peer": "install-a"},
    }


def _turn_frames(request_id: str, payload: dict, code: int = 0) -> list[dict]:
    """One turn's frames as serve actually emits them.

    The event name comes from the module under test rather than being spelled here, and that is not
    tidiness: it said ``"stdout"`` originally, the production reader said ``"stdout"``, and the two agreed
    with each other and with nothing else -- serve builds its out proxy as ``_LineFrameProxy(frames,
    "line")``. A fake that spells the wire itself is a fake that can be wrong in the same direction as the
    code it tests.
    """

    return [
        {"id": request_id, "event": remote.SERVE_STDOUT_EVENT, "line": line}
        for line in json.dumps(payload, indent=2).split("\n")
    ] + [{"id": request_id, "event": "exit", "code": code}]


def _answer_with(connection):
    install_peer_dialler(lambda root, install_id, *, timeout_seconds, **_: (connection, {"event": "hello_ok"}))


def _far_install_answers(payload: dict) -> threading.Event:
    """Dial an install whose turn answers ``payload``, once the returned gate is set (its frames are named by
    the request id the send mints, so they are built at dial time)."""

    gate = threading.Event()

    def dial(root, install_id, *, timeout_seconds, **_):
        gate.wait(10)
        # The request's own id is derived into the call's id; the fake answers whatever call it was sent.
        return _AnswersWhatItIsAsked(payload), {"event": "hello_ok"}

    install_peer_dialler(dial)
    return gate


class _AnswersWhatItIsAsked(_FakeConnection):
    """A fake edge that acks the execute it is sent (under that call's id) and then streams ``payload``."""

    def __init__(self, payload: dict):
        super().__init__([])
        self._payload = payload

    def send(self, message):
        super().send(message)
        self._frames = [_ack(message["id"])] + _turn_frames("chat-1", self._payload)


def _await_reply():
    wait_for(lambda: replies_on(SENDER_ROOT), 10, what="the far request's reply")
    (reply,) = replies_on(SENDER_ROOT)
    return reply


def test_a_paired_send_returns_at_once_and_the_far_answer_arrives_as_its_own_message(
    store_home, runtime_root, sender
):
    """Owner 2026-12-04 ("it should just send it right away no wait needed"), the paired half: a send to an
    agent on a paired machine returns its handle with no reply in it, the far serve runs the turn as its own
    (``peer.agent_chat.execute``), and its answer is delivered here as one message.

    # MUTATION: make ``local.send_reply`` return False at the top, and this reddens (nothing is delivered).
    """

    _pair(runtime_root, install_id="install-b", name="workstation")
    gate = _far_install_answers({"ok": True, "reply": "suite is green on B", "session_id": "root-on-b"})

    result = _send()

    # The send is back while the far call is still waiting on its dial: the sender is not held.
    assert (result["ok"], result["dispatched"]) == (True, True) and "reply" not in result
    assert replies_on(SENDER_ROOT) == []
    gate.set()
    reply = _await_reply()

    assert reply.client_message_id == f"dispatch-delivery-{result['dispatch_id']}"
    assert "suite is green on B" in reply.args["message"] and "root-on-b" in reply.args["message"]
    assert requests_in_flight() == []


def test_a_far_question_reaches_the_asker_with_its_token_and_the_answer_goes_out_carrying_it(
    store_home, runtime_root, sender, monkeypatch
):
    """RT-FU-A-CLARIFY-ANSWER-REACHES-AN-AGENT-ON-A-PAIRED-MACHINE, the sender's half: B's agent asks back; the
    reply hands the asker B's token; an answer with it to that same address goes out on
    ``peer.agent_chat.execute`` carrying the token.

    *Killing mutation:* ``far_result`` drops ``clarify_request`` from its result -> the reply has no token, red."""

    _pair(runtime_root, install_id="install-b", name="workstation")
    token = "clarify-0123456789ab"
    gate = _far_install_answers({
        "ok": True, "reply": "launcher or backend?", "session_id": "root-on-b",
        "clarify_request": {"question": "launcher or backend?", "clarify_token": token},
    })
    gate.set()
    _send()
    assert f"clarify_token={token}" in _await_reply().args["message"]

    calls = []
    monkeypatch.setattr(remote, "start_far_request",
                        lambda dispatch_id, spec, request, reply: calls.append((dispatch_id, spec)))
    answer = _send(message="launcher", clarify_token=token)

    assert answer["ok"] is True, answer
    params = remote.build_peer_execute_params(*calls[0])
    assert (params["clarify_token"], params["target"]) == (token, "personainst_dev")


# -- the params on the wire --------------------------------------------------


def test_the_turn_request_id_is_derived_from_the_request_and_the_chain_stays_home():
    spec = {
        "client_message_id": "agent-dispatch-dispatch-abc",
        "remote_target": "dev",
        "message": "go",
        "max_seconds": 300.0,
        "title": "suite",
        "relay_chain": ["neko_supervisor", "alice"],
        "requested_by": "agent:root-1",
        "clarify_token": "tok",
    }
    params = remote.build_peer_execute_params("dispatch-abc", spec)

    assert params["turn_request_id"] == "agent-dispatch-dispatch-abc"
    assert params["target"] == "dev"
    assert params["title"] == "suite"
    # Not forwarded, each for its own stated reason: a chain B cannot verify is a cycle guard that can be
    # talked past; provenance is B's to decide from the connection. A clarify token travels: it is B's
    # ticket, answered on B (plan D6).
    assert "relay_chain" not in params
    assert "requested_by" not in params
    assert params["clarify_token"] == "tok"


def test_the_stdout_event_name_is_taken_from_serve_rather_than_guessed():
    """The fence under the correction above: read the event name off every ``_LineFrameProxy(...)``
    construction in serve, so a rename in serve reds here instead of silently emptying every remote payload.

    serve is a package since lane H4 (now ``agent_runtime/serve_process/``); the walk covers every module in
    it, so a construction that moves between modules stays seen, and the proxy's first argument may be spelled
    any way."""

    import ast
    from pathlib import Path

    serve_dir = Path(__file__).resolve().parents[2] / "agent_runtime" / "serve_process"
    modules = sorted(serve_dir.glob("*.py"))
    assert modules, serve_dir

    event_names: list[str] = []
    for module in modules:
        for node in ast.walk(ast.parse(module.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "_LineFrameProxy"
                and len(node.args) == 2
                and isinstance(node.args[1], ast.Constant)
            ):
                event_names.append(node.args[1].value)

    assert remote.SERVE_STDOUT_EVENT in event_names
    # ...and the error stream really is the one named after itself, which is what makes the out stream's
    # name surprising in the first place.
    assert "stderr" in event_names


def _spec(dispatch_id: str = "dispatch-remote1") -> dict:
    return {
        "client_message_id": f"agent-dispatch-{dispatch_id}",
        "remote_install_id": "install-b",
        "remote_display_name": "workstation",
        "remote_target": "dev",
        "message": "go",
        "max_seconds": 60.0,
    }


RID = "peer-exec-dispatch-remote1"


def test_an_offline_install_is_one_dial_and_the_sender_is_told(store_home):
    dials = []

    def dead_dial(root, install_id, *, timeout_seconds, **_):
        dials.append(timeout_seconds)
        raise ConnectionError(f"no endpoint on the {install_id!r} row answered")

    install_peer_dialler(dead_dial)

    result = remote.far_result("dispatch-remote1", _spec())

    # One attempt, bounded by R8's per-attempt dial timeout; the answer IS the reply, not a retry.
    assert dials == [remote.PEER_DIAL_TIMEOUT_SECONDS]
    assert result["state"] == "error"
    assert remote.REMOTE_UNREACHABLE_REASON in result["error"] and "send again later" in result["error"]
    assert result["remote"] == {"install_id": "install-b", "reason": remote.REMOTE_UNREACHABLE_REASON}


def test_a_refusal_from_the_far_install_is_the_reply(store_home):
    """Deterministic: an unknown persona on B is refused the same way every time, so the sender is told once."""

    connection = _FakeConnection([{
        "jsonrpc": "2.0", "id": RID,
        "error": {"code": -32000, "message": "no persona 'dev' on this install", "data": {"reason": "unknown_persona"}},
    }])
    _answer_with(connection)

    result = remote.far_result("dispatch-remote1", _spec())

    assert result["state"] == "error"
    assert result["remote"] == {"install_id": "install-b", "reason": "unknown_persona"}
    assert "workstation refused the request" in result["error"]
    assert connection.closed is True


def test_a_completed_remote_turn_is_the_reply_like_a_local_one(store_home):
    payload = {
        "capability_id": "mission_chat_message",
        "ok": True,
        "reply": "suite is green, 4102 passed",
        "session_id": "root-on-b",
        "total_tokens": 1234,
    }
    connection = _FakeConnection([_ack(RID)] + _turn_frames("chat-1", payload))
    _answer_with(connection)

    result = remote.far_result("dispatch-remote1", _spec())

    assert (result["state"], result["reply"], result["target_session_id"]) == (
        "completed", "suite is green, 4102 passed", "root-on-b")
    assert result["remote"] == {"install_id": "install-b"}
    # The dial timeout bounded the DIAL; the turn read was re-armed to the sender's own budget.
    assert connection.timeouts == [60.0 + remote.KILL_GRACE_SECONDS]
    assert connection.closed is True
    # And the request that went out carried the derived id.
    assert connection.sent[0]["method"] == "peer.agent_chat.execute"
    assert connection.sent[0]["params"]["turn_request_id"] == "agent-dispatch-dispatch-remote1"


def test_an_edge_that_dies_mid_turn_is_unknown_and_is_not_dialled_again(store_home):
    """The turn was accepted and then the socket ended: the far turn may have run, so the sender is told that
    (``unknown``) after ONE call. The ``turn_request_id`` is derived from the request id, so a re-presented
    request replays on B instead of running the agent twice."""

    dialled = []
    dead = _FakeConnection([_ack(RID)])  # ack, then the socket ends
    install_peer_dialler(lambda root, install_id, *, timeout_seconds, **_: (dialled.append(1), dead)[1:] + ({"event": "hello_ok"},))

    result = remote.far_result("dispatch-remote1", _spec())

    assert dialled == [1]
    assert result["state"] == "unknown"
    assert "no reply came back" in result["error"]
    assert dead.closed is True


def test_a_replayed_turn_is_unknown_and_points_at_the_thread_on_the_other_install(store_home):
    """B's per-request frames go to the sink of the connection that ASKED, so when the same
    ``turn_request_id`` comes back on a new socket B replays its ack and emits nothing: a reader waiting for
    an exit frame would sit until its own timeout for a turn that finished somewhere else. (The Stage 7
    acceptance hung on exactly this.) The reply says plainly that the answer is on the other install."""

    connection = _FakeConnection([{
        "jsonrpc": "2.0", "id": RID,
        "result": {"accepted": True, "request_id": "chat-1", "idempotent_replay": True, "settled": True, "exit_code": 0},
    }])
    _answer_with(connection)

    result = remote.far_result("dispatch-remote1", _spec())

    assert result["state"] == "unknown"
    assert result["remote"]["reason"] == "peer_turn_replayed"
    assert "in the thread on that install" in result["error"]
    # It never armed the long read, because it never intended to read.
    assert connection.timeouts == []


def test_a_turn_with_no_payload_is_unknown_rather_than_an_empty_reply(store_home):
    connection = _FakeConnection([_ack(RID), {"id": "chat-1", "event": "exit", "code": 3}])
    _answer_with(connection)

    result = remote.far_result("dispatch-remote1", _spec())

    assert result["state"] == "unknown"
    assert "no reply came back" in result["error"]


def test_frames_for_another_request_on_the_same_socket_are_ignored(store_home):
    payload = {"capability_id": "mission_chat_message", "ok": True, "reply": "ours"}
    connection = _FakeConnection([
        _ack(RID),
        {"id": "chat-someone-else", "event": remote.SERVE_STDOUT_EVENT, "line": '{"capability_id": "x", "ok": false}'},
        *_turn_frames("chat-1", payload),
    ])
    _answer_with(connection)

    assert remote.far_result("dispatch-remote1", _spec())["reply"] == "ours"

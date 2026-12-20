"""``agent_chat_send`` -- a request to another agent, from its consumers' side (owner 2026-12-04: no wait).

The promise is "go do this, I'll keep working, bring me the answer later". A request is an ordinary
queued send on the TARGET's chat root (row ``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``);
the queued-send runner runs it, and when it settles the serve's ``on_settle`` queues ONE reply on the SENDER's
root. These tests send through the real tool, run the queued entry through the real runner
(``dispatch_turn_stub.run_queue``) with only the mission-chat door stubbed, and read the queue: what the target
was given, what the sender is told, and the refusals that keep a request from being run and then dropped.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.chat_turn.engine import chat_root_send_queue as send_queue
from agent_runtime.running_work import RELAY_CHAIN, RELAY_PARENT_TURN
from agent_runtime.running_work import agent_chat_dispatch
from agent_runtime.running_work.dispatch.agent_chat_dispatch import local
from tests.agent_runtime.dispatch_turn_stub import (
    StubTurn,
    bind_stub_turn,
    replies_on,
    request_policy,
    requests_in_flight,
    run_queue,
    run_queue_in_background,
    the_sender_is,
)
from tools.agent_chat_tool import (
    AGENT_CHAT_DISPATCHES_SCHEMA,
    AGENT_CHAT_SEND_SCHEMA,
    agent_chat_dispatches,
    agent_chat_send,
)
from tools.registry import registry

SENDER_ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"
SENDER = ("neko_supervisor", "personainst_neko")


@pytest.fixture
def store_home(tmp_path, monkeypatch):
    home = tmp_path / "bg-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    # A bare ``dev`` send needs an instance in reach: it is no longer sent to the hidden copy
    # (RT-A-SEND-TO-AN-AGENT-WITH-NO-INSTANCE-IN-REACH-IS-PLACED-OR-REFUSED).
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    mint_placed_instance("dev")
    return home


@pytest.fixture
def sender(store_home, monkeypatch):
    """The lane a request's answer can land on: ``SENDER_ROOT`` is owned by an agent."""

    the_sender_is(monkeypatch, SENDER_ROOT, SENDER)


def _send(**overrides):
    payload = {
        "target": "dev",
        "message": "Run the full launcher suite and report failures.",
        "requested_by_session": SENDER_ROOT,
    }
    payload.update(overrides)
    return json.loads(agent_chat_send(**payload))


def _entry(handle):
    """The queue entry a sent request is: on the target's root, waiting or running."""

    entry = local.find_request(handle["dispatch_id"])
    assert entry is not None, "the request is not in the target's queue"
    return entry


def _run_target(handle):
    """Run the target's turn from the queue (and only it: the sender's reply stays queued to be read)."""

    run_queue(request_policy(idle=lambda root: root == handle["session_id"]))


# --------------------------------------------------------------------------
# the send: a handle at once, the request on the target's queue
# --------------------------------------------------------------------------


def test_a_send_returns_a_handle_at_once_and_the_request_waits_on_the_targets_chat(sender, monkeypatch):
    stub = bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "3 failures", "session_id": "s-dev"}))
    token = RELAY_PARENT_TURN.set("turn-parent-1")
    try:
        result = _send(notify_operator=True)
    finally:
        RELAY_PARENT_TURN.reset(token)

    assert (result["ok"], result["dispatched"], result["target_persona"]) == (True, True, "dev")
    assert result["dispatch_id"] and result["started_at"] > 0 and result["notify_operator"] is True
    # The reply is deliberately ABSENT: an agent handed an empty `reply` field would read it as
    # "they had nothing to say" and act on the silence.
    assert "reply" not in result
    assert "do not re-send" in result["next_expected"]
    # The send did not run the target's turn: the request is an ordinary entry on the target's chat.
    assert stub.calls == []
    entry = _entry(result)
    assert (entry.root_session_id, entry.client_message_id) == (result["session_id"], f"agent-dispatch-{result['dispatch_id']}")
    request = local.request_of(entry)
    assert request["sender_root"] == SENDER_ROOT and request["parent_turn_id"] == "turn-parent-1"
    assert request["ask"].startswith("Run the full launcher suite") and request["notify_operator"] is True


def test_a_request_reaches_its_target_and_its_reply_reaches_the_sender_once(sender, monkeypatch):
    """The one round trip: the target's turn runs exactly once, on the target's root, with the ask; its
    settle (the serve's own ``on_settle``) queues exactly one reply on the SENDER's root carrying the answer.
    """
    # MUTATION: drop the ``reply_to_sender`` call in ``serve_process/queued_turns.py::_work_settled`` and this
    # reddens (no reply entry on the sender's root).

    stub = bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "3 failures", "session_id": "s-dev"}))
    result = _send()

    _run_target(result)
    run_queue(request_policy(idle=lambda root: root == result["session_id"]))  # a second pass finds nothing to rerun

    assert len(stub.calls) == 1
    assert stub.calls[0].session_id == result["session_id"]
    assert stub.calls[0].message.startswith("Run the full launcher suite")
    assert requests_in_flight() == []
    (reply,) = replies_on(SENDER_ROOT)
    assert reply.client_message_id == f"dispatch-delivery-{result['dispatch_id']}"
    assert "3 failures" in reply.args["message"] and "Status: completed" in reply.args["message"]
    assert send_queue.entries(result["session_id"]) == []


def test_a_turn_that_hands_back_nothing_is_an_error_the_sender_is_told(sender, monkeypatch):
    bind_stub_turn(monkeypatch, StubTurn(None, exit_code=1))
    result = _send()

    _run_target(result)

    (reply,) = replies_on(SENDER_ROOT)
    assert "Status: error" in reply.args["message"] and "failed before it replied" in reply.args["message"]


def test_a_typed_chokepoint_refusal_still_reaches_the_sender(sender, monkeypatch):
    """A cycle refusal on a detached hop must not vanish: the guard runs where it always ran (the handler
    the queued turn enters); only WHEN the sender hears about it changes."""

    bind_stub_turn(monkeypatch, StubTurn(
        {"ok": False, "error_kind": "relay_cycle", "error": "relay cycle detected"}, exit_code=2))
    result = _send()

    _run_target(result)

    (reply,) = replies_on(SENDER_ROOT)
    assert "Nothing was executed" in reply.args["message"]


# --------------------------------------------------------------------------
# cancel: waiting, running, finished, and the sender's own Stop
# --------------------------------------------------------------------------


def test_a_cancelled_request_never_runs_and_its_sender_is_told(sender, monkeypatch):
    """A request still waiting is taken out of the target's queue, so its turn never runs, and the sender gets
    its one reply saying it was cancelled.
    """
    # MUTATION: skip ``send_queue.remove`` in ``local.request_cancel`` and this reddens (the turn runs).

    stub = bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "ran anyway"}))
    result = _send()

    answer = local.request_cancel(result["dispatch_id"], reason="operator_stop")
    _run_target(result)

    assert answer["outcome"] == "cancelled"
    assert stub.calls == []
    assert requests_in_flight() == []
    (reply,) = replies_on(SENDER_ROOT)
    assert "Status: cancelled" in reply.args["message"] and "operator_stop" in reply.args["message"]


def test_a_running_requests_cancel_stops_its_turn_and_its_sender_gets_one_reply(sender, monkeypatch):
    """Stop reaches the running turn through its agent's own interrupt seam (``live_turns``); the settle that
    follows is the sender's one reply, in the stopped state.
    """
    # MUTATION: make ``local.interrupt_dispatch_turn`` return False without interrupting and this reddens
    # (the turn is never interrupted).

    stub = bind_stub_turn(monkeypatch, StubTurn(block=True))
    result = _send()
    worker = run_queue_in_background(request_policy(idle=lambda root: root == result["session_id"]))
    assert stub.started.wait(10), "the target's turn did not start"
    assert local.summarize_for_caller(_entry(result))["state"] == "running"

    answer = local.request_cancel(result["dispatch_id"], reason="operator_stop")
    worker.join(10)

    assert answer["outcome"] == "stopping"
    assert not worker.is_alive() and stub.interrupted.is_set()
    (reply,) = replies_on(SENDER_ROOT)
    assert "Status: cancelled" in reply.args["message"]
    assert requests_in_flight() == []


def test_a_cancel_that_lands_after_the_turn_replied_keeps_the_reply(sender, monkeypatch):
    stub = StubTurn(block=True, ignore_interrupt=True,
                    payload_on_release={"ok": True, "reply": "done already", "session_id": "s-dev"})
    bind_stub_turn(monkeypatch, stub)
    result = _send()
    worker = run_queue_in_background(request_policy(idle=lambda root: root == result["session_id"]))
    assert stub.started.wait(10)

    assert local.request_cancel(result["dispatch_id"])["outcome"] == "stopping"
    assert stub.interrupted.wait(10)
    stub.release.set()  # the reply was already on its way out
    worker.join(10)

    (reply,) = replies_on(SENDER_ROOT)
    assert "done already" in reply.args["message"] and "Status: completed" in reply.args["message"]


def test_cancel_of_a_finished_request_reports_already_finished_and_sends_nothing_more(sender, monkeypatch):
    bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "kept"}))
    result = _send()
    _run_target(result)

    answer = local.request_cancel(result["dispatch_id"])

    assert answer == {"dispatch_id": result["dispatch_id"], "outcome": "already_finished"}
    assert len(replies_on(SENDER_ROOT)) == 1


def test_stop_cancels_only_the_stopped_turns_own_requests(sender):
    from agent_runtime.running_work.running.cancel import cancel_turn_dispatches

    handles = {}
    for turn in ("turn-A", "turn-B"):
        token = RELAY_PARENT_TURN.set(turn)
        try:
            handles[turn] = _send()["dispatch_id"]
        finally:
            RELAY_PARENT_TURN.reset(token)

    stopped = cancel_turn_dispatches(SENDER_ROOT, "turn-A", reason="operator_stop")

    assert [(row["dispatch_id"], row["outcome"]) for row in stopped] == [(handles["turn-A"], "cancelled")]
    assert [local.request_of(entry)["dispatch_id"] for entry in requests_in_flight()] == [handles["turn-B"]]


def test_a_lead_can_stop_its_own_request_and_not_another_agents(sender, monkeypatch):
    other_root = "persona_chat_personainst_qa_bbbbbbbbbbbb"
    the_sender_is(monkeypatch, other_root, ("qa", "personainst_qa"))
    foreign = _send(requested_by_session=other_root)
    the_sender_is(monkeypatch, SENDER_ROOT, SENDER)
    mine = _send()

    refused = json.loads(agent_chat_dispatches(cancel=foreign["dispatch_id"], requested_by_session=SENDER_ROOT))
    stopped = json.loads(agent_chat_dispatches(cancel=mine["dispatch_id"], requested_by_session=SENDER_ROOT))

    assert (refused["ok"], refused["error_kind"]) == (False, "dispatch_not_yours")
    assert local.find_request(foreign["dispatch_id"]) is not None, "another agent's request was stopped"
    assert (stopped["ok"], stopped["outcome"]) == (True, "cancelled")
    assert local.find_request(mine["dispatch_id"]) is None


# --------------------------------------------------------------------------
# agent_chat_dispatches: the caller's own requests still in flight
# --------------------------------------------------------------------------


def test_dispatches_lists_only_the_callers_own_requests(sender, monkeypatch):
    mine = _send()["dispatch_id"]
    other_root = "persona_chat_personainst_qa_bbbbbbbbbbbb"
    the_sender_is(monkeypatch, other_root, ("qa", "personainst_qa"))
    other = _send(requested_by_session=other_root)["dispatch_id"]

    listed = json.loads(agent_chat_dispatches(requested_by_session=SENDER_ROOT))

    assert listed["ok"] is True
    assert [row["dispatch_id"] for row in listed["dispatches"]] == [mine]
    assert other not in json.dumps(listed)
    assert listed["running"] == 1


def test_dispatches_without_a_session_lists_nothing_not_everything(sender):
    _send()

    listed = json.loads(agent_chat_dispatches(requested_by_session=None))

    assert listed["count"] == 0
    assert listed["dispatches"] == []


def test_dispatches_never_carries_the_whole_ask_and_a_finished_request_is_no_row(sender, monkeypatch):
    """A status check must not cost the same context as the request itself; a finished request is its reply."""

    bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "ok"}))
    finished = _send()
    long_ask = _send(message="y" * 3000)

    _run_target(finished)
    running = json.loads(agent_chat_dispatches(requested_by_session=SENDER_ROOT, state="running"))
    done = json.loads(agent_chat_dispatches(requested_by_session=SENDER_ROOT, state="done"))

    assert [row["dispatch_id"] for row in running["dispatches"]] == [long_ask["dispatch_id"]]
    assert len(running["dispatches"][0]["ask_excerpt"]) == 200
    assert done["dispatches"] == []


# --------------------------------------------------------------------------
# admission: never accept a promise this lane cannot keep (SECURITY)
# --------------------------------------------------------------------------


def test_a_send_to_the_senders_own_instance_is_refused_and_never_queued(sender):
    """RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-GOES-BACK-TO-THE-SENDER-AND-A-REFUSED-SEND-SAYS-OK: a ``wait=false``
    send onto the sender's own instance is refused ``ok: false, relay_cycle`` by the turn's own resolver and
    queues nothing. Killing mutation: ``Send.local_target`` returns None instead of ``admit_send(...)`` ->
    ``ok: true, dispatched: true`` and one queued request, red."""

    token = RELAY_CHAIN.set(("personainst_dev",))
    try:
        result = _send(target="@personainst_dev")
    finally:
        RELAY_CHAIN.reset(token)

    assert (result["ok"], result["error_kind"]) == (False, "relay_cycle")
    assert "dispatched" not in result
    assert send_queue.roots_with_entries() == []


def test_a_lane_with_no_chat_session_refuses_the_promise(sender):
    """No session means nowhere to deliver the reply: refuse, never run-and-drop."""

    result = _send(requested_by_session=None)

    assert (result["ok"], result["error_kind"]) == (False, "async_delivery_unavailable")
    assert send_queue.roots_with_entries() == []


def test_a_sender_root_no_agent_owns_is_refused_before_anything_runs(store_home, monkeypatch):
    """Run-and-drop is the one outcome this lane must never have: the reply addresses the sender's root by
    the same resolver the send checks, so a root it cannot resolve never gets its request queued."""

    the_sender_is(monkeypatch, "persona_chat_personainst_someone_else_cccccccccccc", SENDER)

    result = _send()

    assert (result["ok"], result["error_kind"]) == (False, "async_delivery_unavailable")
    assert send_queue.roots_with_entries() == []


def test_a_queue_failure_refuses_the_send_and_nothing_is_left_behind(sender, monkeypatch):
    def boom(**kw):
        raise RuntimeError("queue gone")

    monkeypatch.setattr(local, "queue_request", boom)

    result = _send()

    assert (result["ok"], result["error_kind"]) == (False, "dispatch_queue_failed")
    assert "nothing was sent" in result["error"]
    assert requests_in_flight() == []


def test_a_detached_request_gets_the_background_budget_and_still_forwards_the_chain(sender):
    """A detached request is a NEW CHAIN ROOT with its own clock (operator ruling 2026-08-03): nobody is blocked
    on it, so the sender's remaining conversational window is not what it gets. The chain still travels, so
    depth and cycle detection at the handler's chokepoint cannot be escaped by "buying more time"."""

    import time

    chain_token = RELAY_CHAIN.set(("neko_supervisor", "qa"))
    from agent_runtime.running_work import RELAY_DEADLINE

    deadline_token = RELAY_DEADLINE.set(time.time() + 12.0)
    try:
        result = _send()
    finally:
        RELAY_CHAIN.reset(chain_token)
        RELAY_DEADLINE.reset(deadline_token)

    assert result["ok"] is True and result["relay_chain"] == ["neko_supervisor", "qa"]
    args = _entry(result).args
    assert args["relay_chain"] == ["neko_supervisor", "qa"]
    assert args["max_seconds"] >= 1800  # sized by the dispatch budget, not the 12s that was left
    assert args["relay_deadline_epoch"] is None  # minted when the turn starts, so waiting burns nothing


def test_a_refusal_is_rewritten_for_the_lane_it_will_be_read_on():
    """"Answer your caller with what you have" is nonsense in a delivered turn: the reply is read minutes
    later, as its own turn, by an agent with no caller waiting."""

    text = agent_chat_dispatch._detached_error_text(
        {"error_kind": "relay_budget_exhausted", "error": "Answer your caller with what you have."}
    )
    assert "Answer your caller" not in text
    assert "Re-dispatch" in text

    cycle = agent_chat_dispatch._detached_error_text({"error_kind": "relay_cycle", "error": "relay cycle detected"})
    assert "Nothing was executed" in cycle

    # Anything without lane-specific guidance passes through verbatim.
    assert agent_chat_dispatch._detached_error_text({"error": "provider exploded"}) == "provider exploded"


# --------------------------------------------------------------------------
# payload integrity: a silent wrong answer is the failure class here
# (the peer frame reader, ``parse_reply_payload``)
# --------------------------------------------------------------------------


def test_the_payload_survives_noise_on_both_sides_of_it():
    """``emit_json`` is indented multi-line, and children print other things: the SQLite WAL warning arrives
    before, provider teardown chatter after."""

    text = (
        "state.db: linked SQLite is vulnerable {not json}\n"
        '{\n  "ok": true,\n  "reply": "done"\n}\n'
        "some trailing chatter\n"
    )
    assert agent_chat_dispatch.parse_reply_payload(text) == {"ok": True, "reply": "done"}
    assert agent_chat_dispatch.parse_reply_payload("") is None
    assert agent_chat_dispatch.parse_reply_payload("no json at all") is None


def test_trailing_json_after_the_payload_does_not_become_the_result():
    """"Last object wins" was wrong in BOTH directions: a shutdown notice printed after a successful turn turned
    it into an error; a trailing ``{}`` turned it into a success with an EMPTY reply. The handler's own
    ``capability_id`` is the discriminator, so ordering stops deciding."""

    payload = {"ok": True, "capability_id": "mission.chat.message", "reply": "3 failures"}
    text = json.dumps(payload) + '\n{"event":"mcp_shutdown","ok":false}\n'
    assert agent_chat_dispatch.parse_reply_payload(text) == payload
    assert agent_chat_dispatch.parse_reply_payload(json.dumps(payload) + "\n{}\n") == payload
    assert agent_chat_dispatch.parse_reply_payload(json.dumps(payload) + '\n{"ok": true}\n') == payload
    # A payload with no marker at all is still better than reporting nothing.
    assert agent_chat_dispatch.parse_reply_payload('{"ok": true, "reply": "hi"}') == {"ok": True, "reply": "hi"}


# --------------------------------------------------------------------------
# schema / registration
# --------------------------------------------------------------------------


def test_both_tools_are_registered_on_the_agent_chat_toolset():
    for name in ("agent_chat_send", "agent_chat_dispatches"):
        entry = registry.get_entry(name)
        assert entry is not None, name
        assert entry.toolset == "agent_chat"
    assert AGENT_CHAT_DISPATCHES_SCHEMA["parameters"]["required"] == []


def test_max_seconds_has_no_schema_default_so_the_dispatch_budget_survives():
    """A materialised 240 default would silently cap every background dispatch."""

    assert "default" not in AGENT_CHAT_SEND_SCHEMA["parameters"]["properties"]["max_seconds"]


def test_the_send_schema_says_the_reply_arrives_later():
    description = AGENT_CHAT_SEND_SCHEMA["description"]
    assert "wait" not in AGENT_CHAT_SEND_SCHEMA["parameters"]["properties"]
    assert "returns immediately with a `dispatch_id`" in description
    assert "as a NEW message" in description
    assert "agent_chat_dispatches" in description

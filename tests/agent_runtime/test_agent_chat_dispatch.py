"""``agent_chat_send`` -- a request to another agent, from its consumers' side (owner 2026-12-04: no wait).

The promise is "go do this, I'll keep working, bring me the answer later". A request is one message in the TARGET's
chat, which its session owner runs; when it ended the serve's pass tells the SENDER's chat once. These tests send through
the real tool on a recorded owner and read what the target was given, what the sender is told, and the refusals that keep
a request from being run and then dropped. Real turns: ``test_agent_messages_on_the_session_owner``.
"""

from __future__ import annotations

import json
from contextlib import closing

import pytest

from agent_runtime.agent_requests import agent_chat_dispatch
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.asking_agent import Asker, asker, recorded_owner, teammates  # noqa: F401  (fixtures)
from tests.agent_runtime.chat_seed import agent_with_profile, chat_store
from tools.agent_chat_tool import AGENT_CHAT_DISPATCHES_SCHEMA, AGENT_CHAT_SEND_SCHEMA
from tools.registry import registry

pytestmark = pytest.mark.usefixtures("teammates")


@pytest.fixture
def other(asker):  # noqa: F811
    """A second agent that asks."""
    home, agent = agent_with_profile("bob")
    return Asker(asker.owner, home, agent.id)


def _dispatches(root, **args):
    return json.loads(registry.dispatch("agent_chat_dispatches", args, session_id=root))


# -- the send ---------------------------------------------------------------


def test_a_send_returns_a_handle_at_once_and_the_request_waits_on_the_targets_chat(asker):  # noqa: F811
    with asker.in_a_turn():
        result = asker.send(message="Run the full launcher suite and report failures.", notify_operator=True)

    assert (result["ok"], result["dispatched"], result["target_persona"]) == (True, True, "dev")
    assert result["started_at"] > 0 and result["notify_operator"] is True
    # The reply is deliberately ABSENT: an agent handed an empty `reply` field would read it as
    # "they had nothing to say" and act on the silence.
    assert "reply" not in result
    assert "do not re-send" in result["next_expected"]
    [request], [note] = asker.requests(), asker.notes()
    assert (request["session_id"], request["submission_id"]) == (result["session_id"], f"dispatch:{result['dispatch_id']}")
    assert (note["sender_root"], note["parent_turn_id"]) == (asker.root, "dispatch:asked-me")
    assert note["ask"].startswith("Run the full launcher suite") and note["notify_operator"] is True


def test_a_new_thread_belongs_to_the_asking_chats_account(asker):  # noqa: F811
    """RT-RELAY-THREAD-REFUSES-ITS-OWN-OPERATOR (seen live 2026-11-12): the person opens the thread an agent opened for
    them, and no other account does. The asking chat is in its own agent's store, not in the target's.
    MUTATION: pass no ``client_scope`` to ``create_chat`` in ``on_owner.send_request`` -> it is nobody's, red."""
    from agent_runtime.chats import ConversationOwnerError, open_chat

    mine, theirs = "a" * 64, "b" * 64
    with closing(chat_store(asker.home)) as db:
        db.sessions.patch_model_config(asker.root, {"client_scope": mine})
    with open_chat(asker.send(new_session=True)["session_id"]) as (chat, _db):
        assert chat.require_owner(mine) == mine
        with pytest.raises(ConversationOwnerError, match="conversation_owner_changed"):
            chat.require_owner(theirs)


@pytest.mark.parametrize("fact", ["peer_install_id", "lens_monitor_id"])
def test_a_new_thread_belongs_to_whom_its_askers_chat_belongs_to(asker, fact):  # noqa: F811
    """MUTATION: answer ``{}`` for either fact in ``agent_recall._thread_owner`` -> an account opens the thread, red;
    bind every first chat in ``send_request`` -> it is the agent's current one, red; ask ``admits`` in
    ``_admitted_words`` -> the paired install's agent never hears the reply, red."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import ConversationOwnerError, open_chat
    from agent_runtime.chat_history import require_peer_chat

    with closing(chat_store(asker.home)) as db:
        db.sessions.patch_model_config(asker.root, {fact: "far"})
    asker.send("personainst_dev_agent_2")
    [request] = asker.requests()
    thread = request["session_id"]

    with open_chat(thread) as (chat, _db), pytest.raises(ConversationOwnerError, match="conversation_owner_changed"):
        chat.require_owner("a" * 64)
    with pytest.raises(ConversationOwnerError):
        require_peer_chat(thread, "another")
    if fact == "peer_install_id":
        require_peer_chat(thread, "far")
    assert PersonaInstanceStore().get("personainst_dev_agent_2").default_chat_session_id != thread
    asker.owner.take(thread, request["home"])
    asker.owner.end(thread, reply="forty-two rows")
    assert "forty-two rows" in asker.hear()[0]["text"]


def test_a_chat_that_does_not_say_whose_it_is_opens_no_thread(asker):  # noqa: F811
    """MUTATION: drop the ``thread_owner is None`` check in ``send_request`` -> the thread is every account's, red."""
    asker.root = f"persona_chat_{asker.agent}_bbbbbbbbbbbb"
    with closing(chat_store(asker.home)) as db:  # it continues a chat that is gone
        db.sessions.create(NewSession(session_id=asker.root, source="gui", model_config={"_branched_from": "gone"}))
    result = asker.send()

    assert (result["ok"], result["error_kind"]) == (False, "dispatch_queue_failed")
    assert "records no agent and no account" in result["error"]
    assert asker.sent_nothing()


@pytest.mark.parametrize("unread", ["store", "record"])
def test_a_thread_always_carries_its_askers_account_else_it_is_not_made(asker, unread):  # noqa: F811
    """MUTATION: drop ``unread`` from either answer of ``recall_reader``, or its check in ``send_request`` -> red."""
    if unread == "store":
        (asker.home / "state.db").write_bytes(b"no database" * 1000)
    else:
        with closing(chat_store(asker.home)) as db:
            db.sessions.patch_model_config(asker.root, {"client_scope": "unreadable"})
    result = asker.send(new_session=True)

    assert (result["ok"], result["error_kind"]) == (False, "dispatch_queue_failed")
    assert "could not be read just now" in result["error"] and "Try again in a moment" in result["error"]
    assert asker.sent_nothing()


def test_a_retired_agent_is_sent_nothing(asker):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore

    PersonaInstanceStore().retire("personainst_dev_agent_2", reason="test")
    assert asker.send("personainst_dev_agent_2")["ok"] is False
    assert asker.sent_nothing()


# -- cancel: waiting, running, finished, and the sender's own Stop -----------


def test_a_cancelled_request_never_runs_and_its_sender_is_told(asker):  # noqa: F811
    """MUTATION: answer without ``withdraw`` in ``on_owner.stop_request`` and it still waits in the target's chat, red."""
    result = asker.send()
    stopped = _dispatches(asker.root, cancel=result["dispatch_id"])

    assert (stopped["ok"], stopped["outcome"]) == (True, "cancelled")
    [request] = asker.requests()
    with closing(chat_store(request["home"])) as db:
        [row] = db.admissions.match(request_id=request["submission_id"])
    assert (row.status, row.outcome) == ("terminal", "cancelled")
    [told] = asker.hear()
    assert told["session_id"] == asker.root and "Status: cancelled" in told["text"]
    assert asker.notes() == []


def test_a_cancel_after_the_reply_keeps_the_reply_and_sends_nothing_more(asker):  # noqa: F811
    result = asker.send()
    [request] = asker.requests()
    asker.owner.take(request["session_id"], request["home"])
    asker.owner.end(request["session_id"], reply="done already")

    assert agent_chat_dispatch.request_cancel(result["dispatch_id"])["outcome"] == "already_finished"
    [told] = asker.hear()
    assert "done already" in told["text"] and "Status: completed" in told["text"]
    assert agent_chat_dispatch.request_cancel(result["dispatch_id"]) == {
        "dispatch_id": result["dispatch_id"], "outcome": "already_finished"}
    assert asker.hear() == [told]


def test_stop_cancels_only_the_stopped_turns_own_requests(asker):  # noqa: F811
    from agent_runtime.running_work import cancel_turn_dispatches

    with asker.in_a_turn():
        first = asker.send()["dispatch_id"]
    second = asker.send("qa")["dispatch_id"]

    stopped = cancel_turn_dispatches(asker.root, "dispatch:asked-me", reason="operator_stop")

    assert [(row["dispatch_id"], row["outcome"]) for row in stopped] == [(first, "cancelled")]
    asker.hear()
    assert [note["dispatch_id"] for note in asker.notes()] == [second]


def test_an_agent_sees_and_stops_its_own_requests_alone(asker, other):  # noqa: F811
    """MUTATION: drop the ``sender_root`` check in ``detached._cancel_own_dispatch`` and another's request is stopped, red;
    list every request in ``agent_chat_dispatches`` and another's is named, red."""
    mine, foreign = asker.send()["dispatch_id"], other.send("qa", "a private errand")["dispatch_id"]

    refused = _dispatches(asker.root, cancel=foreign)
    assert (refused["ok"], refused["error_kind"]) == (False, "dispatch_not_yours")
    assert {note["dispatch_id"] for note in asker.notes()} == {mine, foreign}  # stored under random ids, no order
    listed = _dispatches(asker.root)
    assert [row["dispatch_id"] for row in listed["dispatches"]] == [mine] and listed["running"] == 1
    assert foreign not in json.dumps(listed) and "errand" not in json.dumps(listed)
    nobody = _dispatches(None)  # no chat to ask for: nothing, not everything
    assert (nobody["count"], nobody["dispatches"]) == (0, [])


def test_dispatches_never_carries_the_whole_ask_and_a_finished_request_is_no_row(asker):  # noqa: F811
    """A status check must not cost the same context as the request itself; a finished request is its reply."""
    asker.send()
    [request] = asker.requests()
    asker.owner.take(request["session_id"], request["home"])
    asker.owner.end(request["session_id"])
    asker.hear()
    waiting = asker.send("qa", "y" * 3000)["dispatch_id"]

    [row] = _dispatches(asker.root, state="running")["dispatches"]
    assert (row["dispatch_id"], len(row["ask_excerpt"])) == (waiting, 200)
    assert _dispatches(asker.root, state="done")["dispatches"] == []


# -- admission: never accept a promise this lane cannot keep (SECURITY) ------


def test_a_send_whose_answer_could_land_nowhere_is_refused_before_anything_runs(asker):  # noqa: F811
    """Run-and-drop is the one outcome this lane must never have: no chat, or one no agent owns, sends nothing."""
    for root in (None, "persona_chat_personainst_someone_else_cccccccccccc"):
        result = json.loads(registry.dispatch("agent_chat_send", {"target": "dev", "message": "hi"}, session_id=root))
        assert (result["ok"], result["error_kind"]) == (False, "async_delivery_unavailable"), root
    assert asker.sent_nothing()


def test_an_owner_that_does_not_take_it_refuses_the_send_and_nothing_is_left_behind(asker):  # noqa: F811
    from hermes_cli.gateway_client import GatewayUnavailableError

    asker.owner.refuses = GatewayUnavailableError("no owner", state="absent")
    result = asker.send()

    assert (result["ok"], result["error_kind"]) == (False, "dispatch_queue_failed")
    assert "nothing was sent" in result["error"]
    assert asker.notes() == [] and asker.requests() == []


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

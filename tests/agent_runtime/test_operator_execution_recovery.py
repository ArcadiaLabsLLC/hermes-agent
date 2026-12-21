"""Exact Stop crosses clients without replacing the operator execution owner."""
from types import SimpleNamespace
import pytest

from agent.interrupt_scope import track_in_interrupt_scope
from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.chat_turn import read_chat_turn_receipt
from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.chat_turn import transition_mission_chat_turn
from agent_runtime.chat_turn import MissionChatTurnPersistOutcome
from agent_runtime.chat_turn import execution_status
from tests.agent_runtime.operator_lane_fixture import OperatorLane
from tests.agent_runtime.test_operator_conversation_attachment import call, fixture

SEND = "runtime.chat.message"


def _handler(target, key):
    """The turn handler's stop handle, which every real turn registers (RT-STOP-REACHES-EVERY-RUNNING-REPLY-
    THROUGH-ONE-SEAM): Stop reaches a reply through it, not through the serve's in-flight table."""

    from agent_runtime.chat_turn import turn_stop_handle

    return turn_stop_handle(SimpleNamespace(client_message_id=key, session_id=target["session_id"]))
STOP = "runtime.operator.conversation.stop"


@pytest.mark.parametrize("instance_pin", [True, False])
def test_resolved_console_send_stops_without_tools_and_keeps_admission_identity(
        tmp_path, monkeypatch, instance_pin):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    send = {**target, "turn_request_id": "resolved-send", "message": "Ordinary reply"}
    send.pop("session_id")  # The console's continue-this-thread wire shape.
    if not instance_pin:
        send.pop("persona_instance_id")
    stopped = []
    responses = []

    def dispatch(argv):
        persist_mission_chat_turn(session_id=target["session_id"],
            client_message_id="resolved-send", turn_id="resolved-send", state="executing",
            elements=[], metadata={"root_chat_session_id": target["session_id"],
                                  "persona_instance_id": target["persona_instance_id"]})
        agent = SimpleNamespace(hard_interrupt=lambda reason, **kw: stopped.append(reason))
        # The handler's own stop handle (chat_turn_setup._within_admitted_turn) — this fake stands in for it.
        # A live turn holds the chat-root lease for its whole run; this fake stands in for it.
        with persona_chat_root_lease(target["session_id"]), _handler(target, "resolved-send"), track_in_interrupt_scope(agent):
            response = lane.rpc(STOP, {**target, "turn_request_id": "resolved-send"})
            responses.append(response)
            if "result" not in response:
                return 1
            assert response["result"]["owner_observed"] is True
            assert stopped == ["Stopped by the user"]
            assert call("status", {**target, "turn_request_id": "resolved-send"})["result"]["outcome"] == "stop_requested"
            assert call("read", target)["result"]["executions"][0]["outcome"] == "stop_requested"
            persist_mission_chat_turn(session_id=target["session_id"],
                client_message_id="resolved-send", turn_id="resolved-send", state="interrupted",
                elements=[], metadata={"root_chat_session_id": target["session_id"],
                                      "persona_instance_id": target["persona_instance_id"]})
        return 130

    lane = OperatorLane(tmp_path / "home", dispatch)
    assert lane.rpc(SEND, send)["result"]["accepted"]
    original = read_chat_turn_receipt("resolved-send")
    lane.advance()
    assert "result" in responses[0], responses[0]
    assert read_chat_turn_receipt("resolved-send").exit_code == 130
    assert execution_status(target["session_id"], "resolved-send")["outcome"] == "stopped"
    assert call("status", {**target, "turn_request_id": "resolved-send"})["result"]["outcome"] == "stopped"
    receipt = read_chat_turn_receipt("resolved-send")
    assert receipt.session_scope == original.session_scope
    assert receipt.payload_fingerprint == original.payload_fingerprint
    assert lane.rpc(SEND, send)["result"]["idempotent_replay"]
    assert lane.jobs == []


@pytest.mark.parametrize("evidence, reason", [
    ("missing", "execution_scope_unresolved"),
    ("other-instance", "turn_request_conflict"),
    ("other-root", "turn_request_conflict"),
    ("explicit-other-root", "turn_request_conflict"),
])
def test_resolved_stop_requires_exact_journal_evidence(tmp_path, monkeypatch, evidence, reason):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    send = {**target, "turn_request_id": "guarded", "message": "Work"}
    send.pop("session_id")
    if evidence == "explicit-other-root":
        from contextlib import closing
        from persistence.conversation.sessions import NewSession
        from tests._downstream.state_db_scope import open_test_store

        send["session_id"] = "different-root"
        with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
            db.sessions.create(NewSession(session_id=send["session_id"], source="mission_chat"))
    lane = OperatorLane(tmp_path / "home", lambda _: pytest.fail("Refusal must not dispatch"))
    assert lane.rpc(SEND, send)["result"]["accepted"]
    if evidence != "missing":
        persist_mission_chat_turn(session_id=target["session_id"], client_message_id="guarded",
            turn_id="guarded", state="executing", elements=[], metadata={
                "root_chat_session_id": "different-root" if evidence == "other-root" else target["session_id"],
                "persona_instance_id": "different-instance" if evidence == "other-instance" else target["persona_instance_id"],
            })
    result = lane.rpc(STOP, {**target, "turn_request_id": "guarded"})
    assert result["error"]["data"]["reason"] == reason
    assert not read_chat_turn_receipt("guarded").stop_requested
    requested = call("read", {**target, "turn_request_id": "guarded"})
    assert requested["error"]["data"]["reason"] == reason
    assert call("status", {**target, "turn_request_id": "guarded"})["error"]["data"]["reason"] == reason


def test_missing_admission_never_claims_or_creates_a_stop(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    lane = OperatorLane(tmp_path / "home", lambda _: 0)
    result = lane.rpc(STOP, {**target, "turn_request_id": "never-admitted"})
    assert result["error"]["data"]["reason"] == "execution_not_admitted"
    assert read_chat_turn_receipt("never-admitted") is None


def test_status_is_read_only_and_does_not_load_transcripts_or_interrupt(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    monkeypatch.setattr("agent_runtime.chats.sessions.persona_chat_history.messages._safe_curated_messages",
                       lambda *a, **kw: pytest.fail("Status must not load transcript history"))
    lane = OperatorLane(tmp_path / "home", lambda _: 0)
    params = {**target, "turn_request_id": "observed", "message": "Work"}
    assert lane.rpc(SEND, params)["result"]["accepted"]
    original = read_chat_turn_receipt("observed")
    result = call("status", params)["result"]
    assert result["turn_request_id"] == "observed" and result["outcome"] == "unsettled"
    assert read_chat_turn_receipt("observed") == original
    assert call("status", {**params, "workspace_id": "other"})["error"]["data"]["reason"] == "workspace_changed"
    missing = call("status", {**params, "turn_request_id": "missing"})["result"]
    assert missing["admitted"] is False and missing["outcome"] == "unsettled"
    assert read_chat_turn_receipt("missing") is None


def test_queued_stop_lost_ack_repeated_stop_and_newer_turn_are_isolated(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    monkeypatch.setattr("agent_runtime.chats.sessions.persona_chat_history.messages._safe_curated_messages",
                       lambda *a, **kw: pytest.fail("Control must not load transcript history"))
    calls = []
    lane = OperatorLane(tmp_path / "home", lambda argv: calls.append(argv) or 0)
    old = {**target, "turn_request_id": "old", "message": "First"}
    assert lane.rpc(SEND, old)["result"]["accepted"]
    assert lane.rpc(SEND, {**old, "message": "Changed"})["error"]["data"]["reason"] == "turn_payload_conflict"
    assert lane.rpc(STOP, old)["result"]["outcome"] == "stop_requested"
    # Lose that acknowledgement and reconstruct against the same native receipt.
    assert execution_status(target["session_id"], "old")["outcome"] == "stop_requested"
    assert lane.rpc(STOP, old)["result"]["outcome"] == "stop_requested"
    lane.advance()
    assert calls == [] and read_chat_turn_receipt("old").exit_code == 130
    assert execution_status(target["session_id"], "old")["outcome"] == "stopped"
    new = {**target, "turn_request_id": "new", "message": "Second"}
    assert lane.rpc(SEND, new)["result"]["accepted"]
    assert lane.rpc(STOP, old)["result"]["outcome"] == "stopped"
    lane.advance()
    assert len(calls) == 1 and "new" in calls[0]
    assert read_chat_turn_receipt("new").exit_code == 0


def test_running_stop_uses_upstream_scope_and_completion_wins_late_stop(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    params = {**target, "turn_request_id": "running", "message": "Work"}
    interrupted = []

    def dispatch(argv):
        key = argv[argv.index("--client-message-id") + 1]
        persist_mission_chat_turn(session_id=target["session_id"], client_message_id=key,
                                 turn_id=key, elements=[], state="executing",
                                 metadata={"root_chat_session_id": target["session_id"]})
        agent = SimpleNamespace(interrupt=lambda reason: interrupted.append(reason))
        with persona_chat_root_lease(target["session_id"]), _handler(target, key), track_in_interrupt_scope(agent):
            wrong = lane.rpc(STOP, {**params, "workspace_id": "other"})
            assert wrong["error"]["data"]["reason"] == "workspace_changed"
            assert not interrupted
            assert lane.rpc(STOP, params)["result"]["outcome"] == "stop_requested"
            assert len(interrupted) == 1
            persist_mission_chat_turn(session_id=target["session_id"], client_message_id=key,
                                     turn_id=key, elements=[], state="projected")
            assert lane.rpc(STOP, params)["result"]["outcome"] == "finished"
            assert len(interrupted) == 1
        return 0

    lane = OperatorLane(tmp_path / "home", dispatch)
    assert lane.rpc(SEND, params)["result"]["accepted"]
    lane.advance()
    assert execution_status(target["session_id"], "running")["outcome"] == "finished"
    assert not lane.inflight


def test_restart_cannot_turn_uncertain_execution_into_confirmed_stop(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    params = {**target, "turn_request_id": "uncertain", "message": "Work"}
    original = OperatorLane(tmp_path / "home", lambda _: 0)
    assert original.rpc(SEND, params)["result"]["accepted"]
    assert transition_mission_chat_turn(session_id=target["session_id"], client_message_id="uncertain",
        turn_id="uncertain", elements=[], state="executing",
        metadata={"root_chat_session_id": target["session_id"]}) is MissionChatTurnPersistOutcome.PERSISTED
    restarted = OperatorLane(tmp_path / "home", lambda _: 0)
    with persona_chat_root_lease(target["session_id"]):  # a turn this lane does not own still runs
        result = restarted.rpc(STOP, params)["result"]
        assert result["outcome"] == "stop_requested" and result["owner_observed"] is False
        assert read_chat_turn_receipt("uncertain").stop_requested
        assert restarted.rpc(SEND, params)["result"]["idempotent_replay"]
        assert restarted.jobs == []
        assert execution_status(target["session_id"], "uncertain")["outcome"] == "stop_requested"


def test_admission_and_status_own_observation_guidance(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    lane = OperatorLane(tmp_path / "home", lambda _: 0)
    ack = lane.rpc(SEND, {**target, "turn_request_id": "observe", "message": "Work"})["result"]
    active = execution_status(target["session_id"], "observe")
    assert ack["next_check_after_ms"] == active["next_check_after_ms"] > 0
    assert ack["observation_budget_ms"] == active["observation_budget_ms"]
    assert ack["observation_expiry_action"] == active["observation_expiry_action"] == "detach"
    assert not active["stop_requested"]
    lane.advance()
    settled = execution_status(target["session_id"], "observe")
    assert settled["outcome"] == "finished"
    assert settled["next_check_after_ms"] is None


def test_busy_refusal_carries_retry_guidance_without_admission(monkeypatch):
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_admission
    rows = []
    monkeypatch.setattr(chat_admission, "publish_persona_chat_send_refused_event", lambda **kw: None)
    send = SimpleNamespace(args=SimpleNamespace(payload_sink=rows.append),
        session_id="chat", exc=SimpleNamespace(owner="other"),
        client_message_id="unsent", normalized_persona="persona", persona_instance_id="instance")
    assert chat_admission._busy_refused(send) == 2
    row = rows[0]
    assert row["error_kind"] == "chat_busy"
    assert row["retry_after_ms"] > 0
    assert row["client_message_id"] == "unsent"
    assert "accepted" not in row

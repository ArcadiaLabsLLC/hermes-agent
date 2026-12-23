"""The harness uses upstream's one steer buffer without promoting machine notices."""
from __future__ import annotations

from persistence.conversation.messages import TranscriptRead, TranscriptView
from persistence.conversation.sessions import NewSession

import threading
from types import SimpleNamespace

from agent.interrupt_control import InterruptControlMixin
from agent.agent_runtime_helpers import apply_pending_steer_to_tool_results
from agent.completion_notices.rendering import TimelineNotification
from agent_runtime.chats import project_native_message
from agent_runtime.upstream_doors import transcript_rows


class Agent(InterruptControlMixin):
    def __init__(self):
        self._pending_steer = None
        self._pending_steer_lock = threading.Lock()
        self._turn_user_intervened = False


def test_machine_notice_keeps_its_provenance_through_the_real_steer_drain():
    agent = Agent()
    agent.steer(TimelineNotification("Build finished: 0", "Build finished", "process_completed"))
    messages = [{"role": "tool", "content": "still working", "tool_call_id": "tool"}]
    apply_pending_steer_to_tool_results(agent, messages, 1)
    assert messages[-1]["display_kind"] == "process_completed"
    assert "OUT-OF-BAND USER MESSAGE" not in messages[-1]["content"]
    assert not agent._turn_user_intervened


def test_a_notice_and_a_user_steer_are_not_coalesced_into_user_authority():
    agent = Agent()
    agent.steer(TimelineNotification("Build finished: 0", "Build finished", "process_completed"))
    agent.steer("Please check the tests too")
    messages = [{"role": "tool", "content": "done"}]
    apply_pending_steer_to_tool_results(agent, messages, 1)
    assert len(messages) == 3
    assert messages[1]["display_kind"] == "process_completed"
    assert messages[2]["display_kind"] == "steer"
    assert "Build finished" not in messages[2]["content"]
    assert agent._turn_user_intervened


def test_native_steer_keeps_identity_and_parent_turn_position():
    agent = SimpleNamespace(_persona_chat_root_session_id="chat",
                            _persona_chat_client_message_id="prompt", _persona_chat_turn_id="prompt")
    row = {"role": "user", "content": "Check tests", "display_kind": "steer",
           "platform_message_id": "steer-1",
           "display_metadata": {"turn_id": "prompt", "turn_seq": 3}}
    project_native_message(agent, row, row["content"], 8)
    assert row["platform_message_id"] == "steer-1"
    assert row["display_metadata"] == {"turn_id": "prompt", "turn_seq": 3}


def test_requeue_keeps_arrival_order_and_notification_identity():
    from agent.agent_runtime_helpers import _requeue_pending_steer
    agent = Agent()
    agent.steer(TimelineNotification("done", "Done", "process_completed"))
    earlier = agent._drain_pending_steer()
    agent.steer("new user input")
    _requeue_pending_steer(agent, earlier)
    messages = [{"role": "tool", "content": "done"}]
    apply_pending_steer_to_tool_results(agent, messages, 1)
    assert [row.get("display_kind") for row in messages[1:]] == ["process_completed", "steer"]


def test_a_flushed_steer_and_notice_are_stored_apart(tmp_path):
    """MUTATION: drain the notice as the person's words (``steer`` hands on ``str(text) + ""``) and its row reads ``steer``."""
    from agent.session_persistence import SessionPersistenceMixin
    from tests._downstream.state_db_scope import open_test_store

    class NativeAgent(Agent, SessionPersistenceMixin):
        pass

    with open_test_store(tmp_path / "state.db") as db:
        db.sessions.create(NewSession(session_id="chat", source="test"))
        agent = NativeAgent()
        agent.session_id = "chat"
        # AIAgent init's own derivation: an agent handed a SessionDB writes through the handle it holds.
        agent._session_db = agent.persistence = db
        agent._session_db_created = True
        agent._last_flushed_db_idx = 0
        agent.steer(TimelineNotification("Build finished: 0", "Build finished", "process_completed"))
        agent.steer("Check tests")
        messages = [{"role": "user", "content": "Start"}, {"role": "tool", "content": "done"}]
        apply_pending_steer_to_tool_results(agent, messages, 1)
        messages.append({"role": "assistant", "content": "Finished"})
        assert agent._flush_messages_to_session_db(messages)
    with open_test_store(tmp_path / "state.db") as db:
        rows = transcript_rows(db, "chat", TranscriptRead(view=TranscriptView.DISPLAY))
    assert [(row["role"], row.get("display_kind")) for row in rows] == [
        ("user", None), ("tool", None), ("user", "process_completed"), ("user", "steer"), ("assistant", None)]
    assert "Build finished" in rows[2]["content"] and "Build finished" not in rows[3]["content"]

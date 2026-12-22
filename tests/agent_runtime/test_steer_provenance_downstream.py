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


def test_steer_stays_between_tools_and_reply_after_projection(isolate_agent_runtime_root):
    from tests._downstream.state_db_scope import message_repository
    from agent_runtime.upstream_doors import PendingSteer
    from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages
    from agent_runtime.chat_views.history_messages import _conversation_history_message
    from agent_runtime.chats.sessions.persona_chat_history.markers import _ordered_message_rows

    rows = [
        {"role": "user", "content": "Start", "platform_message_id": "prompt"},
        PendingSteer.from_text("Check tests", platform_id="steer-1",
                               metadata={"turn_id": "prompt", "turn_seq": 3}).rows()[0],
        {"role": "assistant", "content": "Done", "platform_message_id": "prompt:assistant:8"},
    ]
    db = SimpleNamespace(messages=message_repository(lambda _: rows))
    history, _, error = _safe_curated_messages(db, session_id="chat")
    assert error is None
    projected = [_conversation_history_message(row, channel_id="channel", index=index,
                 persona_id="profile_dev", persona_instance_id="dev") for index, row in enumerate(history)]
    projected.extend([{"id": "before", "turn_id": "prompt", "turn_seq": 2},
                      {"id": "after", "turn_id": "prompt", "turn_seq": 4}])
    ordered = _ordered_message_rows(projected)
    assert [row.get("client_message_id", row["id"]) for row in ordered] == [
        "prompt", "before", "steer-1", "after", "prompt:assistant:8"]
    steer = ordered[2]
    assert steer["display_text"] == "Check tests"
    assert steer["steered"] is True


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


def test_real_inbox_flush_and_reopen_keep_user_and_notice_separate(tmp_path, isolate_agent_runtime_root):
    from agent.session_persistence import SessionPersistenceMixin
    from agent_runtime.chat_turn import start_active_mission_chat_turn, submit_mission_chat_steer
    from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages
    from agent_runtime.chat_views.history_messages import _conversation_history_message
    from agent_runtime.chats.sessions.persona_chat_history.markers import _ordered_message_rows
    from tests._downstream.state_db_scope import open_test_store
    from agent_runtime.chat_turn import ChatProtocolV2Emitter

    class NativeAgent(Agent, SessionPersistenceMixin):
        pass

    with open_test_store(tmp_path / "state.db") as db:
        db.sessions.create(NewSession(session_id="chat", source="test"))
        agent = NativeAgent()
        agent.session_id = "chat"
        agent._session_db = db
        # AIAgent init's own derivation: an agent handed a SessionDB writes through the handle it holds.
        agent.persistence = db
        agent._session_db_created = True
        agent._last_flushed_db_idx = 0
        agent._persona_chat_root_session_id = "chat"
        agent._persona_chat_client_message_id = "prompt"
        agent._persona_chat_turn_id = "prompt"
        emitter = ChatProtocolV2Emitter(turn_id="prompt", client_message_id="prompt", emit_frames=False)
        handle = start_active_mission_chat_turn(runtime_root=tmp_path, session_id="chat", agent=agent,
                                               input_position=emitter.input_position)
        try:
            for client, text, notification in [("notice", "Build finished", True), ("steer", "Check tests", False)]:
                receipt = submit_mission_chat_steer(runtime_root=tmp_path, session_id="chat", message=text,
                                                    client_message_id=client, notification=notification)
                assert receipt["ok"]
                assert receipt["turn_id"] == "prompt"
        finally:
            handle.close()
        messages = [{"role": "user", "content": "Start"}, {"role": "tool", "content": "done"}]
        apply_pending_steer_to_tool_results(agent, messages, 1)
        messages.append({"role": "assistant", "content": "Finished"})
        assert agent._flush_messages_to_session_db(messages)
        history, _, error = _safe_curated_messages(db, session_id="chat")
        assert error is None
        by_id = {row.get("client_message_id"): row for row in history}
        assert by_id["notice"]["role"] == "system"
        assert by_id["steer"]["role"] == "operator"
        assert by_id["steer"]["text"] == "Check tests"
        assert by_id["steer"]["turn_id"] == "prompt"
        assert 0 < by_id["notice"]["turn_seq"] < by_id["steer"]["turn_seq"] < history[-1]["turn_seq"]
        canonical = [_conversation_history_message(row, channel_id="channel", index=index,
                     persona_id="profile_dev", persona_instance_id="dev") for index, row in enumerate(history)]
        ordered = _ordered_message_rows(canonical)
        assert [row.get("client_message_id") for row in ordered] == [
            row.get("client_message_id") for row in history]
        notice = next(row for row in ordered if row.get("client_message_id") == "notice")
        assert notice["role"] == "system"
        assert notice["turn_id"] == "prompt"
        assert notice["turn_seq"] == by_id["notice"]["turn_seq"]

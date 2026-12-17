"""History edits against actual scoped SQLite stores and the serve dispatcher."""

from agent_runtime.upstream_doors import conversation_messages, session_record_row, transcript_rows
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import ConversationRequest, NewMessage, TranscriptRead, TranscriptView
from contextlib import closing
import json

import pytest

from tests._downstream.state_db_scope import open_test_store
from agent_runtime.chats import history_controls
from agent_runtime.chats import HistoryControlError
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import persona_chat_root_lease
from tests.agent_runtime.test_operator_conversation_attachment import call, fixture


def setup(tmp_path, monkeypatch, action="branch", index=10):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        rows = transcript_rows(db, target["session_id"])
    preview = call("history.preview", {**target, "action": action, "row_id": rows[index]["id"]})
    assert "result" in preview, preview
    plan = preview["result"]
    request = {**target, "action": action, "row_id": plan["row_id"],
               "preview_token": plan["preview_token"], "operation_id": "history-operation-one"}
    return target, rows, plan, request


def test_branch_copies_exact_prefix_leaves_source_and_default_binding_and_replays(tmp_path, monkeypatch):
    target, before, plan, request = setup(tmp_path, monkeypatch)
    result = call("history.apply", request)
    assert "result" in result, result
    result = result["result"]
    child = result["result_session_id"]
    assert child != target["session_id"]
    assert result["draft"] == before[10]["content"]
    assert plan["earlier_turns"] == 5
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert transcript_rows(db, target["session_id"]) == before
        assert session_record_row(db, target["session_id"])["ended_at"] is None
        copied = transcript_rows(db, child)
        assert [(row["role"], row["content"]) for row in copied] == [(row["role"], row["content"]) for row in before[:10]]
        config = json.loads(session_record_row(db, child)["model_config"])
        assert config["_branched_from"] == target["session_id"]
        assert config["mission_chat_root_id"] == child
    assert PersonaInstanceStore().get(target["persona_instance_id"]).default_chat_session_id == target["session_id"]
    again = call("history.apply", request)["result"]
    assert again["result_session_id"] == child and again["replayed"]
    status = call("history.status", {**target, "operation_id": request["operation_id"]})["result"]
    assert status["state"] == "applied" and status["result"]["branch"]["session_id"] == child


@pytest.mark.parametrize("boundary", ["before_user_message", "after_reply"])
def test_repeated_sibling_branches_allocate_native_titles_and_replay(tmp_path, monkeypatch, boundary):
    target, before, _, _ = setup(tmp_path, monkeypatch)
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.sessions.set_title(target["session_id"], "Review_100%")
        source = session_record_row(db, target["session_id"])
    children = []
    for index in range(3):
        preview = call("history.preview", {
            **target, "action": "branch", "row_id": before[10]["id"], "boundary": boundary,
        })["result"]
        request = {**target, "action": "branch", "row_id": preview["row_id"],
                   "boundary": boundary, "preview_token": preview["preview_token"],
                   "operation_id": f"sibling-branch-operation-{index}"}
        response = call("history.apply", request)
        assert "result" in response, response
        child = response["result"]["result_session_id"]
        children.append(child)
        assert call("history.apply", request)["result"]["result_session_id"] == child
        status = call("history.status", {**target, "operation_id": request["operation_id"]})["result"]
        assert status["state"] == "applied"
        assert status["result"]["branch"]["session_id"] == child
    assert len(set(children)) == 3
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert [session_record_row(db, child)["title"] for child in children] == [
            "Review_100% · branch", "Review_100% · branch #2", "Review_100% · branch #3",
        ]
        assert session_record_row(db, target["session_id"]) == source
        assert transcript_rows(db, target["session_id"]) == before
        prefix = before[:12 if boundary == "after_reply" else 10]
        for child in children:
            assert [(r["role"], r["content"]) for r in transcript_rows(db, child)] == [
                (r["role"], r["content"]) for r in prefix]


def test_rewind_archives_instead_of_deleting_and_receipt_survives_restart(tmp_path, monkeypatch):
    target, before, _, request = setup(tmp_path, monkeypatch, "rewind")
    from agent_runtime.chats import persona_chat_native_revision
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        old_revision = persona_chat_native_revision(db, target["session_id"])
    result = call("history.apply", request)
    assert "result" in result, result
    assert result["result"]["draft"] == before[10]["content"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert len(transcript_rows(db, target["session_id"])) == 10
        assert len(transcript_rows(db, target["session_id"], TranscriptRead(view=TranscriptView.ALL))) == len(
            before
        )
        assert session_record_row(db, target["session_id"])["rewind_count"] == 1
        assert persona_chat_native_revision(db, target["session_id"]) != old_revision
    assert call("history.apply", request)["result"]["replayed"]
    altered = call("history.apply", {**request, "row_id": before[8]["id"]})
    assert altered["error"]["data"]["reason"] == "operation_payload_changed"


@pytest.mark.parametrize("action", ["branch", "rewind"])
def test_stale_preview_and_busy_root_never_mutate(tmp_path, monkeypatch, action):
    target, before, _, request = setup(tmp_path, monkeypatch, action)
    with persona_chat_root_lease(target["session_id"]):
        refused = call("history.apply", request)
        assert refused["error"]["data"]["reason"] == "conversation_busy"
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.append(target["session_id"], NewMessage(role="user", content="new work"))
    stale = call("history.apply", request)
    assert stale["error"]["data"]["reason"] == "history_changed"
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert len(transcript_rows(db, target["session_id"])) == len(before) + 1


def test_accepted_send_blocks_history_before_worker_has_started(tmp_path, monkeypatch):
    target, _, _, request = setup(tmp_path, monkeypatch, "rewind")
    sent = call("message", {**target, "message": "queued", "turn_request_id": "queued-turn"}, spawn=lambda *args: None)
    assert sent["result"]["accepted"]
    assert call("history.apply", request)["error"]["data"]["reason"] == "conversation_busy"


def test_native_branch_revision_pin_is_checked_inside_writer(tmp_path):
    with closing(open_test_store(db_path=tmp_path / "state.db")) as db:
        db.sessions.create(NewSession(session_id="source", source="mission_chat"))
        db.messages.append("source", NewMessage(role="user", content="original"))
        row = transcript_rows(db, "source")[0]
        revision = history_controls.branch_history_revision(db, "source")
        db.messages.append("source", NewMessage(role="assistant", content="late reply"))
        with pytest.raises(HistoryControlError, match="history_changed"):
            history_controls.branch_before_message(db, "source", row["id"], child_session_id="child",
                expected_history_digest=revision,
                operation_receipt=("receipt", "{}"), model_config={}, title="Branch")
        assert session_record_row(db, "child") is None
        assert db.state_meta.get("receipt") is None


def test_rewind_rehydrates_the_warm_actor_from_retained_native_history(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from agent_runtime.chats import PersonaChatRuntimeRegistry
    from agent_runtime.chats import persona_chat_native_revision

    target, before, _, request = setup(tmp_path, monkeypatch, "rewind")
    registry = PersonaChatRuntimeRegistry()
    session = target["session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        def acquire():
            return registry.acquire(root_session_id=session, active_session_id=session,
                signature="unchanged-settings", revision=persona_chat_native_revision(db, session),
                factory=lambda: SimpleNamespace(history=conversation_messages(db, session, ConversationRequest())))

        warm, _, _, _ = acquire()
        assert len(warm.agent.history) == len(before)
        assert "result" in call("history.apply", request)
        fresh, reused, reason, _ = acquire()
        assert not reused and reason == "disk_revision_changed"
        assert fresh.agent is not warm.agent
        assert [row["content"] for row in fresh.agent.history] == [row["content"] for row in before[:10]]
    registry.close()


def test_rewind_writer_race_is_a_definite_refusal_with_no_archival(tmp_path, monkeypatch):
    target, before, _, request = setup(tmp_path, monkeypatch, "rewind")
    from persistence.sqlite.conversation._store import rewind as rewind_store
    original = rewind_store.plan_user_turn_rewind
    def competing_write(holder, session_id, *args, **kwargs):
        plan = original(holder, session_id, *args, **kwargs)
        with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as other:
            other.messages.append(
                session_id, NewMessage(role="user", content="A concurrent writer")
            )  # between the plan and its write
        return plan
    monkeypatch.setattr(rewind_store, "plan_user_turn_rewind", competing_write)
    result = call("history.apply", request)
    assert result["error"]["data"]["reason"] == "history_changed"
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert len(transcript_rows(db, target["session_id"])) == len(before) + 1
        assert session_record_row(db, target["session_id"])["rewind_count"] == 0


def test_profile_switch_rejects_old_install_and_can_return_to_original(tmp_path, monkeypatch):
    a, _, _, request = setup(tmp_path, monkeypatch)
    fixture(tmp_path / "other", monkeypatch, "Other")
    assert call("history.apply", request)["error"]["data"]["reason"] == "installation_changed"
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "home" / "runtime"))
    assert call("history.apply", request)["result"]["session_id"] == a["session_id"]


def test_archived_marker_is_hidden_and_branch_keeps_inherited_trace(tmp_path, monkeypatch):
    from agent_runtime.chat_turn import persist_mission_chat_turn
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    root = target["session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.clear_transcript(root)
        db.messages.append(root, NewMessage(platform_message_id="first", role="user", content="first"))
        db.messages.append(root, NewMessage(platform_message_id="first", role="assistant", content="done"))
        db.messages.append(root, NewMessage(platform_message_id="second", role="user", content="second"))
    persist_mission_chat_turn(session_id=root, client_message_id="first", turn_id="first", state="completed",
        elements=[{"kind": "segment", "id": "first-thought", "turn_id": "first", "seq": 1,
                   "state": "done", "seg_type": "plan", "text": "Saved reasoning"}])
    persist_mission_chat_turn(session_id=root, client_message_id="second", turn_id="second", state="interrupted", elements=[])
    original = call("read", target)["result"]["messages"]
    assert any(row.get("kind") == "turn_interrupted" and row.get("client_message_id") == "second"
               for row in original), original
    plan = call("history.preview", {**target, "action": "branch", "client_message_id": "second"})
    assert "result" in plan, plan
    request = {**target, "action": "branch", "row_id": plan["result"]["row_id"],
               "preview_token": plan["result"]["preview_token"], "operation_id": "branch-with-trace-one"}
    branch = call("history.apply", request)
    assert "result" in branch, branch
    child = branch["result"]["result_session_id"]
    read = call("read", {**target, "session_id": child})["result"]
    assert any(row.get("turn_elements") for row in read["messages"])
    assert [row["retry_offer"]["reason"] for row in read["messages"] if "retry_offer" in row] == ["wrong_root"]
    assert [row["retry_offer"]["action"] for row in original if "retry_offer" in row] == ["redo_on_model", "retry"]
    rewind = call("history.preview", {**target, "action": "rewind", "client_message_id": "second"})["result"]
    result = call("history.apply", {**request, "action": "rewind", "preview_token": rewind["preview_token"],
                                    "operation_id": "rewind-with-marker-one"})
    assert "result" in result, result
    visible = call("read", target)["result"]["messages"]
    assert not any(row.get("client_message_id") == "second" for row in visible)
    after_source_rewind = call("read", {**target, "session_id": child})["result"]
    assert after_source_rewind["messages"] == read["messages"]


def test_compacted_or_attached_targets_are_explicit_refusals(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.clear_transcript(target["session_id"])
        row = db.messages.append(
            target["session_id"], NewMessage(role="user", content="Question\n[Operator attached image: image.png]")
        )
    refused = call("history.preview", {**target, "action": "rewind", "row_id": row})
    assert refused["error"]["data"]["reason"] == "prompt_attachments_not_restorable"
    # The native alternating-turn repair must never silently merge two prompts.
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        second = db.messages.append(target["session_id"], NewMessage(role="user", content="Second question"))
    refused = call("history.preview", {**target, "action": "rewind", "row_id": second})
    assert refused["error"]["data"]["reason"] == "target_requires_compaction_review"

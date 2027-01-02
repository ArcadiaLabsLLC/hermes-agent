"""Real RPC + SQLite + native Git snapshots, including interruption windows."""

from agent_runtime.upstream_doors import conversation_messages, transcript_rows
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import ConversationRequest, NewMessage
from contextlib import closing
import pytest
from tests._downstream.state_db_scope import open_test_store
from persistence_assembly import open_persistence, profile_scope
from agent.checkpoints.manager import CheckpointManager
from agent_runtime.workspace_checkpoints import TurnCheckpointRecorder
from tests.agent_runtime.chat_seed import fixture, call, stored_chat


def setup_turn(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore
    work = tmp_path / "work"
    AgentStore().save(AgentPersona(id="builder", display_name="Builder", role="builder", repo_scope=str(work)))
    work.mkdir()
    (work / "package.json").write_text("{}")
    (work / "one.txt").write_text("before one\n")
    (work / "two.txt").write_text("before two\n")
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.clear_transcript(target["session_id"])
        for turn in ("first", "second"):
            db.messages.append(
                target["session_id"], NewMessage(platform_message_id=turn, role="user", content=turn)
            )
            db.messages.append(
                target["session_id"],
                NewMessage(platform_message_id=turn, role="assistant", content="Done " + turn),
            )
    manager = CheckpointManager(enabled=True)
    manager.history_observer = TurnCheckpointRecorder(target["session_id"], "first", manager)
    assert manager.ensure_checkpoint(str(work))
    for name in ("one", "two"):
        path = work / (name + ".txt")
        path.write_text("after " + name + "\n")
        manager.record_agent_write(str(path))
    plan = call("undo.preview", {**target, "client_message_id": "first"})
    assert "result" in plan, plan
    request = {**target, "client_message_id": "first", "preview_token": plan["result"]["preview_token"],
               "mode": "both", "operation_id": "combined-undo-request"}
    return target, work, manager, plan["result"], request


def messages(tmp_path, target):
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        return transcript_rows(db, target["session_id"])


def test_checkpoint_contention_before_first_write_settles_without_a_send_fence(tmp_path, monkeypatch):
    from agent.checkpoints.manager import _resolve_checkpoint_base
    from agent.checkpoints.pruning import store_lock
    target, work, _manager, _, request = setup_turn(tmp_path, monkeypatch)
    original = CheckpointManager.restore_preview

    def contend(self, *args, **kwargs):
        with store_lock(_resolve_checkpoint_base()):
            return original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(CheckpointManager, "restore_preview", contend)
        result = call("undo.apply", request)
    assert result["result"]["state"] == "rolled_back", result
    assert result["result"]["reason"] == "checkpoint_store_busy"
    assert call("history.pending", target)["result"]["pending"] is None
    assert len(messages(tmp_path, target)) == 4
    assert (work / "one.txt").read_text() == "after one\n"
    assert call("undo.apply", request)["result"]["state"] == "rolled_back"
    assert call("undo.apply", {**request, "operation_id": "retry-after-busy-lock"})["result"]["state"] == "completed"


@pytest.mark.parametrize("mode, retained, content", [("both", 0, "before one\n"), ("chat", 0, "after one\n"), ("files", 4, "before one\n")])
def test_reviewed_scope_applies_once_with_durable_receipt(tmp_path, monkeypatch, mode, retained, content):
    target, work, _manager, plan, request = setup_turn(tmp_path, monkeypatch)
    assert {row["path"] for row in plan["files"]} == {"one.txt", "two.txt"}
    result = call("undo.apply", {**request, "mode": mode})
    assert "result" in result, result
    assert result["result"]["state"] == "completed", result
    assert len(messages(tmp_path, target)) == retained
    assert (work / "one.txt").read_text() == content
    assert call("undo.apply", {**request, "mode": mode})["result"]["state"] == "completed"
    assert call("history.pending", target)["result"]["pending"] is None


def test_branch_here_includes_selected_reply_and_links_origin(tmp_path, monkeypatch):
    target, _work, _manager, _, _ = setup_turn(tmp_path, monkeypatch)
    params = {**target, "action": "branch", "boundary": "after_reply", "client_message_id": "first"}
    preview = call("history.preview", params)["result"]
    result = call("history.apply", {**params, "preview_token": preview["preview_token"], "operation_id": "branch-after-reply"})
    assert "result" in result, result
    child = result["result"]["result_session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert [row["content"] for row in transcript_rows(db, child)] == ["first", "Done first"]
    assert len(messages(tmp_path, target)) == 4
    assert call("history.origin", {**target, "session_id": child})["result"]["origin"]["session_id"] == target["session_id"]
    inherited = call("turn.changes", {**target, "session_id": child, "client_message_id": "first"})
    assert {row["path"] for row in inherited["result"]["files"]} == {"one.txt", "two.txt"}
    # The branch works in a folder of its own: the files stand where they were changed, and are not put back from here.
    (own := tmp_path / "branch").mkdir()
    with monkeypatch.context() as patch:
        patch.setattr("agent_runtime.chat_turn.folder_a_chat_works_in", lambda *_about: str(own))
        elsewhere = call("turn.changes", {**target, "session_id": child, "client_message_id": "first"})["result"]
    assert elsewhere["files"] == inherited["result"]["files"] and elsewhere["workspace_path"] == str(_work)
    assert elsewhere["checkpoint"] is None and not elsewhere["other_workspaces"]
    # Rewinding the source does not erase the child's copied prefix or attribution.
    source_undo = call("undo.preview", {**target, "client_message_id": "first"})["result"]
    assert call("undo.apply", {**target, "client_message_id": "first", "mode": "chat",
        "preview_token": source_undo["preview_token"], "operation_id": "source-after-branch"})["result"]["state"] == "completed"
    assert call("turn.changes", {**target, "session_id": child, "client_message_id": "first"})["result"]["files"] == inherited["result"]["files"]


def test_rotated_reply_keeps_its_turn_file_attribution(tmp_path, monkeypatch):
    target, _, _, _, _ = setup_turn(tmp_path, monkeypatch)
    root = target["session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        original = transcript_rows(db, root)
        db.sessions.end(root, "compression")
        db.sessions.create(NewSession(session_id="rotated", source="mission_chat", parent_session_id=root))
        with closing(open_persistence(profile_scope(home=tmp_path / "home"))) as store:
            store.sessions.update_cwd("rotated", str(tmp_path / "work"))
        # The carried rows have the originals' bodies and timestamps but
        # the user copies have lost their platform ids, as in Neko's DB.
        for row in original:
            turn = row["platform_message_id"]
            reply_id = turn + ":assistant:7" if row["role"] == "assistant" else None
            db.messages.append(
                "rotated",
                NewMessage(
                    timestamp=row["timestamp"],
                    platform_message_id=reply_id,
                    role=row["role"],
                    content=row["content"],
                ),
            )

    def changes(turn):
        return call("turn.changes", {**target, "client_message_id": turn})
    assert {row["path"] for row in changes("first")["result"]["files"]} == {"one.txt", "two.txt"}
    assert changes("second")["result"]["files"] == []
    assert changes("unknown")["result"]["files"] == []


def test_a_stopped_reply_shows_its_files(tmp_path, monkeypatch):
    """However its turn ended, to the account whose chat it is and to no other. "Branch here" still asks for an ended
    reply. MUTATION: leave the owner check out of ``_sources`` and the last account reads the files of the chat
    this one was branched from."""
    target, _, _, _, _ = setup_turn(tmp_path, monkeypatch)
    mine, other = "a" * 64, "b" * 64
    cut_off = {"content": "", "tool_calls": [{"id": "c", "type": "function", "function": {"name": "t", "arguments": "{}"}}]}
    for ending in (None, cut_off):  # stopped before a word, and in the middle of its work
        with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
            db.sessions.patch_model_config(target["session_id"], {"client_scope": mine})
            db.messages.clear_transcript(target["session_id"])
            for row in ({"role": "user", "content": "first"}, {"role": "assistant", **ending} if ending else None):
                if row:
                    db.messages.append(target["session_id"], NewMessage.from_live({"platform_message_id": "first", **row}))
        asked = {**target, "client_message_id": "first", "client_scope": mine}
        read = call("turn.changes", asked)
        assert {row["path"] for row in read["result"]["files"]} == {"one.txt", "two.txt"}
        branch = call("history.preview", {**asked, "action": "branch", "boundary": "after_reply"})
        assert branch["error"]["data"]["reason"] == "reply_not_complete"
        assert "conversation_owner_changed" in str(call("turn.changes", {**asked, "client_scope": other})["error"])
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        child = stored_chat(db, target["session_id"].replace("123456abcdef", "abcdef123456"), "builder", client_scope=other,
                            history_source_session=target["session_id"])
    taken = {**asked, "session_id": child, "client_scope": other}
    assert "conversation_owner_changed" in str(call("turn.changes", taken)["error"])


@pytest.mark.parametrize("prompts, ending, reason", [
    (["foreign"], {}, "target_unavailable"),
    ([None, None], {}, "target_unavailable"),
    ([None], {"finish_reason": "tool_calls"}, "reply_not_complete"),
])
def test_reply_boundary_refusals(tmp_path, monkeypatch, prompts, ending, reason):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        for number, prompt in enumerate(prompts):
            db.messages.append(
                target["session_id"], NewMessage(platform_message_id=prompt, role="user", content="same words")
            )
            db.messages.append(target['session_id'], NewMessage.from_live(dict(platform_message_id=f'requested:assistant:{number}', **ending, role='assistant', content='part')))
    result = call("history.preview", {**target, "client_message_id": "requested", "action": "branch",
                                      "boundary": "after_reply"})
    assert result["error"]["data"]["reason"] == reason


def test_a_reply_to_a_helpers_result_is_a_turn_of_its_own(tmp_path, monkeypatch):
    """Its boundary, and that of the person's own reply before it, whatever came of a report that was not answered."""
    from agent_runtime.chat_undo.operator_history import displayed_reply_boundary

    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    # Behind a new chat's first answer a messaging app's owner writes what the chat runs on: no part of the turn.
    said = [("mine", "user", None), ("mine", "assistant", None), ("mine", "session_meta", None), ("ended", "user", "process_complete"),
            ("helper", "user", "async_delegation_complete"), ("helper", "assistant", None),
            ("next", "user", None), ("next", "tools", None), ("during", "user", "internal_notification"),
            ("next", "assistant", None)]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.clear_transcript(target["session_id"])
        for turn, role, kind in said:
            tools = role == "tools"
            db.messages.append(target["session_id"], NewMessage.from_live(dict(
                role="assistant" if tools else role, content=f"{turn} {role}", platform_message_id=turn,
                **({"display_kind": kind} if kind else {}),
                **({"tool_calls": [{"id": "c", "type": "function", "function": {"name": "t", "arguments": "{}"}}]}
                   if tools else {}))))
        ends = {row["_row_id"]: row["content"] for row in conversation_messages(
            db, target["session_id"], ConversationRequest(include_row_ids=True))}
        for turn in ("mine", "helper", "next"):
            found = displayed_reply_boundary(db, target["session_id"], client_message_id=turn)
            assert ends[found["boundary_row_id"]] == f"{turn} assistant"


def test_partial_restore_survives_status_and_can_rollback(tmp_path, monkeypatch):
    import agent.checkpoints.manager as checkpoints
    target, work, _manager, _, request = setup_turn(tmp_path, monkeypatch)
    original = checkpoints.CheckpointManager._checkout_restore_paths
    def fail_one(self, working_dir, commit, paths, **kwargs):
        if paths == ["two.txt"]:
            return False, "", "simulated sharing violation"
        return original(self, working_dir, commit, paths, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(checkpoints.CheckpointManager, "_checkout_restore_paths", fail_one)
        partial = call("undo.apply", request)["result"]
    assert partial["state"] == "partial", partial
    assert partial["files"]["restored_files"] == ["one.txt"]
    assert len(messages(tmp_path, target)) == 4
    discovered = call("history.pending", target)["result"]["pending"]
    assert discovered["operation_id"] == request["operation_id"]
    partial = call("undo.status", request)["result"]["result"]
    recovered = call("undo.recover", {**target, "operation_id": request["operation_id"],
        "direction": "rollback", "recovery_revision": partial["recovery_revision"]})
    assert recovered["result"]["state"] == "rolled_back", recovered
    assert (work / "one.txt").read_text() == "after one\n"
    stale_finish = call("undo.recover", {**target, "operation_id": request["operation_id"],
        "direction": "finish", "recovery_revision": partial["recovery_revision"]})
    assert stale_finish["result"]["state"] == "rolled_back"
    assert len(messages(tmp_path, target)) == 4


def test_crash_after_files_before_coordinator_receipt_is_recoverable(tmp_path, monkeypatch):
    from agent_runtime.chat_undo import operator_undo as undo
    target, work, _, _, request = setup_turn(tmp_path, monkeypatch)
    save = undo._save
    def crash_after_files(db, params, record):
        if record.get("files"):
            raise OSError("simulated process death")
        save(db, params, record)
    with monkeypatch.context() as patch:
        patch.setattr(undo, "_save", crash_after_files)
        lost = call("undo.apply", request)
    assert lost["error"]["data"]["reason"] == "handler_failed"  # -32000: the launcher reads it as outcome unknown
    assert (work / "one.txt").read_text() == "before one\n"
    assert len(messages(tmp_path, target)) == 4
    current = call("undo.status", request)["result"]["result"]
    result = call("undo.recover", {**target, "operation_id": request["operation_id"],
        "direction": "finish", "recovery_revision": current["recovery_revision"]})
    assert result["result"]["state"] == "completed", result
    assert messages(tmp_path, target) == []


def test_other_chat_write_is_not_eligible_for_this_turn_undo(tmp_path, monkeypatch):
    target, work, manager, _, _ = setup_turn(tmp_path, monkeypatch)
    manager.history_observer = None
    (work / "one.txt").write_text("another chat wrote this")
    manager.record_agent_write(str(work / "one.txt"))
    preview = call("undo.preview", {**target, "client_message_id": "first"})["result"]
    files = {row["path"]: row for row in preview["files"]}
    assert not files["one.txt"]["eligible"]
    assert files["two.txt"]["eligible"]


def test_cancel_unapplied_tombstone_refuses_a_delayed_request(tmp_path, monkeypatch):
    target, _, _, _, request = setup_turn(tmp_path, monkeypatch)
    cancelled = call("history.cancel_unapplied", {**target, "action": "undo", "operation_id": request["operation_id"]})
    assert cancelled["result"]["cancelled"], cancelled
    refused = call("undo.apply", request)
    assert refused["error"]["data"]["reason"] == "operation_cancelled"
    assert len(messages(tmp_path, target)) == 4

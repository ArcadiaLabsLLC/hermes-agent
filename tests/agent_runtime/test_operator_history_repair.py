"""Regression checks for review findings: guards, admission and crash evidence."""

from agent_runtime.upstream_doors import session_record_row, transcript_rows
from contextlib import closing
import pytest
from tests._downstream.state_db_scope import open_test_store
from agent_runtime.chat_undo import history_controls
from persistence.sqlite._state.errors import (
    SessionActiveWriteGuardError, SessionCompressionInProgressError, SessionTurnLeaseLostError,
)
from tests.agent_runtime.test_operator_history_controls import setup
from tests.agent_runtime.chat_seed import call


@pytest.mark.parametrize("action", ["branch", "rewind"])
@pytest.mark.parametrize("error", [SessionActiveWriteGuardError, SessionTurnLeaseLostError, SessionCompressionInProgressError])
def test_native_write_guards_are_definite_refusals(tmp_path, monkeypatch, action, error):
    target, before, _, request = setup(tmp_path, monkeypatch, action)
    method = "branch_before_message" if action == "branch" else "rewind_user_turn"
    def refuse(*a, **kw):
        raise error("active writer")
    monkeypatch.setattr(history_controls, method, refuse)
    result = call("history.apply", request)
    assert result["error"]["code"] == 4090
    assert result["error"]["data"]["reason"] == "conversation_busy"
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert transcript_rows(db, target["session_id"]) == before


def test_in_place_rewind_writer_race_has_no_alternation_or_missing_row_escape(tmp_path, monkeypatch):
    target, before, _, request = setup(tmp_path, monkeypatch, "rewind")
    from persistence.sqlite.conversation._store import rewind as rewind_store
    original = rewind_store.plan_user_turn_rewind
    def changed_content(holder, session_id, *a, **kw):
        plan = original(holder, session_id, *a, **kw)
        # Same count, roles and target ID. Only the revision pin can reject it.
        holder._execute_write(lambda conn: conn.execute(
            "UPDATE messages SET content = ? WHERE id = ?", ("edited concurrently", before[2]["id"])))
        return plan
    monkeypatch.setattr(rewind_store, "plan_user_turn_rewind", changed_content)
    result = call("history.apply", request)
    assert result["error"]["data"]["reason"] == "history_changed", result
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert len(transcript_rows(db, target["session_id"])) == len(before)
        assert session_record_row(db, target["session_id"])["rewind_count"] == 0


def test_fence_before_command_crash_is_provably_empty(tmp_path, monkeypatch):
    from agent_runtime.chat_undo import fence_history_operation, pending_history_operation
    target, _, _, _ = setup(tmp_path, monkeypatch)
    fence_history_operation(target["session_id"], "crash-before-command", action="undo")
    result = call("history.pending", target)
    assert result["result"]["pending"] is None, result
    assert pending_history_operation(target["session_id"]) is None

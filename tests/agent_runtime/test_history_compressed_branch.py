"""A compaction carrier is refused; a compressed lineage branches whole (branch-across-compressed-ancestry)."""

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage
from contextlib import closing

import pytest

from agent_runtime.chats import resume_tip
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import call, fixture
from tests.persistence_sqlite.conversation_store.test_composite_carrier_rewind import _carrier


@pytest.mark.parametrize("compressed", [False, True])
@pytest.mark.parametrize("carrier", [False, True])
def test_branch_preview_offers_compressed_lineage_and_refuses_compaction_carriers(tmp_path, monkeypatch, compressed, carrier):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    root = target["session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.clear_transcript(root)
        tip = root
        if compressed:
            db.messages.append(root, NewMessage(role="user", content="earlier work"))
            db.messages.append(root, NewMessage(role="assistant", content="earlier answer"))
            db.sessions.end(root, "compression")
            tip = "compressed-child"
            db.sessions.create(
                NewSession(session_id=tip, source="agent_runtime_persona_chat", parent_session_id=root)
            )
        prompt = _carrier("Continue the review") if carrier else "Continue the review"
        row_id = db.messages.append(tip, NewMessage(role="user", content=prompt))
        db.messages.append(tip, NewMessage(role="assistant", content="Review complete"))
        before = transcript_rows(db, tip)
        assert resume_tip(db, root) == tip
    reply = call("history.preview", {**target, "action": "branch", "row_id": row_id})
    if carrier:
        assert reply["error"]["data"]["reason"] == "target_requires_compaction_review"
    else:
        assert "result" in reply, reply
        assert reply["result"]["draft"] == "Continue the review"
        assert reply["result"]["earlier_turns"] == (1 if compressed else 0)
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert transcript_rows(db, tip) == before


def test_branch_apply_on_a_compressed_chat_copies_the_ancestor_turns(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    root = target["session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.clear_transcript(root)
        db.messages.append(root, NewMessage(role="user", content="earlier work"))
        db.messages.append(root, NewMessage(role="assistant", content="earlier answer"))
        db.sessions.end(root, "compression")
        db.sessions.create(
            NewSession(session_id="compressed-child", source="agent_runtime_persona_chat", parent_session_id=root)
        )
        row_id = db.messages.append("compressed-child", NewMessage(role="user", content="Continue the review"))
        db.messages.append("compressed-child", NewMessage(role="assistant", content="Review complete"))
        before = {sid: transcript_rows(db, sid) for sid in (root, "compressed-child")}
    plan = call("history.preview", {**target, "action": "branch", "row_id": row_id})["result"]
    applied = call("history.apply", {**target, "action": "branch", "row_id": plan["row_id"],
                                     "preview_token": plan["preview_token"], "operation_id": "compressed-branch-one"})
    assert "result" in applied, applied
    child = applied["result"]["result_session_id"]
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert [(m["role"], m["content"]) for m in transcript_rows(db, child)] == [
            ("user", "earlier work"), ("assistant", "earlier answer")]
        assert {sid: transcript_rows(db, sid) for sid in before} == before
        assert resume_tip(db, root) == "compressed-child"

"""A retried turn's lineage on the transcript rows (D2.04 S2).

``retry_of`` is stored ONCE, on the retry's own journal record; the interrupted
turn's record is terminal and is never written again. ``retried_as`` on the old
turn's marker row is therefore a LOOKUP over the session's records, done where
the projection already holds them all. Plan
``docs/agent-runtime-harness/planned/design-sweep-d2-2026-10-10.md`` § D2.04.
"""

from __future__ import annotations

from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.chat_turn import mission_chat_turn_record
from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.chat_views.history_messages import _conversation_history_message
from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages as _safe_recent_messages
from tests.agent_runtime.test_persona_chat_history_curation import FakeSessionDB

SESSION = "s-retry"


def _seed_turn(cmid: str, state: str, **metadata) -> None:
    persist_mission_chat_turn(
        session_id=SESSION,
        client_message_id=cmid,
        turn_id=cmid,
        elements=[],
        state=state,
        metadata={"root_chat_session_id": SESSION, **metadata},
    )


def _operator(cmid: str, text: str) -> dict:
    return {"id": f"op-{cmid}", "role": "user", "content": text, "platform_message_id": cmid}


def _reply(cmid: str, text: str) -> dict:
    return {"id": f"agent-{cmid}", "role": "assistant", "content": text, "platform_message_id": cmid}


def _rows(messages):
    rows, status, _unread = _safe_recent_messages(FakeSessionDB(messages), session_id=SESSION)
    assert status == "safe"
    return rows


def test_the_interrupted_marker_names_its_retry_and_the_retry_names_its_origin(
    isolate_agent_runtime_root,
):
    _seed_turn("cm-orig", "interrupted")
    _seed_turn("cm-retry", "projected", retry_of="cm-orig")

    rows = _rows([
        _operator("cm-orig", "do the thing"),
        _operator("cm-retry", "do the thing"),
        _reply("cm-retry", "done"),
    ])

    marker = next(row for row in rows if row.get("kind") == "turn_interrupted")
    assert marker["client_message_id"] == "cm-orig"
    assert marker["retried_as"] == "cm-retry"
    retry_operator = next(
        row for row in rows if row["role"] == "operator" and row["client_message_id"] == "cm-retry"
    )
    assert retry_operator["retry_of"] == "cm-orig"
    original_operator = next(
        row for row in rows if row["role"] == "operator" and row["client_message_id"] == "cm-orig"
    )
    assert "retry_of" not in original_operator
    # The old record is never written: lineage is read, not stamped back.
    assert "retried_as" not in mission_chat_turn_record(session_id=SESSION, client_message_id="cm-orig")


def test_a_retry_of_a_retry_chains_and_the_newest_retry_wins(isolate_agent_runtime_root):
    _seed_turn("cm-1", "interrupted")
    _seed_turn("cm-2", "interrupted", retry_of="cm-1")
    _seed_turn("cm-3", "projected", retry_of="cm-2")

    rows = _rows([
        _operator("cm-1", "go"),
        _operator("cm-2", "go"),
        _operator("cm-3", "go"),
        _reply("cm-3", "went"),
    ])

    markers = {row["client_message_id"]: row for row in rows if row.get("settled_state")}
    assert markers["cm-1"]["retried_as"] == "cm-2"
    assert markers["cm-2"]["retried_as"] == "cm-3"
    assert markers["cm-2"].get("retry_of") is None  # a marker names its successor only


def test_a_marker_nobody_retried_carries_no_retried_as(isolate_agent_runtime_root):
    _seed_turn("cm-alone", "budget_exhausted")
    rows = _rows([_operator("cm-alone", "think hard")])
    marker = next(row for row in rows if row.get("settled_state") == "budget_exhausted")
    assert "retried_as" not in marker


def test_the_operator_conversation_projection_carries_both_keys():
    def project(row):
        return _conversation_history_message(
            row, channel_id="chan-1", index=0, persona_id="neko",
            persona_instance_id="personainst_neko", display_names={},
        )

    marker = project({
        "id": "s:turn-interrupted:cm-orig", "role": "system", "kind": "turn_interrupted",
        "text": "Agent turn interrupted before a reply was recorded.",
        "timestamp": "2026-10-10T10:00:00+00:00", "redaction_status": "safe",
        "client_message_id": "cm-orig", "turn_id": "cm-orig", "settled_state": "interrupted",
        "retried_as": "cm-retry",
    })
    assert marker is not None and marker["retried_as"] == "cm-retry"
    operator = project({
        "id": "op-cm-retry", "role": "operator", "text": "do the thing",
        "timestamp": "2026-10-10T10:01:00+00:00", "redaction_status": "safe",
        "client_message_id": "cm-retry", "retry_of": "cm-orig",
    })
    assert operator is not None and operator["retry_of"] == "cm-orig"


def _page(rows, **options):
    from agent_runtime.chats import persona_chat_session_messages
    return persona_chat_session_messages(session_id=SESSION, session_db=FakeSessionDB(rows), **options)


def test_a_successor_beyond_the_page_prevents_another_retry(isolate_agent_runtime_root):
    _seed_turn("old", "provider_refused")
    rows = [_operator("old", "go")]
    before = _page(rows)
    assert before["messages"][-1]["retry_offer"] == {"action": "retry", "reason": None, "retry_of": "old"}
    _seed_turn("new", "projected", retry_of="old")
    rows.extend([_operator("new", "go"), _reply("new:assistant:1", "finished")])
    latest = _page(rows, limit=2)
    assert "retry_offer" not in latest["messages"][0]
    assert latest["messages"][-1]["retry_offer"] == {"action": "redo_on_model", "reason": None, "retry_of": "new"}
    older = _page(rows, before=latest["next_before"])
    assert older["messages"][-1]["retry_offer"] == {"action": "none", "retry_of": None, "reason": "superseded"}
    assert older["read_revision"] > latest["read_revision"] > before["read_revision"]
    assert "retry_offer" not in mission_chat_turn_record(session_id=SESSION, client_message_id="old")


def test_failed_redo_restores_the_original_but_a_running_one_does_not(isolate_agent_runtime_root):
    _seed_turn("older", "projected")
    _seed_turn("latest", "projected")
    _seed_turn("bad", "interrupted", retry_of="latest", turn_model="other")
    rows = [_reply("older", "old"), _reply("latest", "good")]
    def offers():
        return {row["client_message_id"]: row["retry_offer"] for row in _page(rows)["messages"]}
    assert offers()["older"]["reason"] == "not_latest"
    assert offers()["latest"]["action"] == "redo_on_model"
    _seed_turn("lost", "executing", retry_of="latest", turn_model="other")
    with persona_chat_root_lease(SESSION):  # as the running turn holds it
        assert offers()["latest"]["reason"] == "in_flight"


def test_no_positive_action_without_evidence_or_media(isolate_agent_runtime_root):
    _seed_turn("media", "budget_exhausted", pending_user_files=["not-stored.txt"])
    _seed_turn("busy", "executing")
    rows = [_operator("busy", "wait"), _reply("absent", "orphan")]
    with persona_chat_root_lease(SESSION):  # a live turn holds the root lease for its whole run
        page = _page(rows)
    reasons = {r["client_message_id"]: r["retry_offer"]["reason"] for r in page["messages"]}
    assert reasons == {"media": "attachment_missing", "absent": "evidence_missing", "busy": "in_flight"}


def test_successful_redo_supersedes_its_origin(isolate_agent_runtime_root):
    _seed_turn("first", "projected")
    _seed_turn("redo", "projected", retry_of="first", turn_model="another")
    rows = [_reply("first", "old"), _reply("redo", "new")]
    assert [row["retry_offer"]["reason"] for row in _page(rows)["messages"]] == ["superseded", None]

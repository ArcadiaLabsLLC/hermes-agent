"""A delivered result must not read as something the operator typed.

A dispatch delivery is forged into the SENDER's own chat session as a
``role="user"`` row. At rest that is byte-identical to a message the operator
wrote, so without a marker every consumer attributes the harness's work to the
human — the exact defect the relay lane already paid for once, one lane over.

These tests pin the whole chain end to end, because the two halves being
individually correct is precisely what the relay sender-attribution regression
proved is not enough: marker in, marker out, typed kind, typed facts.
"""

from __future__ import annotations

from agent_runtime.running_work.dispatch import relay_policy as dispatch_delivery
from agent_runtime.chat_views.history_messages import _conversation_history_message
from agent_runtime.chats import (
    PERSONA_HARNESS_DELIVERY_KIND,
    PERSONA_RELAYED_MESSAGE_KIND,
)
from agent_runtime.running_work import (
    build_harness_delivery_marker,
    build_relay_sender_marker,
    parse_harness_delivery_marker,
    parse_relay_sender_marker,
)
from tests._downstream.split_package_source import patch_where_bound


# ---------------------------------------------------------------------------
# the marker — one build/parse authority
# ---------------------------------------------------------------------------


def test_a_delivery_marker_round_trips_every_fact():
    marker = build_harness_delivery_marker("dispatch-abc123", True, "error")

    origin = parse_harness_delivery_marker(marker)

    assert origin is not None
    assert origin.dispatch_id == "dispatch-abc123"
    assert origin.notify_operator is True
    assert origin.state == "error"


def test_a_marker_with_no_state_segment_never_claims_success():
    """Every row a pre-outcome build wrote. `unknown` is the only honest read."""

    origin = parse_harness_delivery_marker("harness_delivery:dispatch-abc123:1")

    assert origin.state == "unknown"


def test_requested_by_carries_the_outcome_too():
    origin = dispatch_delivery.parse_delivery_requested_by(
        dispatch_delivery.delivery_requested_by(
            "dispatch-abc123", notify_operator=False, state="error"
        )
    )

    assert origin.state == "error"
    assert origin.notify_operator is False


def test_a_bare_provenance_reports_an_unknown_outcome():
    assert (
        dispatch_delivery.parse_delivery_requested_by("harness-delivery").state
        == "unknown"
    )


def test_an_unflagged_delivery_is_still_a_delivery():
    """The kind is load-bearing on its own; the flag only gates notification."""

    origin = parse_harness_delivery_marker(
        build_harness_delivery_marker("dispatch-abc123", False)
    )

    assert origin is not None
    assert origin.notify_operator is False


def test_a_corrupt_flag_is_read_as_not_flagged():
    """Notifying on an unreadable marker would manufacture operator interrupts."""

    assert parse_harness_delivery_marker("harness_delivery:d1:").notify_operator is False
    assert parse_harness_delivery_marker("harness_delivery:d1").notify_operator is False
    assert parse_harness_delivery_marker("harness_delivery:d1:yes").notify_operator is False


def test_the_two_marker_vocabularies_never_answer_for_each_other():
    """A delivery is not a relay: no agent sent it and none may be named."""

    delivery = build_harness_delivery_marker("dispatch-abc123", True)
    relay = build_relay_sender_marker("dev", "personainst_dev")

    assert parse_relay_sender_marker(delivery) is None
    assert parse_harness_delivery_marker(relay) is None
    # And neither claims an ordinary finish_reason.
    for value in (None, "", "stop", "pre_trace_ack", 17):
        assert parse_harness_delivery_marker(value) is None


# ---------------------------------------------------------------------------
# requested_by provenance — the road from the forge to the handler
# ---------------------------------------------------------------------------


def test_requested_by_carries_the_dispatch_identity_to_the_handler():
    value = dispatch_delivery.delivery_requested_by("dispatch-abc123", notify_operator=True)

    assert value.startswith(dispatch_delivery.DELIVERY_REQUESTED_BY)
    origin = dispatch_delivery.parse_delivery_requested_by(value)
    assert origin.dispatch_id == "dispatch-abc123"
    assert origin.notify_operator is True


def test_a_bare_harness_delivery_provenance_still_reads_as_a_delivery():
    """Rows a pre-attribution build stamped are deliveries and must render so.

    They simply carry no dispatch id and no flag — an honest partial, never a
    fall-through into "the operator typed this"."""

    origin = dispatch_delivery.parse_delivery_requested_by("harness-delivery")

    assert origin is not None
    assert origin.dispatch_id is None
    assert origin.notify_operator is False


def test_every_other_provenance_is_left_alone():
    for value in (None, "", "cli", "operator", "coordinator:neko", "agent:sess-1", 3):
        assert dispatch_delivery.parse_delivery_requested_by(value) is None


# ---------------------------------------------------------------------------
# the handler seam — the one site that types the persisted row
# ---------------------------------------------------------------------------


def _marker_for(requested_by):
    """What the old engine writes on the row; every test that asks goes with it."""
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_history_writes

    class _Store:
        def list_all(self):
            return []

    return chat_history_writes._resolve_relay_sender_marker(
        requested_by, instance_store=_Store(), relay_chain_in=()
    )


def test_the_handler_types_a_delivery_row_with_the_delivery_marker():
    marker = _marker_for(
        dispatch_delivery.delivery_requested_by("dispatch-abc123", notify_operator=True)
    )

    origin = parse_harness_delivery_marker(marker)
    assert origin.dispatch_id == "dispatch-abc123"
    assert origin.notify_operator is True


def test_the_handler_still_leaves_operator_sends_unmarked():
    """Byte-identical persistence for every send that is not machine-origin."""

    for value in (None, "", "cli", "operator", "coordinator:neko"):
        assert _marker_for(value) is None


# ---------------------------------------------------------------------------
# the read side — finish_reason marker becomes a typed history row
# ---------------------------------------------------------------------------


def test_the_read_side_types_a_delivery_row_and_leaves_the_others_alone():
    from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages as _safe_recent_messages
    from tests.agent_runtime.test_persona_chat_history_curation import FakeSessionDB

    db = FakeSessionDB(
        [
            {
                "id": "m1",
                "role": "user",
                "content": "[BACKGROUND DISPATCH COMPLETE — dispatch-abc123]",
                "finish_reason": build_harness_delivery_marker(
                    "dispatch-abc123", True, None, "persona_chat_personainst_dev_b", "Dev"
                ),
                "platform_message_id": "dispatch-delivery-dispatch-abc123",
                "created_at": "2026-08-03T00:00:00Z",
            },
            {
                "id": "m2",
                "role": "user",
                "content": "From Neko: status?",
                "finish_reason": build_relay_sender_marker("neko", "personainst_neko"),
                "platform_message_id": "cm-relay-1",
                "created_at": "2026-08-03T00:01:00Z",
            },
            {
                "id": "m3",
                "role": "user",
                "content": "Operator: ping",
                "platform_message_id": "cm-op-1",
                "created_at": "2026-08-03T00:02:00Z",
            },
        ]
    )

    rows, status, _unread = _safe_recent_messages(
        db, session_id="persona_chat_personainst_qa_abc123def456"
    )

    assert status == "safe"
    delivered = [row for row in rows if row.get("kind") == PERSONA_HARNESS_DELIVERY_KIND]
    assert len(delivered) == 1
    assert delivered[0]["role"] == "operator"
    assert delivered[0]["delivery_dispatch_id"] == "dispatch-abc123"
    assert delivered[0]["delivery_notify_operator"] is True
    assert delivered[0]["delivery_target_session_id"] == "persona_chat_personainst_dev_b"
    assert delivered[0]["delivery_target_name"] == "Dev"
    # A delivery is NOT a relay and must not acquire a sending agent.
    assert "relay_sender_persona_id" not in delivered[0]

    relayed = [row for row in rows if row.get("kind") == PERSONA_RELAYED_MESSAGE_KIND]
    assert len(relayed) == 1
    assert relayed[0]["relay_sender_persona_id"] == "neko"

    plain = [row for row in rows if row.get("client_message_id") == "cm-op-1"]
    assert len(plain) == 1
    assert "kind" not in plain[0]


# ---------------------------------------------------------------------------
# the projection — what the launcher actually receives
# ---------------------------------------------------------------------------


def _project(row):
    return _conversation_history_message(
        row,
        channel_id="chan-1",
        index=0,
        persona_id="neko_supervisor",
        persona_instance_id="personainst_neko",
        display_names={},
    )


def _history_row(**overrides):
    row = {
        "id": "row-1",
        "role": "operator",
        "text": "[BACKGROUND DISPATCH COMPLETE — dispatch-abc123]",
        "timestamp": "2026-08-03T10:00:00+00:00",
        "redaction_status": "safe",
    }
    row.update(overrides)
    return row


def test_a_delivery_projects_as_a_delivery_not_as_the_operator():
    message = _project(
        _history_row(
            kind=PERSONA_HARNESS_DELIVERY_KIND,
            delivery_dispatch_id="dispatch-abc123",
            delivery_notify_operator=True,
        )
    )

    assert message["kind"] == PERSONA_HARNESS_DELIVERY_KIND
    # The actor is the runtime, never the human and never an invented agent.
    assert message["actor_persona_id"] == "harness"
    assert message["actor_instance_id"] is None
    # role stays "operator" so a consumer that ignores the kind degrades to
    # exactly today's render rather than losing the row.
    assert message["role"] == "operator"
    assert message["delivery"] == {
        "dispatch_id": "dispatch-abc123",
        "notify_operator": True,
        "state": "unknown",
        "target_session_id": "",
        "target_name": "",
    }


def test_a_delivery_serves_its_target_thread_in_the_block():
    """RT-DELIVERY-MARKER-NO-TARGET-SESSION: Open thread from the block, not prose."""

    message = _project(
        _history_row(
            kind=PERSONA_HARNESS_DELIVERY_KIND,
            delivery_dispatch_id="dispatch-abc123",
            delivery_target_session_id="persona_chat_personainst_dev_b",
            delivery_target_name="Dev: Backend",
        )
    )

    assert message["delivery"]["target_session_id"] == "persona_chat_personainst_dev_b"
    assert message["delivery"]["target_name"] == "Dev: Backend"


def test_the_target_thread_survives_forge_to_marker_to_row():
    """The whole chain: requested_by -> handler marker -> parsed origin. A colon
    inside a name or a session id must not shift any segment."""

    marker = _marker_for(
        dispatch_delivery.delivery_requested_by(
            "dispatch-abc123",
            notify_operator=True,
            state="error",
            target_session_id="persona_chat:dev:b",
            target_name="Dev: Backend",
        )
    )

    origin = parse_harness_delivery_marker(marker)
    assert (origin.dispatch_id, origin.notify_operator, origin.state) == ("dispatch-abc123", True, "error")
    assert origin.target_session_id == "persona_chat:dev:b"
    assert origin.target_name == "Dev: Backend"


def test_a_delivery_with_no_target_thread_keeps_its_old_marker_bytes():
    assert build_harness_delivery_marker("dispatch-abc123", True, "error") == (
        "harness_delivery:dispatch-abc123:1:error"
    )
    assert parse_harness_delivery_marker("harness_delivery:dispatch-abc123:1:error").target_session_id is None


def test_an_unflagged_delivery_says_so_explicitly():
    """Absence would be indistinguishable from an older producer's silence."""

    message = _project(
        _history_row(
            kind=PERSONA_HARNESS_DELIVERY_KIND,
            delivery_dispatch_id="dispatch-abc123",
            delivery_notify_operator=False,
        )
    )

    assert message["delivery"]["notify_operator"] is False


def test_an_ordinary_operator_message_gains_nothing():
    message = _project(_history_row())

    assert message["kind"] == "operator_message"
    assert message["actor_persona_id"] == "operator"
    assert "delivery" not in message


def test_a_relayed_message_keeps_its_own_attribution():
    """The delivery branch must not swallow the lane it sits beside."""

    message = _project(
        _history_row(
            kind=PERSONA_RELAYED_MESSAGE_KIND,
            relay_sender_persona_id="dev",
            relay_sender_instance_id="personainst_dev",
        )
    )

    assert message["kind"] == PERSONA_RELAYED_MESSAGE_KIND
    assert message["actor_persona_id"] == "dev"
    assert "delivery" not in message


def test_the_handler_carries_the_outcome_into_the_typed_marker():
    """The seam the whole outcome fix rides: forge -> requested_by -> marker."""

    marker = _marker_for(
        dispatch_delivery.delivery_requested_by(
            "dispatch-abc123", notify_operator=True, state="error"
        )
    )

    origin = parse_harness_delivery_marker(marker)
    assert origin.state == "error"
    assert origin.notify_operator is True


def test_a_failed_delivery_projects_its_failure(monkeypatch):
    """`pending_deliveries` selects `state != running`, so failures DO deliver.

    Without the outcome on the wire, the only difference between this row and a
    successful one is prose — and a consumer that reads prose to decide what to
    tell the operator is doing the sentence-matching the marker retires.
    """

    message = _project(
        _history_row(
            kind=PERSONA_HARNESS_DELIVERY_KIND,
            delivery_dispatch_id="dispatch-abc123",
            delivery_notify_operator=True,
            delivery_state="error",
        )
    )

    assert message["delivery"]["state"] == "error"


# ---------------------------------------------------------------------------
# MC-DELIVERED-RESULT-SHOWS-MODEL-INSTRUCTIONS — what a PERSON reads of the block
# ---------------------------------------------------------------------------
# Seen live 2026-11-12 (w1112b-ctt): the console drew the whole model-facing block ("[BACKGROUND
# DISPATCH COMPLETE — …]", "You may have moved on…", "agent_chat_open with this session_id…",
# "--- THEIR REPLY ---") as chat prose. The block now carries its reader parts on the wire.


def _forged_block(**result) -> str:
    from agent_runtime.running_work import format_dispatch_delivery

    return format_dispatch_delivery({
        "dispatch_id": "dispatch-abc123", "state": "completed", "target_persona": "qa", "ask": "Pick a colour",
        "target_session_id": "persona_chat_personainst_dev_b", "notify_operator": True, "result": result,
    })


def test_the_reader_parts_are_the_reply_question_and_error_without_the_instructions():
    """KILLING MUTATIONS (run 2026-11-12): the notify paragraph not ending a section -> the reply
    carries "OPERATOR IS WAITING ON THIS", red; the parser keyed on a re-spelled header -> no reply, red."""

    from agent_runtime.running_work import delivery_reader_parts

    parts = delivery_reader_parts(_forged_block(
        reply="Line one.\n\nLine two.",
        clarify_request={"question": "Blue or green?", "choices": ["Blue", "Green"],
                         "clarify_token": "clarify-2f87bf3e7f38"}))
    assert parts == {"reply": "Line one.\n\nLine two.", "question": "Blue or green?", "choices": ["Blue", "Green"],
                     "error": ""}
    failed = delivery_reader_parts(_forged_block(error="the tool timed out"))
    assert failed["error"] == "the tool timed out" and failed["reply"] == ""
    assert delivery_reader_parts("From Neko: status?") is None


def test_the_history_read_carries_the_reader_parts_to_the_console():
    from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages as _safe_recent_messages
    from tests.agent_runtime.test_persona_chat_history_curation import FakeSessionDB

    db = FakeSessionDB([{
        "id": "m1", "role": "user", "content": _forged_block(reply="It is blue."),
        "finish_reason": build_harness_delivery_marker(
            "dispatch-abc123", True, None, "persona_chat_personainst_dev_b", "Dev"),
        "platform_message_id": "dispatch-delivery-dispatch-abc123",
        "created_at": "2026-11-12T00:00:00Z",
    }])
    rows, _status, _unread = _safe_recent_messages(db, session_id="persona_chat_personainst_qa_abc123def456")
    delivered = [row for row in rows if row.get("kind") == PERSONA_HARNESS_DELIVERY_KIND]
    assert delivered[0]["delivery_reader"]["reply"] == "It is blue."

    message = _project(_history_row(kind=PERSONA_HARNESS_DELIVERY_KIND, delivery_dispatch_id="dispatch-abc123",
                                    delivery_reader=delivered[0]["delivery_reader"]))
    assert message["delivery"]["reader"] == {"reply": "It is blue.", "question": "", "choices": [], "error": ""}
    assert "reader" not in _project(_history_row(kind=PERSONA_HARNESS_DELIVERY_KIND,
                                                 delivery_dispatch_id="dispatch-abc123"))["delivery"]


def test_the_console_reads_a_delivered_questions_long_choice_whole():
    """RT-FU-A-QUESTIONS-CHOICE-TEXT-IS-CUT-AT-300-CHARACTERS-WHEN-ITS-TURN-IS-RECORDED: a choice the
    clarify tool accepted reaches the console whole. MUTATION: bound the reader's choices at 300 again
    in ``_delivery_reader`` and this reddens."""

    long_choice = ("Keep manual approvals and raise the timeout to ten minutes. " * 7)[:420].strip()
    message = _project(_history_row(kind=PERSONA_HARNESS_DELIVERY_KIND, delivery_dispatch_id="dispatch-abc123",
                                    delivery_reader={"reply": "", "question": "Which?", "choices": [long_choice]}))
    assert message["delivery"]["reader"]["choices"] == [long_choice]


# ---------------------------------------------------------------------------
# RT-FU-A-STOPPED-REQUESTS-RESULT-NAMES-NO-AGENT (review w1118a.58 D5)
# ---------------------------------------------------------------------------
# Seen live 2026-11-20 (w1118a-mclive): Neko's request to Base, stopped before Base replied, came
# back as "Your teammate's work was stopped"; its marker was ``harness_delivery:dispatch-…:0:cancelled``
# — the target's name was dropped because no thread had opened.


def test_a_stopped_request_with_no_thread_still_names_its_target_to_the_console(monkeypatch):
    """The drain's own ``requested_by`` → the handler's marker → the history row → the console block.

    KILLING MUTATION (run 2026-11-20): ``delivery_segments`` appends the thread and the name only when a
    thread is known (the old ``if (target_session_id or "").strip():``) -> ``target_name`` is ``None`` and
    the console falls back to "Your teammate", red.
    """

    from agent_runtime.running_work import dispatch_target_name
    from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages as _safe_recent_messages
    from tests.agent_runtime.test_persona_chat_history_curation import FakeSessionDB

    row = {"dispatch_id": "dispatch-2b1a0ea3f539", "state": "cancelled", "target_session_id": "",
           "target_instance_id": "personainst_base"}
    from agent_runtime.agents import persona_assignments as assignments

    patch_where_bound(monkeypatch, assignments, "persona_instance_display_name",
                        lambda handle: "Base" if handle == "personainst_base" else "")
    name = dispatch_target_name(row)
    marker = _marker_for(dispatch_delivery.delivery_requested_by(
        row["dispatch_id"], notify_operator=False, state=row["state"],
        target_session_id=row["target_session_id"], target_name=name))
    assert marker == "harness_delivery:dispatch-2b1a0ea3f539:0:cancelled::Base"

    db = FakeSessionDB([{
        "id": "m1", "role": "user", "content": "[BACKGROUND DISPATCH CANCELLED]", "finish_reason": marker,
        "platform_message_id": "dispatch-delivery-dispatch-2b1a0ea3f539", "created_at": "2026-11-20T00:00:00Z",
    }])
    rows, _status, _unread = _safe_recent_messages(db, session_id="persona_chat_personainst_neko_abc123def456")
    delivered = next(item for item in rows if item.get("kind") == PERSONA_HARNESS_DELIVERY_KIND)
    message = _project(_history_row(
        kind=PERSONA_HARNESS_DELIVERY_KIND, delivery_dispatch_id=delivered["delivery_dispatch_id"],
        delivery_state=delivered["delivery_state"],
        delivery_target_session_id=delivered["delivery_target_session_id"],
        delivery_target_name=delivered["delivery_target_name"]))
    assert message["delivery"]["target_name"] == "Base"
    assert message["delivery"]["target_session_id"] == ""
    assert message["delivery"]["state"] == "cancelled"


def test_a_delivery_with_neither_thread_nor_name_keeps_its_old_bytes():
    assert dispatch_delivery.delivery_requested_by("dispatch-abc123", state="cancelled", target_name="") == (
        "harness-delivery:dispatch-abc123:0:cancelled"
    )

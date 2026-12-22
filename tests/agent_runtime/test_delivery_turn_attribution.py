"""A delivered result must not read as something the operator typed.

A result written into the asking chat before the session owner ran it is a ``role="user"`` row whose ``finish_reason``
is its marker: ``harness_delivery:<dispatch>:<flag>:<state>``. A row of that time still reads as a delivery, and what
Eternia draws of any delivery is typed facts, never its prose.
"""

from __future__ import annotations

import pytest

from agent_runtime.chat_views.history_messages import _conversation_history_message
from agent_runtime.chats import (
    PERSONA_HARNESS_DELIVERY_KIND,
    PERSONA_RELAYED_MESSAGE_KIND,
)
from agent_runtime.running_work import parse_harness_delivery_marker, parse_relay_sender_marker


def test_a_stored_marker_says_which_request_and_how_it_ended():
    origin = parse_harness_delivery_marker("harness_delivery:dispatch-abc123:1:error")

    assert (origin.dispatch_id, origin.notify_operator, origin.state) == ("dispatch-abc123", True, "error")
    assert origin.target_session_id is None


def test_a_marker_with_no_state_segment_never_claims_success():
    """Every row a pre-outcome build wrote. `unknown` is the only honest read."""

    assert parse_harness_delivery_marker("harness_delivery:dispatch-abc123:1").state == "unknown"


@pytest.mark.parametrize("stored", ["harness_delivery:d1:0", "harness_delivery:d1:", "harness_delivery:d1",
                                    "harness_delivery:d1:yes"])
def test_a_corrupt_flag_is_read_as_not_flagged(stored):
    """Notifying on an unreadable marker would manufacture operator interrupts."""

    assert parse_harness_delivery_marker(stored).notify_operator is False


def test_the_two_marker_vocabularies_never_answer_for_each_other():
    """A delivery is not a relay: no agent sent it and none may be named."""

    assert parse_relay_sender_marker("harness_delivery:dispatch-abc123:1") is None
    for value in ("relay_from:dev:personainst_dev", None, "", "stop", "pre_trace_ack", 17):
        assert parse_harness_delivery_marker(value) is None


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


def test_the_console_reads_a_delivered_questions_long_choice_whole():
    """RT-FU-A-QUESTIONS-CHOICE-TEXT-IS-CUT-AT-300-CHARACTERS-WHEN-ITS-TURN-IS-RECORDED: a choice the
    clarify tool accepted reaches the console whole. MUTATION: bound the reader's choices at 300 again
    in ``_delivery_reader`` and this reddens."""

    long_choice = ("Keep manual approvals and raise the timeout to ten minutes. " * 7)[:420].strip()
    message = _project(_history_row(kind=PERSONA_HARNESS_DELIVERY_KIND, delivery_dispatch_id="dispatch-abc123",
                                    delivery_reader={"reply": "", "question": "Which?", "choices": [long_choice]}))
    assert message["delivery"]["reader"]["choices"] == [long_choice]

"""A failed chat turn says what sending again can do, on every exit it leaves Hermes by.

Row ``RT-PKG-A-FAILED-CHAT-TURN-SAYS-WHETHER-SENDING-IT-AGAIN-CAN-WORK``: Eternia reads ``retry`` /
``retryable`` instead of keeping its own class per ``error_kind``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn.engine.chat_turn import REFUSED_CONFLICT, ChatTurnRefusal
from agent_runtime.chat_turn.engine.chat_turn_settles import SettleRecord
from agent_runtime.serve.rpc.serve_rpc.chat_refusals import chat_turn_refused
from agent_runtime.chat_turn.engine import persona_chat_events


@pytest.mark.parametrize(
    ("kind", "retry", "retryable"),
    [
        ("chat_busy", "again", True),
        ("chat_turn_duplicate_in_flight", "collect", False),
        ("chat_turn_may_have_run", "new_send", False),
        ("chat_turn_provider_refused", "fix_first", False),
        ("relay_cycle", "fix_first", False),  # a delegated kind: nothing proves a resend works
    ],
)
def test_a_failed_turn_payload_carries_its_retry_answer(kind, retry, retryable):
    seen: list[dict] = []
    persona_chat_events.mission_chat_emit(SimpleNamespace(payload_sink=seen.append), {"ok": False, "error_kind": kind})

    assert (seen[0]["retry"], seen[0]["retryable"]) == (retry, retryable)


def test_a_reply_carries_no_retry_answer():
    seen: list[dict] = []
    persona_chat_events.mission_chat_emit(SimpleNamespace(payload_sink=seen.append), {"ok": True})

    assert "retry" not in seen[0]


def test_an_acceptance_refusal_carries_its_retry_answer_on_the_wire():
    busy = chat_turn_refused("r1", ChatTurnRefusal(REFUSED_CONFLICT, "busy", {"reason": "chat_admission_busy"}))
    foreign = chat_turn_refused("r2", ChatTurnRefusal(REFUSED_CONFLICT, "no", {"reason": "foreign_session"}))

    assert busy["error"]["data"] == {"reason": "chat_admission_busy", "retry": "again", "retryable": True}
    assert foreign["error"]["data"]["retry"] == "fix_first"


def test_the_settle_frame_carries_its_retry_answer():
    record = SettleRecord(settle_id="s", client_message_id="c", session_id=None, turn_id=None, request_id="q",
                          exit_code=2, refusal_class="chat_turn_may_have_run", fix_hint=None, summary=None,
                          settled_at="t")

    assert (record.frame()["retry"], record.frame()["retryable"]) == ("new_send", False)
    assert "retry" not in SettleRecord(**{**record.as_row(), "refusal_class": None, "exit_code": 0}).frame()

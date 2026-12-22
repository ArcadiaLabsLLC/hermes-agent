"""RT-DISPATCH-DELIVERY-CLARIFY-TOKEN-MASKED: a clarify token reaches the asking agent whole.

Seen live 2026-11-12 (w1112b-lean): the background-dispatch delivery stored in the asker's thread
read ``clarify_token: clarif...7f38`` — upstream's secret redactor masks a ``…_token`` assignment
of 18+ characters — so the asker's answer on it did not resolve. The token is a lookup key
(the asking turn's ``client_message_id``, never a capability secret). The persona-chat wire (the composed user row
the model is sent, and every native row stored) now shields that shape around the redactor, with
redaction ON; upstream's redactor itself is untouched. A real secret is still masked.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.running_work.dispatch.delivery_turn import _clarify_lines
from agent_runtime.chats import safe_native_message
from agent_runtime.chats import bound_composed_user_content

#: What a dispatch's asking turn's ``client_message_id`` — the clarify token — looks like.
TOKEN = "agent-dispatch-dispatch-2f87bf3e7f38"


def _delivery_block() -> str:
    clarify = {"question": "Blue or green?", "choices": ["Blue", "Green"], "clarify_token": TOKEN}
    return "\n".join(_clarify_lines(clarify, "QA Agent A"))


def _says_the_token_whole(text: str) -> None:
    assert f"The id of their question: {TOKEN}" in text


def test_the_delivery_turn_reaches_the_model_with_the_token_whole():
    _says_the_token_whole(bound_composed_user_content(_delivery_block()).text)


def test_the_delivery_turn_is_stored_with_the_token_whole():
    _says_the_token_whole(safe_native_message({"role": "user", "content": _delivery_block()})["content"])


def test_a_waited_sends_clarify_request_keeps_the_token_on_the_native_wire():
    result = json.dumps({"ok": True, "clarify_request": {"question": "Blue or green?", "clarify_token": TOKEN}})
    row = safe_native_message({"role": "tool", "tool_call_id": "call_1", "content": result})
    assert json.loads(row["content"])["clarify_request"]["clarify_token"] == TOKEN


def test_a_placeholder_shaped_string_already_in_the_text_is_left_alone():
    text = f"clarify_token: {TOKEN} and a literal ⟦00000⟧ ⟦ab120⟧"
    assert bound_composed_user_content(text).text == text


@pytest.mark.parametrize("secret", ["clarify-2f87bf3e7f38deadbeef", "ghp_abcdefghijklmnopqrstuvwxyz0123"])
def test_a_secret_under_a_token_key_is_still_masked(secret):
    assert secret not in bound_composed_user_content(f"clarify_token: {secret}").text
    row = safe_native_message({"role": "tool", "tool_call_id": "c", "content": json.dumps({"auth_token": secret})})
    assert secret not in row["content"]


# ---------------------------------------------------------------------------
# RT-DELIVERED-QUESTION-HIDDEN-IN-CONSOLE — the console's history read draws the question
# ---------------------------------------------------------------------------
# Seen live 2026-11-12 (w1112b-ctt-hm2, real model): the delivery carrying QA Agent A's question
# was drawn "Message hidden by redaction boundary." — the history read's secret check hid the whole
# row for its ``clarify_token: <ticket>`` line (whole, and in the cut form stored before b636d3b44b).


def _stored_block() -> str:
    """The block as a chat stored it until 2026-12-22."""

    return _delivery_block().replace("The id of their question:", "clarify_token:")


def test_the_conversation_lane_keeps_the_question_line_and_masks_a_secret_line():
    from agent_runtime.chats.console.operator_channels.vocabulary import safe_conversation_text

    text = safe_conversation_text(_stored_block() + "\nauth_token: ghp_abcdefghijklmnopqrstuvwxyz0123",
                                   limit=10_000)
    assert f"clarify_token: {TOKEN}" in text and "Blue or green?" in text
    assert "ghp_" not in text and "[redacted line — contained a secret]" in text

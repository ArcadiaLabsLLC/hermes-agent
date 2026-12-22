"""RT-DISPATCH-DELIVERY-DROPS-CLARIFY: a request whose teammate turn ends in ``clarify`` delivers the question
WITH its token.

Live 2026-10-25 22:29: Base called ``clarify`` on a dispatched turn and the ``BACKGROUND DISPATCH COMPLETE``
block handed Neko only the question as reply text -- no ``clarify_request``, no ``clarify_token``, no
choices -- so the answer could never land on the token.

Drives a request through the real queued-send runner (``dispatch_turn_stub.run_queue``) with the target's
turn stubbed to end in ``clarify``, then reads the reply the sender is queued.

Named sabotage: drop ``clarify_request`` from ``local.result_of`` -> the reply carries no token (red).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.running_work.dispatch.agent_chat_dispatch import local
from tests.agent_runtime.dispatch_turn_stub import StubTurn, bind_stub_turn, replies_on, request_policy, run_queue, the_sender_is

TOKEN = "clarify_tok_0123456789abcdef"
SENDER_ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"
TARGET_ROOT = "persona_chat_personainst_base_bbbbbbbbbbbb"


@pytest.fixture
def store_home(tmp_path, monkeypatch):
    home = tmp_path / "bg-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    the_sender_is(monkeypatch, SENDER_ROOT, ("neko_supervisor", "personainst_neko"))
    return home


def _reply_to_a_request_that_ends(monkeypatch, clarify_request: dict | None) -> str:
    """The text the sender is queued once its request's turn ends carrying ``clarify_request``."""

    bind_stub_turn(monkeypatch, StubTurn({
        "ok": True,
        "capability_id": "mission_chat_message",
        "reply": "Which colour should the throwaway test badge be: blue or green?",
        "session_id": TARGET_ROOT,
        "clarify_request": clarify_request,
    }))
    local.queue_request(
        dispatch_id=local.mint_dispatch_id(), target=SimpleNamespace(persona="base", instance_id="", default_session=None),
        root=TARGET_ROOT, message="Pick the throwaway badge colour; call clarify.", title="Badge colour", max_seconds=600.0,
        sender_root=SENDER_ROOT, chain=[], parent_turn_id="", notify_operator=False, clarify_token=None,
    )
    run_queue(request_policy(idle=lambda root: root == TARGET_ROOT))
    (reply,) = replies_on(SENDER_ROOT)
    return reply.args["message"]


def test_the_reply_carries_the_teammates_clarify_token_and_choices(store_home, monkeypatch):
    block = _reply_to_a_request_that_ends(
        monkeypatch, {"question": "Which colour?", "choices": ["blue", "green"], "clarify_token": TOKEN})

    assert "--- THEY ASKED YOU A QUESTION (clarify) ---" in block
    assert f"The id of their question: {TOKEN}" in block
    assert "  - blue" in block and "  - green" in block
    assert "give that id as clarify_token" in block


def test_a_reply_without_a_question_keeps_its_exact_block(store_home, monkeypatch):
    """Positive control for absence: no clarify, no lines."""

    block = _reply_to_a_request_that_ends(monkeypatch, None)

    assert "clarify" not in block.split("--- THEIR REPLY ---")[1]


def test_a_long_choice_is_delivered_whole(store_home, monkeypatch):
    """RT-FU-A-QUESTIONS-CHOICE-TEXT-IS-CUT-AT-300-CHARACTERS-WHEN-ITS-TURN-IS-RECORDED: a choice the clarify
    tool accepted (up to its ``MAX_CHOICE_CHARS``) reaches the sender whole.
    MUTATION: cut each choice at 200 characters in ``delivery_turn._clarify_lines`` and this reddens."""

    long_choice = ("Raise the helper's approval timeout to ten minutes and ping me. " * 8)[:450].strip()

    block = _reply_to_a_request_that_ends(
        monkeypatch, {"question": "Which?", "choices": [long_choice], "clarify_token": TOKEN})

    assert f"  - {long_choice}" in block

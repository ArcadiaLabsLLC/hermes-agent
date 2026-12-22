"""RT-DISPATCH-DELIVERY-DROPS-CLARIFY: a request whose teammate turn ends in ``clarify`` delivers the question
WITH its token.

Live 2026-10-25 22:29: Base called ``clarify`` on a dispatched turn and the ``BACKGROUND DISPATCH COMPLETE``
block handed Neko only the question as reply text -- no ``clarify_request``, no ``clarify_token``, no
choices -- so the answer could never land on the token.

A real send to a teammate, whose turn on a recorded session owner ends with the question its facts hold. A real turn
that asks: ``test_agent_messages_on_the_session_owner``.

Named sabotage: drop ``clarify_request`` from ``on_owner._standing`` -> the reply carries no token (red).
"""

from __future__ import annotations

import json

from tests.agent_runtime.asking_agent import asker, recorded_owner, teammates  # noqa: F401  (fixtures)


def _reply_to_a_request_that_ends(asker, clarify_request: dict | None) -> tuple[str, str]:  # noqa: F811
    """``(the text the sender is told once its request's turn ends with ``clarify_request``, the question's token)``."""

    asker.send(message="Pick the throwaway badge colour; call clarify.", title="Badge colour")
    [request] = asker.requests()
    asker.owner.take(request["session_id"], request["home"])
    facts = request["home"] / "turn_facts" / f"{request['session_id']}.jsonl"
    facts.parent.mkdir(exist_ok=True)
    facts.write_text(json.dumps({"submission_ids": [request["submission_id"]], "clarify_request": clarify_request}),
                     encoding="utf-8")
    asker.owner.end(request["session_id"], reply="Which colour should the throwaway test badge be: blue or green?")
    [told] = asker.hear()
    return told["text"], request["submission_id"]


def test_the_reply_carries_the_teammates_clarify_token_and_choices(asker, teammates):  # noqa: F811
    block, token = _reply_to_a_request_that_ends(asker, {"question": "Which colour?", "choices": ["blue", "green"]})

    assert "--- THEY ASKED YOU A QUESTION (clarify) ---" in block
    assert f"The id of their question: {token}" in block
    assert "  - blue" in block and "  - green" in block
    assert "give that id as clarify_token" in block


def test_a_reply_without_a_question_keeps_its_exact_block(asker, teammates):  # noqa: F811
    """Positive control for absence: no clarify, no lines."""

    block, _token = _reply_to_a_request_that_ends(asker, None)

    assert "clarify" not in block.split("--- THEIR REPLY ---")[1]


def test_a_long_choice_is_delivered_whole(asker, teammates):  # noqa: F811
    """RT-FU-A-QUESTIONS-CHOICE-TEXT-IS-CUT-AT-300-CHARACTERS-WHEN-ITS-TURN-IS-RECORDED: a choice the clarify
    tool accepted (up to its ``MAX_CHOICE_CHARS``) reaches the sender whole.
    MUTATION: cut each choice at 200 characters in ``delivery_turn._clarify_lines`` and this reddens."""

    long_choice = ("Raise the helper's approval timeout to ten minutes and ping me. " * 8)[:450].strip()

    block, _token = _reply_to_a_request_that_ends(asker, {"question": "Which?", "choices": [long_choice]})

    assert f"  - {long_choice}" in block

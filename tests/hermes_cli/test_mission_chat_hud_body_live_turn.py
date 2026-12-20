"""The situational-HUD BODY reaches the provider on a REAL mission-chat turn.

Why this file exists
--------------------
``render_situational_hud_block`` is pinned at the unit level. What was NOT pinned is the
hop that puts that body in front of an agent.

The persona command part was an ``exec``'d file until lane H1, not an
importable module, so every guard over the turn body was reduced to AST
source-shape assertions: "``runtime_context_envelope`` is called on
``turn_context``", "no second assembly is resolved here". Those pin the SPELLING
of the composition and say nothing about the BYTES a turn feeds — they pass just
as happily against a lane where the rendered envelope is built and then dropped
on the floor before the provider call.

So this file drives the real lane. It stands up a workspace, runs ``chat_turn_message._cmd_mission_chat_message``, and
reads the ``situational_hud_content`` the provider was ACTUALLY handed. An
import of ``render_situational_hud_block`` would prove nothing here: the runtime
never binds this code that way, and a mock-shaped pin on a lane the runtime does
not use is the defect these rows exist to catch.

"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.hermes_cli.test_mission_chat_budget_payload import (  # type: ignore
    _args,
    _seed,
    isolate_agent_runtime_root,  # (re-exported fixture)
)
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message
from hermes_cli.harness_parts import parser as harness_parser
from tests.chat_turn_request import unserved_turn


class _CapturingProvider:
    """A provider that records the kwargs the turn body handed it.

    Class-level storage because the turn constructs the runtime itself; the
    instance is never visible to the test.
    """

    seen: dict = {}

    def __init__(self, *args, **kwargs):
        pass

    def mission_chat_reply(self, *args, **kwargs):
        type(self).seen = dict(kwargs)
        return SimpleNamespace(
            final_response="provider reply",
            input_tokens=1,
            output_tokens=2,
            total_tokens=3,
            latency_ms=4,
            profile_timing={},
            raw={},
        )


@pytest.fixture
def capturing_provider():
    _CapturingProvider.seen = {}
    yield _CapturingProvider
    _CapturingProvider.seen = {}


def _workspace(name: str = "Board Lane") -> str:
    from agent_runtime.store import WorkspaceStore

    store = WorkspaceStore()
    workspace = store.create(name=name)
    store.set_active(workspace.id)
    return workspace.id


def _run_turn(harness, client_message_id: str) -> str:
    """Drive one real turn and return the envelope the provider was fed."""

    chat_turn_message._cmd_mission_chat_message(unserved_turn(_args(client_message_id)))
    assert "situational_hud_content" in _CapturingProvider.seen, (
        "the turn never reached the provider with a situational_hud_content "
        "kwarg: the rendered envelope no longer reaches the model call"
    )
    return _CapturingProvider.seen["situational_hud_content"] or ""


# --------------------------------------------------------------------------- #
# 3. The live lane carries the HUD body, and no board line (the board is deleted)           #
# --------------------------------------------------------------------------- #
def test_a_live_turn_with_no_open_cards_feeds_the_body_without_a_board_line(
    monkeypatch, capsys, isolate_agent_runtime_root, capturing_provider
):
    """The nudge is advisory, so "no open cards" must produce no board line —
    and this is also what keeps row 1 honest: the body is fed either way, and
    the digest is the only difference between them."""

    _workspace("Quiet Lane")  # a workspace, but no board and no cards

    harness = _seed(monkeypatch, capturing_provider)
    envelope = _run_turn(harness, "hud_no_board_turn")
    capsys.readouterr()

    assert "## Runtime Situation" in envelope, envelope
    assert "Quiet Lane" in envelope, envelope
    assert "- Board:" not in envelope, envelope
    assert "MAY add a card" not in envelope, envelope


# --------------------------------------------------------------------------- #
# 4. The lane driven above is the one the parser runs                         #
# --------------------------------------------------------------------------- #
def test_the_turn_body_driven_here_is_the_one_the_parser_runs(monkeypatch):
    """Stated as an assertion so this file cannot quietly decay into a unit test.

    Since lanes H1/H3 (2026-09-24) the turn's front door is the real module
    ``persona.chat_turn_message``: it looks its names up in ITS globals, which is where ``_seed`` patches
    them. If the parser stopped wiring this very function, the rows above would
    no longer drive the lane they claim to and should be reconsidered.
    """

    import argparse
    import inspect


    turn = getattr(chat_turn_message, "_cmd_mission_chat_message", None)
    assert turn is not None, "the mission-chat turn body left persona.chat_turn_message"
    # Unwrapped: the admitted-turn decorator lives in `turn_pipeline.chat_turn_setup`.
    assert inspect.unwrap(turn).__globals__ is vars(chat_turn_message)
    parser = argparse.ArgumentParser(prog="harness")
    harness_parser.populate_parser(parser)
    # Since 751f805273 the parser's func is the serve-route front
    # (``chat_serve_route.cmd_mission_chat_send``); in-process it must land in
    # THIS module's turn body, looked up at call time so ``_seed`` patches reach it.
    args = parser.parse_args(
        ["mission-chat", "message", "--persona", "dev", "--message", "hi", "--in-process"]
    )
    seen: list[object] = []
    monkeypatch.setattr(chat_turn_message, "_cmd_mission_chat_message",
                        lambda a: seen.append(a) or 0)
    assert args.func(args) == 0
    assert seen == [args], "the parser no longer runs the turn body this file drives"

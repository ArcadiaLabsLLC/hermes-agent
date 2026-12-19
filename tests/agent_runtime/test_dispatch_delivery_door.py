"""The delivery forge runs its turn through the mission-chat door (ruling Q10).

``dispatch_delivery.forge_delivery_turn`` used to import the CLI's private
handler; it now calls ``agent_runtime.chat_turn.engine.mission_chat_door.run_mission_chat_turn``
(lane B1's door, which runs the chat-turn pipeline's handler itself). These pin
the forge's side of it: the handler the door runs is the one that runs, the forge
reads the LAST payload it emitted, and a turn that raises is a loud forge
failure, not a silent delivery.
"""

from __future__ import annotations

import pytest

from agent_runtime.running_work import dispatch_delivery
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message


def _forge():
    return dispatch_delivery.forge_delivery_turn(
        root_session_id="persona_chat_personainst_neko_aaaaaaaaaaaa",
        persona_id="neko_supervisor",
        persona_instance_id="personainst_neko",
        message="done",
        client_message_id="dispatch-delivery-d1",
        dispatch_id="d1",
        max_seconds=5.0,
    )


def test_the_forge_runs_the_bound_handler_and_reads_its_last_payload(monkeypatch):
    seen = []

    def handler(args):
        seen.append((args.session_id, args.client_message_id, args.new_session))
        args.payload_sink({"ok": False, "stage": "admitted"})
        args.payload_sink({"ok": True, "reply": "thanks"})
        return 0

    monkeypatch.setattr(chat_turn_message, "_cmd_mission_chat_message", handler)

    assert _forge() == (True, {"ok": True, "reply": "thanks"})
    assert seen == [("persona_chat_personainst_neko_aaaaaaaaaaaa", "dispatch-delivery-d1", False)]


def test_a_turn_that_raises_is_a_forge_failure_not_a_silent_delivery(monkeypatch):
    def broken(args):
        raise RuntimeError("the turn could not start")

    monkeypatch.setattr(chat_turn_message, "_cmd_mission_chat_message", broken)

    with pytest.raises(RuntimeError, match="the turn could not start"):
        _forge()

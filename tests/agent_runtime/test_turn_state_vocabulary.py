"""The one operator action on a turn record, ``dismiss``, touches only an ``interrupted`` turn.

No state needs an operator to resolve it;
dismissal only hides an interruption's notice.
"""

from __future__ import annotations

import pytest

from agent_runtime.chat_turn import MissionChatTurnPersistOutcome, resolve_mission_chat_turn, mission_chat_turn_record, transition_mission_chat_turn


@pytest.mark.parametrize("state", ["projected", "budget_exhausted", "provider_refused", "interrupted"])
def test_dismiss_accepts_only_an_interrupted_turn_and_keeps_its_state(state):
    transition_mission_chat_turn(session_id="s_dismiss", client_message_id="m", turn_id="m", state=state)
    outcome = resolve_mission_chat_turn(
        session_id="s_dismiss",
        client_message_id="m",
        turn_id="m",
        resolution_actor="operator",
        resolution_reason="pin",
    )
    record = mission_chat_turn_record(session_id="s_dismiss", client_message_id="m")

    if state == "interrupted":
        assert outcome is MissionChatTurnPersistOutcome.PERSISTED
        assert (record["state"], record["resolution"]) == ("interrupted", "dismiss")
    else:
        assert outcome is MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
        assert record["state"] == state

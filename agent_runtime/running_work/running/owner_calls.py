"""What the serve asks the session owner of the turns it runs, for the running-now rows and their Stop: a turn's tool
calls, the end of one of them or of the reply, and "Send to background" (``chat_turn.engine.owner_calls`` answers).

A row is found by its chat and its turn's id; the owner is told the admission id, which no two turns share.
"""

from __future__ import annotations

from collections.abc import Iterable
import logging
from typing import Any

from agent_runtime.running_work.running.owner_running import OwnerTurn, chats_a_turn_ended_in, owner_turns
from agent_runtime.store import chat_of_session_key, owner_profile_home

__layer__ = "lanes"
__all__ = ["live_on_the_owner", "owner_client", "ran_on_the_owner", "send_to_background", "stop_background_call",
           "stop_call", "stop_on_the_owner", "turn_on_the_owner"]

logger = logging.getLogger(__name__)


def owner_client() -> Any:
    from agent_runtime.chat_turn import AuthorityClient

    return AuthorityClient()


def live_on_the_owner(turns: Iterable[OwnerTurn]) -> dict[str, tuple[Any, frozenset[str]]]:
    """``{admission id: (its live view, the calls that can go to the background)}``. Never raises: a turn that ended,
    or an owner that does not answer in time, is left out."""

    asked = [turn for turn in turns if turn.admission_id]
    if not asked:
        return {}
    try:
        return owner_client().running_turns(asked[0].chat.home, [turn.admission_id for turn in asked])
    except Exception:
        logger.warning("the session owner did not say what its turns are doing", exc_info=True)
        return {}


def turn_on_the_owner(session: str, turn_id: str) -> OwnerTurn | None:
    """The turn ``turn_id`` of the chat ``session``, by its row's id or its admission's, if the owner runs it now."""

    return next((turn for turn in owner_turns()[0] if turn.admission_id and turn.session_id == session
                 and turn_id in (turn.turn_id, turn.admission_id)), None)


def stop_on_the_owner(session: str, turn_id: str) -> bool:
    """Stop the turn ``turn_id`` the session owner runs in this chat; False when it runs no such turn any more."""

    from agent_runtime.chat_turn import end_the_runs_goal

    turn, client = turn_on_the_owner(session, turn_id), owner_client()
    if turn is None or not client.stop(turn.chat.home, turn.chat.session_id, turn.admission_id):
        return False
    # MUTATION: leave the goal and test_a_run_that_keeps_going's chat is still busy with it.
    end_the_runs_goal(client, session, turn.submission_id, automated=turn.automated)
    return True


def stop_call(turn: OwnerTurn, call_id: str) -> bool:
    """End the one call ``call_id`` of ``turn``; the reply goes on. False when the call is over."""

    return owner_client().stop_call(turn.chat.home, turn.chat.session_id, turn_id=turn.admission_id, call_id=call_id)


def send_to_background(turn: OwnerTurn, call_id: str) -> dict[str, Any]:
    return owner_client().background_call(turn.chat.home, turn.chat.session_id, turn.admission_id, call_id)


def stop_background_call(session_key: str, handle: str) -> bool:
    """End the background call ``handle`` of the chat ``session_key`` names; False when it is over."""

    profile, chat = chat_of_session_key(session_key)
    return owner_client().stop_call(owner_profile_home(profile), chat, handle=handle)


def ran_on_the_owner(turn_id: str, call_id: str = "") -> tuple[str, ...]:
    """The chats in whose turn ``turn_id`` nothing is left to stop: the owner ran it and it ended, or, for a
    ``call_id``, the turn runs and that call is over. Empty when nothing says so."""

    ended = chats_a_turn_ended_in(turn_id)
    if ended or not call_id:
        return ended
    running = [turn for turn in owner_turns()[0] if turn.turn_id == turn_id]
    live = live_on_the_owner(running)
    return tuple(turn.session_id for turn in running if turn.admission_id in live
                 and call_id not in {call.call_id for call in live[turn.admission_id][0].tools})

"""How the turn of an agent's request ended, in the words the asking agent reads.

Upstream words an ending without a reply for the person at the chat ("send continue", "/model"). The asking agent is told
the ending itself, off the turn's own verdict, and what the asked agent last said in that turn, if anything.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import Any

__layer__ = "lanes"
__all__ = ["MAY_HAVE_RUN", "result_of_turn", "still_running"]

MAY_HAVE_RUN = ("the process that ran it ended before it replied; it may have run, in part or whole, and was not sent "
                "again. Read their thread before you ask again.")

#: An ended admission's outcome as the reply's state; any other outcome failed.
_STATES = {"completed": "completed", "interrupted": "cancelled", "cancelled": "cancelled"}
_WHY = {"unknown": MAY_HAVE_RUN, "cancelled": "the request was stopped before it replied"}


def result_of_turn(outcome: str | None, turn: dict[str, Any]) -> dict[str, Any]:
    from agent_runtime.chat_turn import classify_turn_visibility
    from gateway.session_bot_outcome import owner_stopped

    lost = outcome == "interrupted" and (not turn or owner_stopped(turn))
    state = "unknown" if lost else _STATES.get(outcome or "", "error")
    reply = _own_words(state, turn)
    # MUTATION: leave ``visibility`` out and test_a_request_that_got_no_reply's empty one gives no reason.
    return {"state": state, "reply": reply, "error": _WHY.get(state) or _why(state, turn),
            "visibility": classify_turn_visibility(reply_text=reply, messages=turn.get("messages"), raw=turn).as_dict()}


def _own_words(state: str, turn: dict[str, Any]) -> str:
    """What the agent itself said last in this turn, marked when it was no closing reply; ``""`` for nothing.
    ``final_response`` is that of an ordinary ending; of any other it may be upstream's words, so the rows are read."""

    from agent_runtime.chat_turn import persisted_row_is_reply, printable_reply_text
    from agent_runtime.turn_requests import rows_of_the_turn
    from gateway.session_bot_outcome import FORGOTTEN_REPLY_PREFIX

    ending = str(turn.get("turn_exit_reason") or "")
    # MUTATION: take ``final_response`` of every ending and the same test's asker is told to send ``continue``.
    if state == "completed" and (not ending or ending.startswith("text_response")):
        return printable_reply_text(turn.get("final_response"))
    rows, worked_on = rows_of_the_turn(turn), False
    for at in range(len(rows) - 1, -1, -1):
        row = rows[at]
        # After a tool's result the row that closes a stopped turn may be upstream's notice; nothing on it says which.
        if row.get("display_kind") or (row.get("finish_reason") == "interrupted" and at
                                       and rows[at - 1].get("role") == "tool"):
            continue
        words = printable_reply_text(row.get("content")).strip() if row.get("role") == "assistant" else ""
        if words:
            # MUTATION: leave the mark out and words said before the work was done read as its answer.
            return words if persisted_row_is_reply(row) and not worked_on else FORGOTTEN_REPLY_PREFIX + words
        worked_on = True
    return ""


def _why(state: str, turn: dict[str, Any]) -> str:
    """Why the turn did not do its work, and whether to ask again; ``""`` for one that did."""

    from agent_runtime.vocabulary import clip_display_text

    code, ending = str(turn.get("failure_reason") or ""), str(turn.get("turn_exit_reason") or "")
    if state == "completed":
        # MUTATION: leave the limit out and half the work reads as all of it.
        limit = ending.startswith("max_iterations_reached") or ending == "budget_exhausted"
        return "their turn reached its limit of steps before the work was finished." if limit else ""
    # A turn that names its ending words its error for the person too.
    # MUTATION: pass the error on as it is and the same test's asker reads a folder of the asked agent's computer.
    said = "" if ending else clip_display_text(turn.get("error"), 400)
    why = ("was cut off at a limit of their model before they finished" if code == "truncated"
           else f"failed: {said}" if said else f"failed ({code or ending or 'no reason given'})")
    again = {True: " Asking again may work.", False: " Asking the same again fails the same way."}
    return f"their turn {why.rstrip('. ')}.{again.get(turn.get('failure_retryable'), '')}"


def still_running(started: dict[str, bool], chats: Collection[str],
                  running_work: Callable[[], dict[str, Any]]) -> list[dict[str, Any]]:
    """Of the background work ``started`` in one of ``chats`` (the asked chat, by its ids), what runs now; ``reports``: its
    end comes back to that chat. ``running_work`` reads the list of what runs now, asked only when something was started."""

    left = []
    for row in running_work()["rows"] if started else ():
        work = next((each for each in (row["work_id"], row["work_id"].partition(":")[2], f"job:{row.get('job_id')}")
                     if each in started), None)
        if work and not row.get("finished_at") and row["owner"]["session_id"] in chats:
            left.append({"session_id": work, "command": row["command"] or row["label"], "reports": started[work]})
    return left

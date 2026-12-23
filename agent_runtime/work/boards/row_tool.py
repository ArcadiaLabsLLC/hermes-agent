"""``work_row``: the agent's row tool — an agent marks its own claimed board row from its turn.

Owner ruling 2026-12-20 (``RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS``, "lets make
it a tool then so it can work on mobile"): a claim only starts a normal agent turn, and the agent marks its row
itself; nothing else writes it back. The tool closes (``done``), releases (``release``, with an optional
status) or sets the status (``set_status``) of a row claimed by the CALLING agent only — the calling agent is the
persona instance of the live turn (``current_persona_turn_agent``), never a tool argument — through the board
store's own write path (``store.done`` / ``release`` / ``set_status``: the writer, its request ids and receipts).
A row that is not claimed by the caller (another agent's, a lane's, or nobody's) is refused ``not_claimant``. The
Personal board is this computer's account's own: a turn started from elsewhere marks nothing on it.

The request id is derived from the turn (``work_row:<chat>:<turn>:<op>:<task>``), so a replay of the same call in
the same turn writes once. ``done`` on a run of a repeating schedule releases the row instead of archiving it, so
the next fire finds the task open (the run's origin says so: ``executor.REPEATS_ORIGIN_KEY``).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from agent_runtime.work.boards.model import WorkScope, text
from agent_runtime.work.boards.work_store.grammar import Row, Status, local_day, render_status, segment_text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["WORK_ROW_SCHEMA", "WORK_ROW_TOOL", "handle_work_row", "mark_own_row"]

WORK_ROW_TOOL = "work_row"
_OPS = ("done", "release", "set_status")
_STATUS_WORDS = tuple(status.value for status in Status)

WORK_ROW_SCHEMA = {
    "name": WORK_ROW_TOOL,
    "description": "Mark the board row you were assigned: done (with a result), set_status, or release. Your own row only.",
    "parameters": {
        "type": "object",
        "properties": {
            "op": {"type": "string", "enum": list(_OPS)},
            "task_id": {"type": "string", "description": "The row ID from your assignment."},
            "slot": {"type": "string", "description": "From your assignment."},
            "note": {"type": "string", "description": "From your assignment."},
            "workspace_id": {"type": "string", "description": "Defaults to yours."},
            "result": {"type": "string", "description": "done: what you did, one line."},
            "status": {"type": "string", "enum": list(_STATUS_WORDS), "description": "Required for set_status."},
            "reason": {"type": "string", "description": "Why, or the question for the owner."},
            "recommend": {"type": "string", "description": "DECISION: the answer you recommend."},
        },
        "required": ["op", "task_id"],
    },
}


def _given(args: dict[str, Any], key: str, *, maximum: int = 256) -> str:
    """An optional string argument: ``""`` when absent, refused ``invalid_request`` when malformed."""

    return text(args[key], maximum=maximum) if args.get(key) not in (None, "") else ""


def handle_work_row(args: dict[str, Any] | None, **_kwargs: Any) -> str:
    """The tool's handler: the write's answer, or ``{"error": <reason>, "detail": …}``."""

    try:
        return json.dumps(mark_own_row(dict(args or {})), sort_keys=True, default=str)
    except WorkRefused as refused:
        return json.dumps({"error": refused.reason.value, "detail": refused.detail})


def _calling_instance() -> Any:
    """The persona instance whose live turn is calling (``boards.calling_turn``; never from an argument)."""

    from agent_runtime.work.boards.calling_turn import calling_instance

    instance = calling_instance()
    if instance is None or not getattr(instance, "id", None):
        raise WorkRefused(Reason.DENIED, "the row tool runs only inside an agent's turn")
    return instance


def _turn_key() -> str:
    from agent_runtime.vocabulary import current_turn_origin

    origin = current_turn_origin() or {}
    return f"{origin.get('chat_session_id') or '-'}:{origin.get('turn_id') or '-'}"


def _status_line(args: dict[str, Any], *, required: bool) -> str | None:
    word = _given(args, "status").upper()
    if not word:
        if required:
            raise WorkRefused(Reason.INVALID, f"status is one of {', '.join(_STATUS_WORDS)}")
        return None
    try:
        status = Status(word)
    except ValueError as exc:
        raise WorkRefused(Reason.INVALID, f"status is one of {', '.join(_STATUS_WORDS)}") from exc
    line = render_status(status, local_day(datetime.now()), segment_text(args.get("reason")))
    if status is Status.DECISION and args.get("recommend"):
        line += f" · Recommend: {segment_text(args.get('recommend'))}"
    return line


def _repeating_run(task_id: str) -> bool:
    from agent_runtime.work.boards.work_store.persona_turn import live_runs

    return any(run.repeats and any(ref.id == task_id for ref in run.rows) for run in live_runs())


def mark_own_row(args: dict[str, Any]) -> dict:
    """Mark a row the calling agent holds."""

    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.devices import turn_is_on_own_account
    from agent_runtime.install_roots import read_install_identity, store_root
    from agent_runtime.work.boards import store
    from agent_runtime.work.boards.work_store.accounts_own import accounts_own_refusal
    from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID
    from agent_runtime.work.boards.work_store.brain_skeleton import this_machine

    op = _given(args, "op")
    task_id = _given(args, "task_id")
    if op not in _OPS or not task_id:
        raise WorkRefused(Reason.INVALID, f"op is one of {', '.join(_OPS)}, and task_id names the row")
    instance = _calling_instance()
    instance_id = str(instance.id)
    workspace_id = _given(args, "workspace_id") or str(getattr(instance, "workspace_id", "") or "")
    if not workspace_id:
        raise WorkRefused(Reason.INVALID, "workspace_id names the row's workspace")
    # MUTATION: skip this and test_what_is_the_accounts_own's agent marks a Personal row for another account's phone.
    if workspace_id == PERSONAL_BOARD_ID and not turn_is_on_own_account(turn_requester()):
        raise accounts_own_refusal()
    who = f"persona:{instance_id} on {this_machine()}"
    request = f"work_row:{_turn_key()}:{op}:{task_id}"
    params = {"task_id": task_id, "request_id": request, "who": who,
              **{key: text(args[key]) for key in ("slot", "note") if args.get(key)}}
    scope = WorkScope(read_install_identity(store_root()).install_id, workspace_id)

    def own(row: Row) -> None:
        # MUTATION: drop this check and test_work_row_tool's "a row the agent does not hold is refused" reddens
        # (an untaken row would be closed; another holder's is still refused by the writer).
        if row.taken is None or row.taken.place != who:
            raise WorkRefused(Reason.NOT_CLAIMANT, row.taken.who if row.taken else "the row is not claimed")

    def done() -> dict:
        if _repeating_run(task_id):
            return store.release(scope, params, who, gate=own)
        return store.done(scope, {**params, "result": _given(args, "result", maximum=4000) or "done"}, who, gate=own)

    def release() -> dict:
        status = _status_line(args, required=False)
        return store.release(scope, {**params, **({"status": status} if status else {})}, who, gate=own)

    def set_status() -> dict:
        return store.set_status(scope, {**params, "status": _status_line(args, required=True)}, who, gate=own)

    return {"done": done, "release": release, "set_status": set_status}[op]()

"""``work_row``: the agent's row tool — an agent marks its own claimed board row from its turn.

Owner ruling 2026-12-20 (``RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS``, "lets make
it a tool then so it can work on mobile"): a claim only starts a normal agent turn, and the agent marks its row
itself; the Work engine writes nothing back. The tool closes (``done``), releases (``release``, with an optional
status) or sets the status (``set_status``) of a row claimed by the CALLING agent only — the calling agent is the
persona instance of the live turn (``current_persona_turn_agent``), never a tool argument — through the board
store's own write path (``store.done`` / ``release`` / ``set_status``: the writer, its request ids and receipts).
A row that is not claimed by the caller (another agent's, a lane's, or nobody's) is refused ``not_claimant``.

The request id is derived from the turn (``work_row:<chat>:<turn>:<op>:<task>``), so a replay of the same call in
the same turn writes once. ``done`` on a run of a repeating schedule releases the row instead of archiving it, so
the next fire finds the task open (the run's origin says so: ``engine.REPEATS_ORIGIN_KEY``).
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
    "description": (
        "Mark the board row (task) you were given to work: `done` when it is finished (with a one-line result), "
        "`set_status` to change its status (for example DECISION with the question for the owner), `release` to "
        "let go of it (optionally with a status such as DEFERRED and why). Only a row claimed by you can be marked."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "op": {"type": "string", "enum": list(_OPS), "description": "done | release | set_status."},
            "task_id": {"type": "string", "description": "The row's ID, as your assignment names it."},
            "slot": {"type": "string", "description": "The row's board slot, as your assignment names it."},
            "note": {"type": "string", "description": "The row's queue note, as your assignment names it."},
            "workspace_id": {"type": "string",
                             "description": "The workspace the row is in; defaults to the one you are placed in."},
            "result": {"type": "string", "description": "done: one line on what you did."},
            "status": {"type": "string", "enum": list(_STATUS_WORDS),
                       "description": "set_status (required) or release (optional): the row's new status word."},
            "reason": {"type": "string", "description": "The status text: why, or the one question for the owner."},
            "recommend": {"type": "string", "description": "DECISION only: the answer you recommend."},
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


def _calling_instance() -> str:
    """The persona instance whose live turn is calling, read from the turn binding (never from an argument)."""

    from agent_runtime.chat_turn import persona_instance_of
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    instance_id = persona_instance_of(agent) if agent is not None else None
    if not instance_id:
        raise WorkRefused(Reason.DENIED, "the row tool runs only inside an agent's turn")
    return str(instance_id)


def _turn_key() -> str:
    from agent_runtime.vocabulary import current_turn_origin

    origin = current_turn_origin() or {}
    return f"{origin.get('chat_session_id') or '-'}:{origin.get('turn_id') or '-'}"


def _status(args: dict[str, Any], *, required: bool) -> str | None:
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
    from agent_runtime.work.boards.work_store.engine import live_runs

    return any(run.repeats and any(ref.id == task_id for ref in run.rows) for run in live_runs())


def mark_own_row(args: dict[str, Any]) -> dict:
    """Mark a row the calling agent holds."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.install_roots import read_install_identity, store_root
    from agent_runtime.work.boards import store
    from agent_runtime.work.boards.work_store.brain_skeleton import this_machine

    op = _given(args, "op")
    task_id = _given(args, "task_id")
    if op not in _OPS or not task_id:
        raise WorkRefused(Reason.INVALID, f"op is one of {', '.join(_OPS)}, and task_id names the row")
    instance_id = _calling_instance()
    instance = PersonaInstanceStore().get(instance_id)
    workspace_id = _given(args, "workspace_id") or str(getattr(instance, "workspace_id", "") or "")
    if not workspace_id:
        raise WorkRefused(Reason.INVALID, "workspace_id names the row's workspace")
    who = f"persona:{instance_id} on {this_machine()}"
    request = f"work_row:{_turn_key()}:{op}:{task_id}"
    params = {"task_id": task_id, "request_id": request, "who": who,
              **{key: text(args[key]) for key in ("slot", "note") if args.get(key)}}
    scope = WorkScope(read_install_identity(store_root()).install_id, workspace_id)

    def own(row: Row) -> None:
        # MUTATION: drop this check and test_work_row_tool's "a row the agent does not hold is refused" reddens
        # (an untaken row would be closed; another holder's is still refused by the writer).
        if row.taken is None or row.taken.who != who:
            raise WorkRefused(Reason.NOT_CLAIMANT, row.taken.who if row.taken else "the row is not claimed")

    if op == "done" and _repeating_run(task_id):
        return store.release(scope, params, who, gate=own)
    if op == "done":
        return store.done(scope, {**params, "result": _given(args, "result", maximum=4000) or "done"}, who, gate=own)
    if op == "release":
        status = _status(args, required=False)
        return store.release(scope, {**params, **({"status": status} if status else {})}, who, gate=own)
    return store.set_status(scope, {**params, "status": _status(args, required=True)}, who, gate=own)

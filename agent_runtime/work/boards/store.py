"""The Work write operations over a workspace's todo boards and the writer (plan §6.2).

Every write is one ``Writer.apply`` of a row operation keyed by ID. The operator's console writes as
``who="operator"``; a paired device writes as ``device:<id>`` and may not claim the operator's override.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import PurePosixPath
from typing import Any
from agent_runtime.work.boards.work_store import board as boards_store
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store import until_done
from agent_runtime.work.boards.work_store.board import Board
from agent_runtime.work.boards.work_store.brain_skeleton import QUEUE_DIR, QUEUE_NOTE, QUEUE_TEMPLATE, TODO_TEMPLATE
from agent_runtime.work.boards.work_store.grammar import BODY_REQUIRED, STATUS, STATUS_WORDS, Op, OutcomeKind, Row, RowRef, Status, local_day, mint_id, parse_note
from agent_runtime.work.boards.work_store.sibling_queues import sibling_rows
from agent_runtime.work.boards.work_store.tasks import new_task_slug, taken_slugs, task_title_refusal
from agent_runtime.work.boards.work_store.writer import Writer, RowOp
from agent_runtime.work.boards.model import text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.assignee import _assignee_token, _instance_exists, _writer_who, resolve_assignee
from agent_runtime.work.boards.row_mutations import _refuse_a_start, _turns, drop, intent, reviewed, start_claimed
from agent_runtime.work.boards.listing import _group_slug, archived_ending, lane_branch_of, parent_task
from agent_runtime.work.boards.sync import _create_target, _view_board, observed, record_activity, synced_to_write, worktree_brain, writer_for
from agent_runtime.work.boards.wire import BODY_LIMIT, _now, _task, board_wire, project

__layer__ = "stores"

RESULT_LIMIT = 4000


BRIEF_DIR = "50 — Agent Handoffs/work"


_TITLE_FORBIDDEN = ("`", "*", " · ")


def _first_note(board: Board, params: Mapping[str, Any]) -> str:
    if params.get("note") is not None:
        return text(params["note"], maximum=1024)
    notes = boards_store.notes(board)
    if not notes or board.read_root is None:
        raise WorkRefused(Reason.NOTE_MISSING, board.slot)
    directory = board.read_root / board.brain_dir
    root_notes = [path for path in notes if path.parent == directory]
    default = directory / QUEUE_NOTE
    chosen = default if board.is_default and default in root_notes else (root_notes or notes)[0]
    return chosen.relative_to(board.read_root).as_posix()


def _start_row(row_id: str, title: str, brief: str | None, token: str | None, date: str,
               group: str | None = None, task: str | None = None) -> str:
    """The appended line: ``READY <date>``, never a claim mark — assignment is not execution. Every row is a task
    (``task``) or a subtask of one (``group``)."""
    segments = [f"- **`{row_id}` — {title}**"]
    segments += [f"task: {task}"] if task else []
    segments += [f"group: {group}"] if group else []
    segments += [f"brief: `{brief}`"] if brief else []
    segments += [f"assignee: persona:{token}"] if token else []
    segments += [f"READY {date}"]
    return " · ".join(segments)


def _new_task_slug(workspace_id: str, board: Board, writer: Writer, title: str, row_id: str) -> str:
    """The slug a start with no ``group`` files its row under, as a TASK (RT-WORK-START-WRITES-A-TASK-ROW): unique
    among the rows the writer's own task check reads (the board's brain and the sibling brains beside its checkout)
    and the workspace's other boards, where a claim looks for a subtask's task (:func:`parent_task`)."""

    seen = [*boards_store.board_rows(board),
            *(row for rows in sibling_rows(board.checkout or writer.worktree).values() for row in rows),
            *(row for other in observed(workspace_id).boards if other.key != board.key
              for row in boards_store.board_rows(other))]
    return new_task_slug(title, row_id, taken_slugs(seen))


def start(scope, params, actor, *, context=None):
    """Append a READY row: a subtask of ``group``'s task when the caller names one, else a new TASK
    (``task: <slug>``, the slug from the title) — every row belongs to a task, and the Tasks board lists tasks."""
    title = text(params.get("title"), maximum=160).strip()
    if any(mark in title for mark in _TITLE_FORBIDDEN):
        raise WorkRefused(Reason.INVALID, "a title carries no backtick, `*` or ` · `")
    group = None if params.get("group") is None else _group_slug(params["group"])
    body = params.get("body") or ""
    if body:
        body = text(body, maximum=BODY_LIMIT, multiline=True)
    request = text(params.get("request_id"))
    # From an operator conversation the persona instance it talks to is the default assignee. Start
    # never claims (owner ruling 2026-11-02, RT-WORK-START-NEVER-CLAIMS): taking the row is
    # ``runtime.work.claim`` or a batch, each its own explicit choice. An explicit ``assignee: null`` is
    # nobody — the row is for anyone (as ``runtime.work.assign`` reads null), never the default
    # (RT-WORK-START-FOR-NOBODY-FROM-A-CHAT); only an omitted or empty one takes the default.
    here = context.assignee if context is not None else None
    assigned = None if "assignee" in params and params["assignee"] is None else params.get("assignee") or here
    token = resolve_assignee(_assignee_token(assigned), params.get("_reads")).token if assigned else None
    view, board = _create_target(scope.workspace_id, params.get("slot"))
    writer = view.writers[board.key]
    row_id = mint_id()
    brief = f"{writer.brain_root}/{BRIEF_DIR}/{row_id}.md" if body else None
    slug = None if group is not None else _new_task_slug(scope.workspace_id, board, writer, title, row_id)
    line = _start_row(row_id, title, brief, token, local_day(_now()), group, slug)
    if slug is not None and (why := task_title_refusal(parse_note(line, slot=board.slot, note="")[0])) is not None:
        raise WorkRefused(Reason.INVALID, why)
    payload = {"row": line, "files": {f"{BRIEF_DIR}/{row_id}.md": body} if body else {}}
    ref = RowRef(board.slot, _first_note(board, params), row_id)
    op = RowOp(ref, Op.APPEND, actor, request, payload, intent=intent(params, "start"))
    if verify := params.get("_verify_destination"):
        def prepare():
            verify(board, ref.note)
            return [op]
        op = replace(op, review=prepare)
    receipt = writer.apply(op, later=True)
    return {"task": _task(writer, receipt.ref, context), "disposition": "accepted", "receipt": receipt.wire()}


def _target(board, params):
    targets = boards_store.RowTargets(boards_store.board_rows(board))
    return targets.resolve(board.slot, text(params.get("task_id")), note=params.get("note"))


def _row_write(scope, params, op: Op, who: str, payload: Mapping[str, Any], *, context, request: str | None = None,
               gate: Callable[[Row], None] | None = None, found=None):
    view, board = found or synced_to_write(scope.workspace_id, params.get("slot"))
    writer = view.writers[board.key]
    row = _target(board, params)
    if row is None and op is Op.CLOSE and "guard" in params:
        ref = RowRef(board.slot, text(params.get("note"), maximum=1024), text(params.get("task_id")))

        def gone():
            raise WorkRefused(Reason.ROW_GONE, ref.id)

        action = Op.CLOSE if payload.get("outcome") == OutcomeKind.CLOSED else "done"
        replay = RowOp(ref, op, who, text(params.get("request_id")), payload, gone, intent(params, action))
        receipt = writer.apply(replay, later=True)
        from agent_runtime.work.boards.row_policy import ref_wire
        params["_affected"] = [ref_wire(scope, item) for item in receipt.affected]
        return writer, receipt
    if row is None:
        raise WorkRefused(Reason.ROW_GONE, str(params.get("task_id")))
    if op is Op.EDIT:
        relative = f"{BRIEF_DIR}/{row.ref.id}-{fingerprint(payload['body'])[:16]}.md"
        payload = {"title": payload["title"], "brief": f"{writer.brain_root}/{relative}",
                   "files": {relative: payload["body"]}}
    if "expected_raw" in params:
        if op not in (Op.SET_STATUS, Op.ASSIGN, Op.EDIT, Op.CLOSE) or params.get("note") != row.ref.note:
            raise WorkRefused(Reason.ROW_CHANGED, row.ref.id)
        payload = {**payload, "expected_raw": text(params["expected_raw"], maximum=20000)}
    key = request or text(params.get("request_id"))
    action = {Op.CLOSE: "close" if payload.get("outcome") == OutcomeKind.CLOSED else "done",
              Op.SET_SKILLS: "lend_skills"}.get(op, op.value)

    def prepare():
        if gate is not None:
            gate(row)
        index, current, children = reviewed(scope, {**params, "_actor": params.get("_actor", who)}, row, action, view)
        if op == Op.CLOSE and params.get("intent") == "complete_children":
            if "guard" not in params or not children or action != Op.CLOSE:
                raise WorkRefused(Reason.ACTION_NOT_OFFERED)
            for child in children:
                if refused := index.authority.refusal(child, "close"):
                    raise WorkRefused(refused)
            return [RowOp(child.ref, op, who, key, payload) for child in children]
        if op == Op.RELEASE and "status" in payload:
            return [RowOp(row.ref, Op.SET_STATUS, who, key, payload), RowOp(row.ref, op, who, key)]
        return [RowOp(row.ref, op, who, key, payload)]

    # A claim is pushed before it is answered: of two claimers that push lets one through (``writer`` module docstring).
    receipt = writer.apply(RowOp(row.ref, op, who, key, payload, review=prepare, intent=intent(params, action)),
                           later=op is not Op.CLAIM)
    if "guard" in params:
        from agent_runtime.work.boards.row_policy import ref_wire
        params["_affected"] = [ref_wire(scope, item) for item in receipt.affected]
    if not receipt.replayed:
        record_activity(scope.workspace_id, view)
    return writer, receipt


def assign(scope, params, actor, *, context=None):
    token = (resolve_assignee(_assignee_token(params["assignee"]), params.get("_reads")).token
             if params.get("assignee") is not None else None)
    writer, receipt = _row_write(scope, params, Op.ASSIGN, _writer_who(params, actor), {"assignee": token},
                                 context=context)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire()}


def edit(scope, params, actor, *, context=None):
    """Guarded title/brief edit. A new immutable brief pointer versions the row itself."""
    title = text(params.get("title"), maximum=160).strip()
    if any(mark in title for mark in _TITLE_FORBIDDEN):
        raise WorkRefused(Reason.INVALID, "a title carries no backtick, `*` or ` · `")
    text(params.get("expected_raw"), maximum=20000)
    text(params.get("note"), maximum=2000)
    body = text(params.get("body"), maximum=BODY_LIMIT, multiline=True)
    writer, receipt = _row_write(scope, params, Op.EDIT, _writer_who(params, actor),
                                 {"title": title, "body": body}, context=context)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire()}


#: ``runtime.work.lend_skills`` modes: the row's lent set after the call, from (held, asked).
LEND_MODES = {
    "lend": lambda held, asked: list(dict.fromkeys([*held, *asked])),
    "revoke": lambda held, asked: [skill for skill in held if skill not in asked],
}


def lend_skills(scope, params, actor, *, context=None, check=lambda row, skills: None):
    """Lend skills to whoever works a row (``mode: lend``, the union) or take them back (``revoke``).

    Every lent slug is checked first (``check``: the service's, of the row and the slugs); one unloadable skill
    refuses the whole call ``skills_not_loadable`` with nothing written. The set is the row's ``skills:`` segment (p10-work S1).
    """

    mode = params.get("mode", "lend")
    asked = params.get("skills")
    if mode not in LEND_MODES or not isinstance(asked, list) or not asked:
        raise WorkRefused(Reason.INVALID, "skills is a non-empty list and mode is lend | revoke")
    asked = list(dict.fromkeys(text(skill, maximum=128) for skill in asked))
    found = synced_to_write(scope.workspace_id, params.get("slot"))
    row = _target(found[1], params)
    if mode == "lend":
        check(row, asked)
    held = list(row.skills) if row is not None else []
    writer, receipt = _row_write(scope, params, Op.SET_SKILLS, _writer_who(params, actor),
                                 {"skills": LEND_MODES[mode](held, asked)}, context=context, found=found)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire()}


def claim(scope, params, actor, *, context=None):
    """``runtime.work.claim``: the row is claimed ``persona:<id> on <machine>`` and its agent's turn starts at once.

    The start (``engine.start_refusal`` on the serve's executor, ``params["_turns"]``; ``door_unbound`` with none)
    is asked before the claim is written, so a refused start (agent unavailable, ``cap_reached``) leaves the row untouched
    (RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS). A start that fails after the
    write releases the row again.
    """

    who = params.get("who") or (context.assignee if context else None)
    instance = _assignee_token(who) if who else None
    if instance is None:
        raise WorkRefused(Reason.INVALID, "a claim names who: persona:<instance_id>")
    _instance_exists(instance, params.get("_reads"))
    turns = _turns(params)
    parent: dict[str, Any] = {}
    goal_mode = until_done.goal_mode_of(params.get("goal_mode"))

    def gate(row: Row) -> None:
        parent.update(parent_task(scope.workspace_id, row) or {})
        _refuse_a_start(turns, scope.workspace_id, instance)

    found = synced_to_write(scope.workspace_id, params.get("slot"), claims=True)
    target = _target(found[1], params)
    branch = lane_branch_of(scope.workspace_id, target) if target is not None else None
    writer, receipt = _row_write(scope, params, Op.CLAIM, turns.claimant(instance, branch), {}, context=context,
                                 gate=gate, found=found)
    start_claimed(turns, scope.workspace_id, writer, [receipt.ref], persona=instance, goal_mode=goal_mode,
                  claim_request=text(params.get("request_id")) or receipt.commit or "")
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire(), "parent_task": parent or None,
            "goal_mode": goal_mode}


def _board_live_check(segment: str, who: str) -> dict[str, str]:
    """The SET_STATUS payload for a status a board or a console wrote. A row left ``LIVE CHECK`` says in a handoff why
    its builder could not read it live (RT-QUEUE-LIVE-CHECK-NEEDS-HANDOFF); a drop on the Live check column gives
    no reason, so the row says exactly that — who set it, and that no reason was recorded — unless the status or
    the row already carries a handoff (``grammar.edits._set_status``)."""

    payload = {"status": segment}
    if segment.startswith(Status.LIVE_CHECK.value + " "):
        payload["handoff"] = (f"{who} set this to a live check from the Work board; why its builder could not read "
                              "it live was not recorded, so it is open for any lane to read live")
    return payload


def _status_segment(value: Any) -> str:
    segment = text(value, maximum=1000)
    if STATUS.match(segment.split(" · ")[0]) is None:
        raise WorkRefused(Reason.GRAMMAR_INVALID, f"status is {STATUS_WORDS} <date>[: …]")
    return segment


def release(scope, params, actor, *, context=None, gate=None):
    who = _writer_who(params, actor)
    payload = _board_live_check(_status_segment(params["status"]), who) if params.get("status") is not None else {}
    writer, receipt = _row_write(scope, params, Op.RELEASE, who, payload, context=context, gate=gate)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire()}


def set_status(scope, params, actor, *, context=None, gate=None):
    who = _writer_who(params, actor)
    payload = _board_live_check(_status_segment(params.get("status")), who)
    writer, receipt = _row_write(scope, params, Op.SET_STATUS, who, payload, context=context, gate=gate)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire()}


#: ``runtime.work.move``'s columns: the status words a card can be dropped on (a TAKEN column is a claim).
MOVE_COLUMNS = tuple(status.value for status in Status)


def move(scope, params, actor, *, context=None):
    """The Work board's drag between status columns, as one write (RT-WORK-MOVE-ROW-COLUMN).

    ``to`` is a column word; the serve dates the status. ``reason`` is the status body (``BLOCKED`` needs
    one, starting with a blocked-reason word; ``DECISION`` needs one, the question; ``LIVE CHECK`` needs one,
    what to drive and what to read). ``revision`` (the card's ``revision``) refuses ``row_changed``
    when the row moved on since the card was drawn. ``line`` (the row's raw line as a board drew it off the
    user's checkout, which never holds ``revision``: launcher ``MC-BRAINS-ONE-READER``) refuses ``row_changed``
    when hermes's worktree row reads otherwise (RT-WORK-MOVE-LINE-GUARD); a trailing CR is not a change.
    A TAKEN row is released by the move. A drop on the row's own column with nothing to change answers
    ``unchanged: true`` with no commit.
    """

    if "drop_id" in params:
        view, board = synced_to_write(scope.workspace_id, params.get("slot"), claims="persona_instance_id" in params)
        return drop(scope, params, actor, view, board, context=context)
    to = params.get("to")
    if to not in MOVE_COLUMNS:
        raise WorkRefused(Reason.INVALID, "to is " + " | ".join(MOVE_COLUMNS))
    reason = params.get("reason")
    reason = None if reason is None else text(reason, maximum=900).strip()
    segment = f"{to} {local_day(_now())}" + (f": {reason}" if reason else "")
    if to == Status.BLOCKED:
        from agent_runtime.work.boards.work_store.grammar import blocked_reason

        if not reason or blocked_reason(reason) is None:
            raise WorkRefused(Reason.GRAMMAR_INVALID, "a BLOCKED drop names a reason: owner decision | backend | …")
    if not reason and Status(to) in BODY_REQUIRED:
        raise WorkRefused(Reason.GRAMMAR_INVALID, f"a {to} drop names {BODY_REQUIRED[Status(to)]}")
    view, board = synced_to_write(scope.workspace_id, params.get("slot"))
    writer = view.writers[board.key]
    row = _target(board, params)
    if row is None:
        raise WorkRefused(Reason.ROW_GONE, str(params.get("task_id")))
    current = project(row, writer, context=context)
    # A card is drawn from ``list`` (no brief body) or ``inspect`` (with it): either revision is current.
    if params.get("revision") is not None and text(params["revision"]) not in (
            current["revision"], project(row, writer, context=context, detail=True)["revision"]):
        raise WorkRefused(Reason.ROW_CHANGED, row.ref.id, data={"task": current})
    _line_guard(params.get("line"), row, lambda: current)
    if current["status"] == to and (reason is None or (row.status_body or "") == reason):
        return {"task": _task(writer, row.ref, context), "receipt": None, "unchanged": True}
    request = text(params.get("request_id"))
    who = _writer_who(params, actor)
    payload = _board_live_check(segment, who)

    def prepare():
        reviewed(scope, params, row, "move", view)
        steps = [RowOp(row.ref, Op.SET_STATUS, who, request, payload)]
        if row.taken:
            steps.append(RowOp(row.ref, Op.RELEASE, who, request))
        return steps

    receipt = writer.apply(RowOp(row.ref, Op.SET_STATUS, who, request, payload, prepare, intent(params, "move")),
                           later=True)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire(), "unchanged": False}


def _line_guard(line: Any, row: Row, current: Callable[[], Mapping[str, Any]]) -> None:
    """``line`` (the row's raw line as a board drew it; one trailing CR ignored) must read as hermes's worktree row
    does, else ``row_changed`` with ``task`` (``current()``, the row as it is now); None checks nothing
    (RT-WORK-MOVE-LINE-GUARD)."""

    if line is not None and text(line.removesuffix("\r") if isinstance(line, str) else line,
                                 maximum=20000) != row.raw:
        raise WorkRefused(Reason.ROW_CHANGED, row.ref.id, data={"task": dict(current())})


def _guarded_write(scope, params, actor, op: Op, payload: Mapping[str, Any], *, context):
    """One write of ``op`` onto the row ``task_id`` names, refused ``row_changed`` unless the row reads as ``line``
    (required: the board's raw line) — ``answer`` and ``close``, the Mission Board's pill doors."""

    line = params.get("line")
    if not isinstance(line, str):
        raise WorkRefused(Reason.INVALID, "line is the row's raw line as the board drew it")

    def gate(row: Row) -> None:
        _line_guard(line, row, lambda: project(row, None, context=context))

    return _row_write(scope, params, op, _writer_who(params, actor), payload, context=context, gate=gate)


def answer(scope, params, actor, *, context=None):
    """``runtime.work.answer`` (RT-WORK-ANSWER-VERB): the owner answers an owner-decision row from its pill —
    ``RULED <date>: owner — <answer>`` before the status and the row READY, ONE write guarded on ``line``."""

    reply = text(params.get("answer"), maximum=900).strip()
    writer, receipt = _guarded_write(scope, params, actor, Op.ANSWER, {"answer": reply}, context=context)
    return {"task": _task(writer, receipt.ref, context), "receipt": receipt.wire()}


def close(scope, params, actor, *, context=None):
    """``runtime.work.close`` (RT-WORK-OWNER-CLOSE-VERB): the owner marks a row done themselves — archived with
    ``CLOSED <date>: owner — <words>`` (default ``done``; ``scripts/work_row.py close --owner``) and an optional
    ``result:``, ONE write guarded on ``line``; a claimed row closes too (the operator's override). The write wakes the
    rows BLOCKED on it and steps its task in the same commit, as a lane's close does (``Writer._close``)."""

    if params.get("intent", "archive") not in ("archive", "complete_children"):
        raise WorkRefused(Reason.INVALID)
    words = "done" if params.get("words") is None else text(params["words"], maximum=300).strip()
    result = "" if params.get("result") is None else text(params["result"], maximum=RESULT_LIMIT)
    writer, receipt = _guarded_write(scope, params, actor, Op.CLOSE,
                                     {"outcome": "CLOSED", "words": words, "result": result}, context=context)
    ending = archived_ending(replace(writer.board, read_root=writer.worktree), writer, receipt.ref.id)
    if params.get("intent") == "complete_children":
        return {"task": _task(writer, receipt.ref, context), "ending": ending, "receipt": receipt.wire()}
    return {"ending": ending, "receipt": receipt.wire()}


def _board_writer(scope, params) -> Writer:
    slot = text(params.get("board"))
    view = observed(scope.workspace_id, slot=slot)
    return view.writers[_view_board(view, slot).key]


def retry_unsent(scope, params, actor, *, context=None):
    """``runtime.work.unsent.retry``: push what waits now, a push refused for good too."""

    writer = _board_writer(scope, params)
    writer.send_soon(again=True)
    return {"unsent": writer.unsent()}


def dismiss_unsent(scope, params, actor, *, context=None):
    """``runtime.work.unsent.dismiss``: the person has seen the edit ``id`` names; it is let go."""

    writer = _board_writer(scope, params)
    writer.dismiss(text(params.get("id")))
    return {"unsent": writer.unsent()}


def pull(scope, params, actor, *, context=None):
    """``runtime.work.pull``: fast-forward a bound slot's OWN checkout (the user's repo) when clean.

    The one write that moves the user's checkout, and only on their ask (RT-WORK-PULL-PROJECT-CHECKOUT):
    the remote check only counts a Project brain's ``behind``. Refusals are ``checkout_remote.pull_checkout``'s
    plus ``slot_unbound``; the answer carries ``pulled``, ``behind`` (now) and ``head``, and the brain list is
    rewritten with the new count before the reply.
    """

    from agent_runtime.work.boards.work_store.checkout_remote import pull_checkout

    board = boards_store.pick(boards_store.workspace_boards(scope.workspace_id), params.get("slot"))
    if board is None or not board.bound_here or board.checkout is None:
        raise WorkRefused(Reason.SLOT_UNBOUND, str(params.get("slot")))
    if "sync_guard" in params:
        pulled = pull_checkout(board.checkout, reviewed=(fingerprint([scope.owner, params["_principal"]]),
                                                        board.slot, text(params["sync_guard"])))
    else:
        pulled = pull_checkout(board.checkout)
    record = receipts.emit("work.pull", workspace_id=scope.workspace_id, slot=board.slot,
                           who=actor, request_id=params.get("request_id"), **pulled)
    return {"slot": board.slot, **pulled, "receipt": record}


def done(scope, params, actor, *, context=None, gate=None):
    result = text(params.get("result"), maximum=RESULT_LIMIT)
    writer, receipt = _row_write(scope, params, Op.CLOSE, _writer_who(params, actor),
                                 {"outcome": "DONE", "commit": "here", "result": result},
                                 context=context, gate=gate)
    return {"ending": archived_ending(replace(writer.board, read_root=writer.worktree), writer, receipt.ref.id),
            "receipt": receipt.wire()}


def _named_to_join(params) -> frozenset[str]:
    """``join``: the IDs of the tasks the person was shown and said yes to; without it a join that would send refuses."""
    named = params.get("join")
    if named is None:
        return frozenset()
    if not isinstance(named, list) or any(not isinstance(task, str) for task in named):
        raise WorkRefused(Reason.INVALID, "join is a list of task IDs")
    return frozenset(named)


def _create_default(scope, params, actor):
    from agent_runtime.work.boards.work_store.default_brain import ensure_with_result

    made, created = ensure_with_result(scope.workspace_id, issued_at=_now().isoformat(timespec="seconds"),
                                       named=_named_to_join(params))
    try:
        # Home's read makes no worktree, so the new board gets its own here.
        # MUTATION: drop this and test_a_new_board_reads_empty_at_once reads it unreadable.
        writer_for(made).sync()
    except WorkRefused:  # the board is made; the next ordinary read syncs it
        pass
    record = receipts.emit("work.brain_create", workspace_id=scope.workspace_id, slot=made.slot, who=actor,
                           request_id=params.get("request_id"))
    return {"board": board_wire(made, None), "receipt": record, "created": created}


def _promote_default(scope, params, actor):
    """``promote: true`` — the manual door to the default brain's remote (p10-work §2.5); it ignores the back-off."""
    from agent_runtime.work.boards.work_store.default_brain import ensure_default_brain, ensure_with_result
    from agent_runtime.work.boards.work_store.brain_promotion import promote_default_brain

    issued = _now().isoformat(timespec="seconds")
    # First: a board the realm shares already is joined, never given a second repository.
    ensure_with_result(scope.workspace_id, issued_at=issued, named=_named_to_join(params))
    promotion = promote_default_brain(scope.workspace_id, issued_at=issued)
    made = ensure_default_brain(scope.workspace_id, issued_at=issued)
    record = receipts.emit("work.brain_create", workspace_id=scope.workspace_id, slot=made.slot, who=actor,
                           request_id=params.get("request_id"), promote=True)
    return {"board": board_wire(made, None), "receipt": record, "promotion": promotion}


def _promote_slot(scope, params, actor, board):
    """``{slot, promote: true}`` — a Project brain's own checkout gets a private remote (RT-SLOT-BRAIN-MAKE-REMOTE)."""
    from agent_runtime.work.boards.work_store.checkout_remote import make_checkout_remote

    if board.checkout is None:
        raise WorkRefused(Reason.SLOT_UNBOUND, board.slot)
    made = make_checkout_remote(board.checkout)
    record = receipts.emit("work.slot_remote_made", workspace_id=scope.workspace_id, slot=board.slot, who=actor,
                           request_id=params.get("request_id"), url=made["url"], branch=made["branch"])
    return {"slot": board.slot, "remote": made, "receipt": record}


def create_brain(scope, params, actor, *, context=None):
    request = text(params.get("request_id"))
    if params.get("slot") is None:
        if params.get("promote") is True:
            return _promote_default(scope, params, actor)
        return _create_default(scope, params, actor)
    found = boards_store.pick(boards_store.workspace_boards(scope.workspace_id), params["slot"])
    if found is None or not found.bound_here:
        raise WorkRefused(Reason.SLOT_UNBOUND, str(params["slot"]))
    if params.get("promote") is True:
        return _promote_slot(scope, params, actor, found)
    found = worktree_brain(found)
    if found.brain_dir is not None:
        return {"board": board_wire(found, None), "receipt": None}
    board = replace(found, brain_dir=QUEUE_DIR)
    writer = writer_for(board)
    files = {"TODO.md": TODO_TEMPLATE, f"{PurePosixPath(QUEUE_DIR).name}/{QUEUE_NOTE}": QUEUE_TEMPLATE}
    ref = RowRef(board.slot, f"{QUEUE_DIR}/{QUEUE_NOTE}", "BRAIN")
    receipt = writer.apply(RowOp(ref, Op.APPEND, actor, request, {"files": files}))
    from agent_runtime.work.boards.work_store.brain_paths import changed

    changed("work.brain_created")
    return {"board": board_wire(board, writer), "receipt": receipt.wire()}

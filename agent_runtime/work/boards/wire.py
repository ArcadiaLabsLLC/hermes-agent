"""A row's and a board's wire shape: a row in the ADR 0011 grammar IS a task; ``project`` is its wire shape."""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from agent_runtime.work.boards.work_store.board import Board
from agent_runtime.work.boards.work_store.grammar import Row, RowRef, find, parse_note
from agent_runtime.work.boards.work_store.writer import Writer
from agent_runtime.work.boards.model import fingerprint, text
from agent_runtime.work.boards.work_store.reasons import WorkRefused

__layer__ = "stores"
__all__ = ["BODY_LIMIT", "status_word", "brief_text", "note_meta", "project", "board_wire"]


def _now() -> datetime:
    return datetime.now(UTC)


BODY_LIMIT = 50000


def status_word(row: Row) -> str | None:
    return "TAKEN" if row.taken is not None else (row.status.value if row.status else None)


def brief_text(row: Row, worktree: Path | None) -> str:
    """The text of the brief note the row's `brief:` pointer names, read from `worktree` ("" when none)."""

    segment = next((s for s in row.segments[1:] if s.startswith("brief:")), None)
    pointer = next((p for p in row.pointers if segment and f"`{p}`" in segment), None)
    path = worktree / pointer if worktree and pointer else None
    return path.read_bytes().decode("utf-8") if path and path.is_file() else ""


def note_meta(path: Path) -> dict[str, Any]:
    """A queue note's ``program`` (frontmatter) and ``title`` (its first ``# `` heading, else the file stem)."""

    text = path.read_bytes().decode("utf-8") if path.is_file() else ""
    lines = text.split("\n")
    front = lines[1:lines.index("---", 1)] if lines[:1] == ["---"] and "---" in lines[1:] else []
    program = next((line.split(":", 1)[1].strip() for line in front if line.startswith("program:")), None)
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), path.stem)
    return {"program": program or None, "title": title}


#: ``project``'s "read the note's commit time yourself" default; a caller listing a whole note passes
#: the one value every row of it shares.
_READ_COMMITTED_AT: Any = object()


def project(row: Row, writer: Writer | None, *, context=None, detail: bool = False,
            program: str | None = None, committed_at: Any = _READ_COMMITTED_AT) -> dict[str, Any]:
    body = brief_text(row, writer.worktree if writer else None) if detail else ""
    if program is None and writer is not None:
        program = note_meta(writer.worktree / row.ref.note)["program"]
    if committed_at is _READ_COMMITTED_AT:
        committed_at = writer.note_committed_at(row.ref.note) if writer else None
    taken = row.taken
    value = {
        "id": row.ref.id, "slot": row.ref.slot, "program": program, "note": row.ref.note, "line": row.line_no,
        "title": row.title,
        "status": status_word(row), "status_word": row.status.value if row.status else None,
        "status_date": row.status_date, "status_body": row.status_body, "recommend": row.recommend,
        "assignee": f"persona:{row.assignee.token}" if row.assignee else None,
        "skills": list(row.skills), "group": row.group,
        "taken": {"date": taken.date, "who": taken.who, "persona_instance_id": taken.persona_instance_id}
        if taken else None,
        "rulings": list(row.rulings), "pointers": list(row.pointers), "heading": row.heading, "raw": row.raw,
        "body": body[:BODY_LIMIT], "body_truncated": len(body) > BODY_LIMIT, "result": "",
        "result_truncated": False,
        "in_conversation": bool(context and context.assignee and taken and taken.who == context.assignee),
        "updated_at": committed_at,
    }
    value["revision"] = fingerprint(value)
    return value


def board_wire(board: Board, writer: Writer | None, refusal: WorkRefused | None = None,
               *, committed_at: Any = _READ_COMMITTED_AT) -> dict[str, Any]:
    """A board on the wire: ``checkout`` (THIS machine's path, the disclosure ``slots.show`` makes) and
    ``board_default`` (the workspace's ``boards`` category slot, listed first).
    ``refused`` is ``{reason, detail}`` when the board's sync refused (``readable`` false, no queues),
    else None (RT-WORK-LIST-ONE-BOARD-REFUSAL)."""

    if committed_at is _READ_COMMITTED_AT:
        committed_at = writer.note_committed_at(board.brain_dir) if writer and board.brain_dir else None
    return {"slot": board.slot, "label": "Work" if board.is_default else board.slot, "brain_dir": board.brain_dir,
            "board_default": board.board_default,
            "checkout": str(board.checkout) if board.checkout is not None else None,
            "bound_here": board.bound_here, "local": board.local,
            "is_default": board.is_default, "default_branch": board.default_branch,
            "committed_at": committed_at,
            "readable": writer is not None,
            "refused": {"reason": refusal.reason.value, "detail": refusal.detail} if refusal is not None else None}


def _row_now(writer: Writer, ref: RowRef) -> Row | None:
    path = writer.worktree / ref.note
    if not path.is_file():
        return None
    return find(parse_note(path.read_bytes().decode("utf-8"), slot=ref.slot, note=ref.note), ref.id)


def _task(writer: Writer, ref: RowRef, context) -> dict[str, Any] | None:
    row = _row_now(writer, ref)
    return None if row is None else project(row, writer, context=context, detail=True)

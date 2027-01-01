"""A note's rows parsed, and the queue and archive notes: ``parse_row`` and ``parse_note`` read a note into rows; ``is_queue``,
``is_queue_archive``, ``archive_note_for`` and ``archive_note_text`` say which note is which and name the archive month file.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace
from pathlib import PurePosixPath

from agent_runtime.work.boards.work_store.grammar.defects import claim_mark, row_defects
from agent_runtime.work.boards.work_store.grammar.rows import (
    ARCHIVE_DIR,
    ASSIGNEE,
    CODE_SPAN,
    GROUP,
    OUTCOME_OPEN,
    RECOMMEND,
    RESULT_LIMIT,
    ROW,
    SKILLS,
    STATUS,
    TASK,
    TITLE,
    Assignee,
    Claim,
    Row,
    RowRef,
    Status,
    parse_outcome,
    requires_hosts,
    row_segments,
)
from agent_runtime.work.boards.work_store.queue_notes import queue_dir_of

__layer__ = "policy"
__all__ = [
    "archive_note_for",
    "archive_note_text",
    "is_queue",
    "is_queue_archive",
    "parse_note",
    "parse_row",
]

_LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)])(?:\s|$)")

# ── parse ────────────────────────────────────────────────────────────────────


def parse_row(line: str, *, slot: str, note: str, line_no: int, heading: str = "",
              archived: bool = False, brief: bool = False) -> Row | None:
    """The row on ``line``, or None when the line is not a row. A defective row still parses. ``brief``: its line,
    segments, pointers, rulings, skills and heading are left empty, most of what a closed row costs to read and keep."""

    if not ROW.match(line):
        return None
    segments, marked = row_segments(line)
    said = marked[1:]
    id_match = re.search(r"\*\*`([^`]*)` — ", line)
    title = TITLE.match(line)
    statuses = [m for m in map(STATUS.match, said) if m]
    status = statuses[0] if statuses else None
    recommend = next((m.group(1).strip() for m in map(RECOMMEND.match, said) if m), None)
    assignee = next((Assignee(m.group(1)) for m in map(ASSIGNEE.match, said) if m), None)
    lent = next((s for s in said if SKILLS.match(s)), None)
    hosts = next((h for h in map(requires_hosts, said) if h is not None), ())
    group = next((m.group(1) for m in map(GROUP.match, said) if m), None)
    task = next((m.group(1) for m in map(TASK.match, said) if m), None)
    taken = claim_mark(line)
    outcomes = [o for o in map(parse_outcome, (s for s in said if OUTCOME_OPEN.match(s)))]
    result = next((s[len("result:"):].strip() for s in said if s.startswith("result:")), None)
    review = next((s[len("review:"):].strip() for s in said if s.startswith("review:")), None)
    return Row(
        ref=RowRef(slot, note, id_match.group(1) if id_match else ""),
        title=title.group(1).strip() if title else segments[0].partition("` — ")[2],
        status=Status(status.group(1)) if status else None,
        status_date=status.group(2) if status else None,
        status_body=(status.group(3) or "").strip() if status else "",
        recommend=recommend,
        assignee=assignee,
        taken=Claim(taken.group(1), taken.group(2).strip()) if taken else None,
        rulings=() if brief else tuple(s for s in said if s.startswith("RULED")),
        pointers=() if brief else tuple(
            span for s in segments[1:] if not s.startswith("skills:") for span in CODE_SPAN.findall(s)),
        segments=() if brief else segments,
        heading="" if brief else heading,
        line_no=line_no,
        raw="" if brief else line,
        defects=tuple(row_defects(line, archived=archived, marked=marked)),
        skills=tuple(CODE_SPAN.findall(lent)) if lent and not brief else (),
        requires=hosts,
        group=group,
        task=task,
        outcome=outcomes[0] if len(outcomes) == 1 else None,
        result=result[:RESULT_LIMIT] if result is not None else None,
        review=review,
    )


def _continues(following: str) -> bool:
    """Whether the line below a row is the row's own text run on: any words that open no list item, heading, fence,
    comment, table, quote or rule."""

    text = following.strip()
    return bool(text) and not _LIST_ITEM.match(text) and not text.startswith(("#", "```", "<!--", "|", ">", "---"))


def _body_lines(lines: list[str]) -> Iterable[tuple[int, str]]:
    """(index, line) of every line outside the frontmatter and outside code fences."""

    in_frontmatter = bool(lines) and lines[0].rstrip() == "---"
    in_fence = False
    for i, raw in enumerate(lines):
        line = raw.rstrip("\r")
        if in_frontmatter:
            in_frontmatter = not (i > 0 and line.rstrip() == "---")
            continue
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield i, line


def parse_note(text: str, *, slot: str, note: str, archived: bool | None = None, brief: bool = False) -> list[Row]:
    """Every row of one queue note, each with the ``##``/``###`` heading it sits under.

    ``archived`` (default: read off the note's frontmatter) parses the rows under the archive grammar.
    ``brief``: each as :func:`parse_row` says.
    """

    if archived is None:
        archived = is_queue_archive(text)
    lines = text.split("\n")
    rows: list[Row] = []
    heading = ""
    for i, line in _body_lines(lines):
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            continue
        row = parse_row(line, slot=slot, note=note, line_no=i + 1, heading=heading, archived=archived,
                        brief=brief)
        if row is None:
            continue
        following = lines[i + 1].rstrip("\r") if i + 1 < len(lines) else ""
        if _continues(following):
            row = _with_defect(row, "the row continues on the next line; a row is one physical line")
        rows.append(row)
    return rows


def _with_defect(row: Row, defect: str) -> Row:
    return replace(row, defects=(*row.defects, defect))


def _note_type(text: str) -> str | None:
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return None
    for line in lines[1:]:
        line = line.rstrip("\r")
        if line.rstrip() == "---":
            return None
        if line.startswith("type:"):
            return line[5:].strip()
    return None


def is_queue(text: str) -> bool:
    return _note_type(text) == "queue"


def is_queue_archive(text: str) -> bool:
    """``type: queue-archive`` — one queue's closed rows for one month (plan D2)."""
    return _note_type(text) == "queue-archive"


def archive_note_for(note: str, date: str, *, queue_dir: str | None = None) -> str:
    """The month file a row of queue ``note`` (repo-relative, posix) closed on ``date`` is archived in:
    ``<parent of the queue dir>/80 — Archive/Queues/[<domain>/]<note stem>-<YYYY-MM>.md``.
    Pass the pinned queue directory when its name differs from the conventional layout."""

    source = PurePosixPath(note)
    live = PurePosixPath(queue_dir) if queue_dir is not None else queue_dir_of(source)
    relative = source.relative_to(live)
    return (live.parent / ARCHIVE_DIR / relative.with_name(f"{relative.stem}-{date[:7]}.md")).as_posix()


def archive_note_text(queue: str, program: str | None, month: str) -> str:
    """A new month file's head: D2's frontmatter and banner (rows are appended after it)."""

    return (f"---\ntype: queue-archive\nqueue: {queue}\nprogram: {program or 'work'}\nmonth: {month}\n---\n\n"
            f"Closed rows of `{queue}` for {month}; appended by the close commits, never edited.\n\n")

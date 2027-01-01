"""What is wrong with one row line. The one judge: the board, its writer, the queue tools and the vault's check ask it.
"""

from __future__ import annotations

import re

from agent_runtime.work.boards.work_store.grammar.rows import (
    ASSIGNEE,
    BLOCKED_REASONS,
    BODY_REQUIRED,
    GROUP,
    HANDOFF,
    HOSTS,
    ID_SHAPE,
    LIVE_CHECK_NEEDS_HANDOFF,
    OUTCOME_OPEN,
    OWNER_DECISION,
    REQUIRES,
    RESULT_LIMIT,
    RETIRED,
    ROW_ID,
    RULED,
    SKILLS,
    STATUS,
    STATUS_WORDS,
    TAKEN,
    TASK,
    WORK_ID,
    Claim,
    Status,
    blocked_reason,
    parse_outcome,
    requires_hosts,
    row_segments,
    split_segments,
)
from agent_runtime.work.boards.work_store.grammar.waits import waits_segment_defects

__layer__ = "policy"
__all__ = [
    "claim_mark",
    "row_defects",
]

# ── defects ─────────────────────────────────────────────────────────────────


def _id_defects(line: str) -> list[str]:
    defects: list[str] = []
    if re.match(r"^\s*- \[[ xX]\] ", line):
        defects.append("checkbox prefix (`- [ ] `); a row opens `- **`")
    match = ROW_ID.match(line.lstrip())
    if match is None:
        defects.append("no ID: the bold lead must open with `` `<ID>` — ``")
    elif not ID_SHAPE.match(match.group(1)):
        defects.append(f"ID `{match.group(1)}` is not ^[A-Z0-9][A-Z0-9._-]*$")
    elif match.group(1).startswith("WORK-") and not WORK_ID.match(match.group(1)):
        defects.append(f"ID `{match.group(1)}` opens WORK- but is not WORK-<6> (six base32 characters)")
    return defects


def _lead_defects(line: str) -> list[str]:
    if line.find("**", line.index("**") + 2) == -1:
        return ["the bold lead does not close on this line"]
    return []


def _status_defects(segments: list[str]) -> list[str]:
    statuses = [(i, STATUS.match(s)) for i, s in enumerate(segments) if STATUS.match(s)]
    defects: list[str] = []
    if len(statuses) != 1:
        defects.append(f"{len(statuses)} status segments; exactly one of {STATUS_WORDS} <date>")
    for index, status in statuses:
        says = BODY_REQUIRED.get(Status(status.group(1)))
        if says is not None and not (status.group(3) or "").strip():
            defects.append(f"{status.group(1)} with no body: `{status.group(1)} <date>: <{says}>`")
        if Status(status.group(1)) is Status.LIVE_CHECK and not any(HANDOFF.match(s) for s in segments[1:]):
            defects.append(LIVE_CHECK_NEEDS_HANDOFF)
        if Status(status.group(1)) is not Status.BLOCKED:
            continue
        reason = blocked_reason((status.group(3) or "").strip())
        if reason is None:
            defects.append(f"BLOCKED reason not in {BLOCKED_REASONS}: {segments[index][:60]!r}")
        elif reason == OWNER_DECISION and not any(s.startswith("Recommend:") for s in segments[index + 1:]):
            defects.append("owner decision with no `Recommend: …` segment after it")
    return defects


def _segment_defects(segments: list[str]) -> list[str]:
    defects: list[str] = []
    for segment in segments[1:]:
        if RETIRED.match(segment):
            defects.append(f"retired status word opens a segment: {segment[:40]!r}")
        if segment.startswith("RULED") and not RULED.match(segment):
            defects.append(f"undated RULED record: {segment[:40]!r}")
        if segment.startswith("assignee:") and not ASSIGNEE.match(segment):
            defects.append(f"assignee shape: {segment[:40]!r}; the segment is `assignee: persona:<token>`")
        if segment.startswith("skills:") and not SKILLS.match(segment):
            defects.append(f"skills shape: {segment[:40]!r}; the segment is `skills: `<slug>`[, `<slug>`]`")
        if segment.startswith("group:") and not GROUP.match(segment):
            defects.append(f"group shape: {segment[:40]!r}; the segment is `group: <slug>`, slug [a-z0-9][a-z0-9.-]*")
        if REQUIRES.match(segment) and requires_hosts(segment) is None:
            defects.append(f"REQUIRES shape: {segment[:40]!r}; the segment is `REQUIRES <host>[, <host>]`, "
                           f"each host once, from {HOSTS}")
    if sum(1 for s in segments[1:] if ASSIGNEE.match(s)) > 1:
        defects.append("2 assignee segments; at most one")
    if sum(1 for s in segments[1:] if SKILLS.match(s)) > 1:
        defects.append("2 skills segments; at most one")
    if sum(1 for s in segments[1:] if REQUIRES.match(s)) > 1:
        defects.append("2 REQUIRES segments; at most one")
    if sum(1 for s in segments[1:] if s.startswith("group:")) > 1:
        defects.append("2 group segments; at most one")
    defects += _task_defects(segments)
    # MUTATION: drop this line and test_a_malformed_waits_field_is_a_grammar_defect reds.
    defects += waits_segment_defects(segments[1:])
    return defects


def _task_defects(segments: list[str]) -> list[str]:
    """``BAD TASK``: an empty or malformed ``task:``, a second one, or a ``task:`` beside a ``group:`` — a task row
    names its slug once and belongs to no group (the launcher's ``WorkQueueRowDefect.badTask``)."""

    tasks = [s for s in segments[1:] if s.startswith("task:")]
    defects = [f"BAD TASK: {s[:40]!r}; the segment is `task: <slug>`, slug [a-z0-9][a-z0-9.-]*"
               for s in tasks if not TASK.match(s)]
    if len(tasks) > 1:
        defects.append(f"BAD TASK: {len(tasks)} task segments; at most one")
    if tasks and any(s.startswith("group:") for s in segments[1:]):
        defects.append("BAD TASK: a task row carries no `group:` segment")
    return defects


def _claim_scan_text(line: str) -> str:
    """``line`` with its lead segment (the ID and title) and every code span blanked, length kept.

    A claim is a segment AFTER the title: a title or a pointer that QUOTES a claim mark is not one."""

    lead = len(split_segments(line)[0])
    # Per backtick piece, not per character (FH-PREPUSH-GATES-OVER-BUDGET): an odd piece is inside
    # a code span, and every backtick is blanked with it.
    kept = ["\0" * lead]
    for index, piece in enumerate(line[lead:].split("`")):
        if index:
            kept.append("\0")
        kept.append("\0" * len(piece) if index % 2 else piece)
    return "".join(kept)


def claim_mark(line: str) -> re.Match | None:
    """The row's own ``**TAKEN <date> <who>**`` mark (:data:`TAKEN` groups), never one quoted in its title."""

    if "**TAKEN " not in line:  # most rows: blanking a line costs more than the rest of its parse
        return None
    found = TAKEN.search(_claim_scan_text(line))
    return TAKEN.match(line, found.start()) if found else None


def _claim_defects(line: str) -> list[str]:
    taken = claim_mark(line)
    if taken is None or not Claim(taken.group(1), taken.group(2).strip()).missing_place:
        return []
    return [f"claim dated {taken.group(1)} names no machine; a lane claim is "
            "`**TAKEN <date> <lane> on <machine> as <git account> in <worktree>**`"]


def _outcome_defects(segments: list[str], line: str, *, archived: bool) -> list[str]:
    """A live row carries no outcome (``CLOSED ROW LIVE``); an archived row carries exactly one well-formed
    outcome, at most one ``result:`` (≤ 300) and one ``review:``, and no status or claim — the launcher's words."""

    outcomes = [s for s in segments[1:] if OUTCOME_OPEN.match(s)]
    if not archived:
        return ["CLOSED ROW LIVE: an outcome segment on a live row; a closed row moves to the archive"] if outcomes else []
    defects: list[str] = []
    if any(STATUS.match(s) for s in segments[1:]) or claim_mark(line):
        defects.append("ARCHIVE ROW OPEN: an archived row carries no live status and no claim")
    results = [s[len("result:"):].strip() for s in segments[1:] if s.startswith("result:")]
    reviews = [s[len("review:"):].strip() for s in segments[1:] if s.startswith("review:")]
    if (len(outcomes) != 1 or parse_outcome(outcomes[0]) is None or len(results) > 1 or len(reviews) > 1
            or any(not r or len(r) > RESULT_LIMIT for r in results) or any(not r for r in reviews)):
        defects.append("BAD OUTCOME: exactly one DONE|REFUTED <date> <sha|here> or CLOSED <date>: owner — <words>, "
                       f"at most one result: (≤ {RESULT_LIMIT}) and one review:")
    return defects


def row_defects(line: str, *, archived: bool = False, marked: tuple[str, ...] | None = None) -> list[str]:
    """Every grammar defect of one row line (empty when the row is canonical) — the lint's verdict.

    ``archived``: the line is from a ``type: queue-archive`` note, so an outcome replaces the status. ``marked``: the
    line's :func:`row_segments`, when the caller split it already.

    A closed row is history: it is read when it has its ID and its outcome. The rules for its other segments hold
    for live rows, and many are younger than the row; refusing it for one hid it from the board's history.
    """

    segments = list(row_segments(line)[1] if marked is None else marked)
    if archived:
        return _id_defects(line) + _outcome_defects(segments, line, archived=True)
    return (_id_defects(line) + _lead_defects(line) + _status_defects(segments) + _segment_defects(segments)
            + _outcome_defects(segments, line, archived=False) + _claim_defects(line))

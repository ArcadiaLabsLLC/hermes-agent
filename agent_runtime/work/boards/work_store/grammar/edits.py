"""``apply``, the pure one-line edit every write-back is (plan ``work-on-markdown-2026-10-18.md`` §5): a row is found by ID and
edited alone, never text-merged. ``Op.CLOSE`` renders the archived line (``_close_line``).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from agent_runtime.work.boards.work_store.grammar.defects import (
    _claim_scan_text,
    claim_mark,
    row_defects,
)
from agent_runtime.work.boards.work_store.grammar.rows import (
    ASSIGNEE,
    GROUP_SLUG,
    HANDOFF,
    OUTCOME_REPO,
    RECOMMEND,
    RESULT_LIMIT,
    SEPARATOR,
    SKILL_SLUG,
    STATUS,
    STATUS_WORDS,
    TITLE,
    Op,
    Outcome,
    OutcomeKind,
    Status,
    asks_owner,
    parse_outcome,
    segment_text,
    split_segments,
)
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "policy"
__all__ = [
    "apply",
]

# ── write: the one-line edit ─────────────────────────────────────────────────

#: A claim and the separator that set it off, as :func:`apply` removes it.
_CLAIM_SEGMENT = re.compile(r"(?: · | )?\*\*TAKEN \d{4}-\d{2}-\d{2} [^*]+?\*\*")
_WHO = re.compile(r"^[^*\s][^*]*$")


def _claim_line(line: str, *, who: str, date: str, payload: dict) -> str:
    held = claim_mark(line)
    if held:
        raise WorkRefused(Reason.ALREADY_TAKEN, held.group(2))
    return f"{line.rstrip()}{SEPARATOR}**TAKEN {date} {who}**"


def _release(line: str, *, who: str, date: str, payload: dict) -> str:
    found = _CLAIM_SEGMENT.search(_claim_scan_text(line))
    return (line[:found.start()] + line[found.end():] if found else line).rstrip()


def _set_status(line: str, *, who: str, date: str, payload: dict) -> str:
    wanted = [s.strip() for s in split_segments(str(payload.get("status") or ""))]
    new = STATUS.match(wanted[0])
    if new is None:
        raise WorkRefused(Reason.INVALID, f"payload.status is not a {STATUS_WORDS} <date> segment")
    claim = claim_mark(line)
    segments = split_segments(_release(line, who=who, date=date, payload={}))
    at = next((i for i, s in enumerate(segments) if i and STATUS.match(s.strip())), None)
    if at is None:
        raise WorkRefused(Reason.GRAMMAR_INVALID, "the row has no status segment to replace")
    asks = asks_owner(Status(new.group(1)), new.group(3))
    keep_recommend = asks and len(wanted) == 1
    # A board's drop on LIVE CHECK carries no handoff of its own: ``payload.handoff`` is what the row then says
    # (``agent_runtime/work/boards/store.py::_board_live_check``). A lane's ``work_row.py set-status`` passes none, so its
    # LIVE CHECK with no handoff is refused below, in ``apply``.
    said = payload.get("handoff")
    if (said and Status(new.group(1)) is Status.LIVE_CHECK
            and not any(HANDOFF.match(s.strip()) for s in [*wanted[1:], *segments[1:]])):
        wanted.append(f"handoff {date}: {said}")
    edited: list[str] = []
    for i, segment in enumerate(segments):
        if i == at:
            edited.extend(wanted)
        elif keep_recommend or not RECOMMEND.match(segment.strip()):
            edited.append(segment)
    return SEPARATOR.join(edited).rstrip() + (f"{SEPARATOR}{claim.group(0)}" if claim else "")


def _delete(line: str, *, who: str, date: str, payload: dict) -> None:
    return None


def _edit_task(line: str, *, who: str, date: str, payload: dict) -> str:
    """Change title and brief pointer, preserving identity, status and all other metadata."""
    match = TITLE.match(line)
    if match is None:
        raise WorkRefused(Reason.GRAMMAR_INVALID, "the row has no title")
    title = str(payload["title"])
    edited = line[:match.start(1)] + title + line[match.end(1):]
    segments = [part for part in split_segments(edited) if not part.strip().startswith("brief:")]
    segments.insert(1, f"brief: `{payload['brief']}`")
    return SEPARATOR.join(segments)


def _assign(line: str, *, who: str, date: str, payload: dict) -> str:
    """Drop any ``assignee:`` segment; with ``payload["assignee"]`` (a token), set one before the status."""

    token = payload.get("assignee")
    if token is not None and not ASSIGNEE.match(f"assignee: persona:{token}"):
        raise WorkRefused(Reason.INVALID, "payload.assignee is a persona token [A-Za-z0-9_.-]+")
    segments = [s for s in split_segments(line) if not s.strip().startswith("assignee:")]
    if token is not None:
        at = next((i for i, s in enumerate(segments) if i and STATUS.match(s.strip())), len(segments))
        segments.insert(at, f"assignee: persona:{token}")
    return SEPARATOR.join(segments).rstrip()


def _set_skills(line: str, *, who: str, date: str, payload: dict) -> str:
    """Drop any ``skills:`` segment; with a non-empty ``payload["skills"]``, set one after ``assignee:``
    (else right after the title)."""

    skills = list(dict.fromkeys(str(s) for s in payload.get("skills") or ()))
    if any(not SKILL_SLUG.match(skill) for skill in skills):
        raise WorkRefused(Reason.INVALID, "payload.skills are slugs [A-Za-z0-9_./-]+")
    segments = [s for s in split_segments(line) if not s.strip().startswith("skills:")]
    if skills:
        at = next((i + 1 for i, s in enumerate(segments) if i and ASSIGNEE.match(s.strip())), 1)
        segments.insert(at, "skills: " + ", ".join(f"`{skill}`" for skill in skills))
    return SEPARATOR.join(segments).rstrip()


def _set_group(line: str, *, who: str, date: str, payload: dict) -> str:
    """Drop any ``group:`` segment; with ``payload["group"]`` (a slug), set one first after the bold lead."""

    group = payload.get("group")
    if group is not None and not GROUP_SLUG.match(str(group)):
        raise WorkRefused(Reason.INVALID, "payload.group is a slug [a-z0-9][a-z0-9.-]*")
    segments = [s for i, s in enumerate(split_segments(line)) if not (i and s.strip().startswith("group:"))]
    if group is not None:
        segments.insert(1, f"group: {group}")
    return SEPARATOR.join(segments).rstrip()


def _answer_line(line: str, *, who: str, date: str, payload: dict) -> str:
    """An owner decision answered (RT-WORK-ANSWER-VERB): ``RULED <date>: owner — <answer>`` inserted before the
    status, the status replaced by ``READY <date>`` and its ``Recommend:`` dropped, the claim (if any) kept.
    A row that is neither ``DECISION <date>`` nor ``BLOCKED <date>: owner decision`` refuses ``invalid``."""

    answer = segment_text(str(payload.get("answer") or ""), limit=900)
    if not answer:
        raise WorkRefused(Reason.INVALID, "payload.answer is the owner's answer, one non-empty line")
    claim = claim_mark(line)
    segments = split_segments(_release(line, who=who, date=date, payload={}))
    at = next((i for i, s in enumerate(segments) if i and STATUS.match(s.strip())), None)
    status = STATUS.match(segments[at].strip()) if at is not None else None
    if status is None or not asks_owner(Status(status.group(1)), status.group(3)):
        raise WorkRefused(Reason.INVALID, "the row is not a DECISION, nor BLOCKED on an owner decision")
    edited = [*segments[:at], f"RULED {date}: owner — {answer}", f"READY {date}"]
    edited += [s for s in segments[at + 1:] if not RECOMMEND.match(s.strip())]
    return SEPARATOR.join(edited).rstrip() + (f"{SEPARATOR}{claim.group(0)}" if claim else "")


def _append(line: str, *, who: str, date: str, payload: dict) -> str:
    raise WorkRefused(Reason.INVALID, "APPEND is not a line edit; the caller appends payload.row under the note's last heading")


def _close_line(line: str, *, who: str, date: str, payload: dict) -> str:
    """The archived line: the claim mark removed, the status (and any ``Recommend:`` after it) replaced in place
    by ONE outcome segment, an optional ``result:`` record appended (plan D3).

    ``payload``: ``outcome`` (``DONE`` / ``REFUTED`` / ``CLOSED``), ``commit`` (7–40 hex or ``here``; DONE /
    REFUTED), ``words`` (CLOSED: the owner's words), ``result`` (one line, ≤ 300 after :func:`segment_text`),
    ``date`` (the close date; default today), ``repo`` (the sibling repository the commit lives in; written as an
    ``outcome repo: <repo>`` segment right after the outcome).
    """

    kind = str(payload.get("outcome") or "")
    if kind not in OutcomeKind.__members__:
        raise WorkRefused(Reason.INVALID, "payload.outcome is DONE | REFUTED | CLOSED")
    when = str(payload.get("date") or date)
    outcome = (Outcome(OutcomeKind.CLOSED, when, words=str(payload.get("words") or "").strip())
               if kind == OutcomeKind.CLOSED.name else Outcome(OutcomeKind(kind), when, commit=str(payload.get("commit") or "")))
    if parse_outcome(outcome.render()) != outcome:
        raise WorkRefused(Reason.INVALID, f"not an outcome: {outcome.render()!r}")
    segments = split_segments(_release(line, who=who, date=date, payload={}))
    at = next((i for i, s in enumerate(segments) if i and STATUS.match(s.strip())), None)
    if at is None:
        raise WorkRefused(Reason.GRAMMAR_INVALID, "the row has no status segment to replace")
    repo = str(payload.get("repo") or "")
    rendered = outcome.render() + (f"{SEPARATOR}outcome repo: {repo}" if repo else "")
    if repo and not OUTCOME_REPO.match(f"outcome repo: {repo}"):
        raise WorkRefused(Reason.INVALID, f"not a repository name: {repo!r}")
    kept = [rendered if i == at else s for i, s in enumerate(segments)
            if i == at or not (i > at and RECOMMEND.match(s.strip()))]
    result = segment_text(str(payload.get("result") or ""), limit=RESULT_LIMIT)
    return SEPARATOR.join(kept).rstrip() + (f"{SEPARATOR}result: {result}" if result else "")


def _not_a_line_edit(line: str, *, who: str, date: str, payload: dict) -> str:
    raise WorkRefused(Reason.INVALID, "chat_turns_appended edits no row; the writer appends the chat logs")


_EDITS: dict[Op, Callable[..., str | None]] = {
    Op.CLAIM: _claim_line,
    Op.RELEASE: _release,
    Op.SET_STATUS: _set_status,
    Op.EDIT: _edit_task,
    Op.DELETE: _delete,
    Op.APPEND: _append,
    Op.ASSIGN: _assign,
    Op.SET_SKILLS: _set_skills,
    Op.SET_GROUP: _set_group,
    Op.ANSWER: _answer_line,
    Op.CLOSE: _close_line,
    Op.CHAT_TURNS_APPENDED: _not_a_line_edit,
}


def apply(line: str, op: Op, *, who: str, date: str, payload: dict) -> str | None:
    """The row line after ``op`` (None for DELETE: the caller drops the line).

    A row that was canonical stays canonical: an edit that would leave a grammar defect is
    refused ``grammar_invalid`` instead of written.
    """

    if not _WHO.match(who):
        raise WorkRefused(Reason.INVALID, "who is a non-empty token with no `*`")
    edited = _EDITS[Op(op)](line, who=who, date=date, payload=payload)
    archived = Op(op) is Op.CLOSE
    if edited is not None and not row_defects(line) and row_defects(edited, archived=archived):
        raise WorkRefused(Reason.GRAMMAR_INVALID, "; ".join(row_defects(edited, archived=archived)))
    return edited

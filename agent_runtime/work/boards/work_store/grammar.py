"""The work-queue row grammar — the Python twin of the launcher's ``WorkQueueRowParser``.

Grammar home: ``Harness_Brain/30 — Decisions/0011 — One brain per repo, one Mission Control queue
in the launcher.md`` § Row grammar (with its 2026-10-18 Work W1, 2026-10-19 p10-work S1 ``skills:``
and 2026-11-02 ``group:`` amendments). The regexes are the
vault lint's (``tests/tooling/test_work_queue_row_grammar.py``) and the two are proven to agree on
the shared fixtures (``tests/fixtures/work_queue/``) by
``tests/agent_runtime/work_store/test_grammar.py::test_the_twin_agrees_with_the_lint_on_every_fixture_row``.

A row is ONE physical line, ``- **`<ID>` — <title>** · <segment> · …``; segments split on `` · ``
outside code spans. :func:`apply` is the pure one-line edit every write-back is (plan
``work-on-markdown-2026-10-18.md`` §5): a row is found by ID and edited alone, never text-merged.

Closed rows are ARCHIVED, not deleted (RT-QUEUE-ARCHIVE-GRAMMAR; launcher plan
``EterniaLauncher/docs/mission_control/subsystems/QUEUE_CLOSED_ROW_ARCHIVE_2026-11-02.md`` D1–D3): a
``type: queue-archive`` note (:func:`is_queue_archive`) under ``<brain>/80 — Archive/Queues/[<domain>/]<queue stem>-<YYYY-MM>.md``
holds rows whose status was replaced by ONE outcome segment — ``DONE <date> <commit>``,
``REFUTED <date> <commit>`` (``<commit>`` 7–40 lowercase hex, or ``here``) or ``CLOSED <date>: owner — <words>``
— with optional ``result: <line>`` (≤ 300) and ``review: <words>`` records after it. ``Op.CLOSE`` renders
the archived line (:func:`_close_line`); :func:`archive_note_for` names its month file.
"""

from __future__ import annotations

import base64
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, tzinfo
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any

from agent_runtime.work.boards.work_store.models import PERSONA_PREFIX, Domain
from agent_runtime.work.boards.work_store.queue_notes import queue_dir_of
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "policy"
__all__ = [
    "ARCHIVE_DIR",
    "BODY_REQUIRED",
    "OUTCOME_REPO",
    "STARTABLE",
    "STATUS_WORDS",
    "Assignee",
    "Claim",
    "Op",
    "Outcome",
    "OutcomeKind",
    "Row",
    "RowRef",
    "Status",
    "apply",
    "archive_note_for",
    "archive_note_text",
    "asks_owner",
    "domain_of",
    "find",
    "is_queue",
    "is_queue_archive",
    "mint_id",
    "parse_note",
    "parse_outcome",
    "parse_row",
    "render_status",
    "requires_hosts",
    "row_defects",
    "segment_text",
    "split_segments",
]

ROW = re.compile(r"^\s*- (?:\[[ xX]\] )?\*\*")
ROW_ID = re.compile(r"^- \*\*`([^`]*)` — ")
ID_SHAPE = re.compile(r"^[A-Z0-9][A-Z0-9._-]*$")
STATUS = re.compile(r"^(READY|BLOCKED|DEFERRED|NEEDS PLAN|LIVE CHECK|DECISION) (\d{4}-\d{2}-\d{2})(?::\s*(.*))?$", re.DOTALL)
RULED = re.compile(r"^RULED \d{4}-\d{2}-\d{2}\b")
RETIRED = re.compile(r"^(VERDICT|DESIGN|OWNER|PLAN|VERIFY)\b")
#: A handoff that says something: ``handoff <date>: <words>``, a lane name allowed between the date and the colon.
#: The launcher parser's ``_handoff`` and the backend lint's ``_HANDOFF`` are the same pattern.
HANDOFF = re.compile(r"^handoff \d{4}-\d{2}-\d{2}\b[^:]*:\s*\S")
#: A LIVE CHECK row says why its builder could not read it live (RT-QUEUE-LIVE-CHECK-NEEDS-HANDOFF; owner
#: 2026-11-12, "yes" to a check for it; the rule is ``EterniaLauncher/docs/agent_context/WORK_TRACKING.md``,
#: "The lane that builds or fixes a thing reads it live itself before it reports").
LIVE_CHECK_NEEDS_HANDOFF = ("LIVE CHECK NEEDS HANDOFF: add ` · handoff <date>: <why the lane that built it could not "
                            "read it live>`")
ASSIGNEE = re.compile(r"^assignee: persona:([A-Za-z0-9_.-]+)$")
SKILLS = re.compile(r"^skills: `[A-Za-z0-9_./-]+`(?:, `[A-Za-z0-9_./-]+`)*$")
SKILL_SLUG = re.compile(r"^[A-Za-z0-9_./-]+$")
#: ``group: <slug>`` — the feature a row belongs to (launcher plan QUEUE_ROW_GROUPS_2026-11-01 D1): one bare
#: lowercase slug, so it is never an ID and never a pointer.
GROUP = re.compile(r"^group: ([a-z0-9][a-z0-9.-]*)$")
GROUP_SLUG = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
#: ``task: <slug>`` — the row IS the task of that slug, the plain-English parent of every row whose ``group:`` is the
#: slug or a dotted ``<slug>.<sub>`` under it (launcher plan QUEUE_TASKS_AND_SUBTASKS_2026-11-09 D1); same slug shape.
TASK = re.compile(r"^task: ([a-z0-9][a-z0-9.-]*)$")
WORK_ID = re.compile(r"^WORK-[A-Z2-7]{6}$")
TAKEN = re.compile(r"\*\*TAKEN (\d{4}-\d{2}-\d{2}) ([^*]+?)\*\*")
#: A lane claim's ``<who>``: ``<lane>[ on <machine>][ as <git account>][ in <worktree>]``. The account may
#: hold spaces (``as Maximus Shaban``): it spans to `` in <worktree>`` or the end (RT-WORK-GRAMMAR-CLAIM-ACCOUNT-SPACES).
CLAIM_WHO = re.compile(r"^(.+?)(?: on (\S+))?(?: as (.+?))?(?: in (\S+))?$")
#: The first claim date that must name its machine (launcher ADR 0025's 2026-10-26 amendment).
PLACE_REQUIRED_FROM = "2026-10-27"
#: ``REQUIRES <host>[, <host>…]`` — the OS a row must be worked on; a record, never a status.
REQUIRES = re.compile(r"^REQUIRES(?:\s+(.*))?$", re.DOTALL)
HOSTS = ("windows", "macos", "linux")
RECOMMEND = re.compile(r"^Recommend:\s*(.*)$", re.DOTALL)
#: The title spans code spans whole: a title quoting ``**…**`` in backticks is not cut at its stars.
TITLE = re.compile(r"^\s*- (?:\[[ xX]\] )?\*\*`[^`]*` — ((?:`[^`]*`|[^`])*?)\*\*")
CODE_SPAN = re.compile(r"`([^`]+)`")
#: A claim and the separator that set it off, as :func:`apply` removes it.
_CLAIM_SEGMENT = re.compile(r"(?: · | )?\*\*TAKEN \d{4}-\d{2}-\d{2} [^*]+?\*\*")
_WHO = re.compile(r"^[^*\s][^*]*$")
_SEGMENT_FORBIDDEN = re.compile(r"[`*·]")

#: A segment opening an outcome word and a date — the outcome FAMILY, well-formed or not.
OUTCOME_OPEN = re.compile(r"^(?:DONE|REFUTED|CLOSED) \d{4}-\d{2}-\d{2}\b")
OUTCOME = re.compile(r"^(DONE|REFUTED) (\d{4}-\d{2}-\d{2}) ([0-9a-f]{7,40}|here)$")
CLOSED_OUTCOME = re.compile(r"^CLOSED (\d{4}-\d{2}-\d{2}):\s*owner — (.+)$", re.DOTALL)
#: The record naming the repository an archived row's outcome commit lives in, when it is not this one
#: (``close --done <repo>@<sha>``, FH-CLOSE-TAKES-A-SIBLING-REPO-OUTCOME). A segment beside the outcome, never part
#: of it: the outcome token is read by this grammar, the guard's twin and the launcher's row parser alike.
OUTCOME_REPO = re.compile(r"^outcome repo: ([A-Za-z0-9._-]+)$")
#: The longest ``result:`` record an archived row carries.
RESULT_LIMIT = 300
#: Where a brain's closed rows live, beside its queue directory (plan D1).
ARCHIVE_DIR = "80 — Archive/Queues"
BLOCKED_REASONS = ("owner decision", "owner sitting", "backend", "hermes", "launcher", "upstream", "another lane")
OWNER_DECISION = BLOCKED_REASONS[0]
SEPARATOR = " · "


class Status(StrEnum):
    READY = "READY"
    BLOCKED = "BLOCKED"
    DEFERRED = "DEFERRED"
    NEEDS_PLAN = "NEEDS PLAN"
    #: Everything on the row is built; what is left is driving the app and reading the result. Startable.
    LIVE_CHECK = "LIVE CHECK"
    #: The row waits on the owner's answer to the question in its body. Not startable.
    DECISION = "DECISION"


#: The statuses an agent can start work on (launcher ``tool/queue/queue_wake.dart::isStartable``): a task with one
#: such subtask is READY. Every other status waits (BLOCKED, DECISION) or is parked (DEFERRED).
STARTABLE = frozenset({Status.READY, Status.NEEDS_PLAN, Status.LIVE_CHECK})
#: The statuses that are nothing without a body, and what the body says.
BODY_REQUIRED = {Status.LIVE_CHECK: "what to drive and what to read", Status.DECISION: "the question"}
#: The status words, as a refusal names them.
STATUS_WORDS = " / ".join(status.value for status in Status)


def asks_owner(status: Status | None, body: str | None) -> bool:
    """Whether a status is a question the owner has not answered: ``DECISION``, or ``BLOCKED`` on ``owner
    decision`` (the earlier spelling, still read)."""

    if status is Status.DECISION:
        return True
    return status is Status.BLOCKED and blocked_reason((body or "").strip()) == OWNER_DECISION


class OutcomeKind(StrEnum):
    DONE = "DONE"
    REFUTED = "REFUTED"
    CLOSED = "CLOSED"


@dataclass(frozen=True)
class Outcome:
    """An archived row's one outcome: ``DONE`` / ``REFUTED`` with a commit (or ``here``), ``CLOSED`` with words."""

    kind: OutcomeKind
    date: str
    commit: str | None = None
    words: str | None = None

    def render(self) -> str:
        if self.kind is OutcomeKind.CLOSED:
            return f"CLOSED {self.date}: owner — {self.words}"
        return f"{self.kind.value} {self.date} {self.commit}"


def parse_outcome(segment: str) -> Outcome | None:
    """``segment`` as an outcome, or None when it is not one or is malformed (a bad sha, no ``owner —``)."""

    closed = CLOSED_OUTCOME.match(segment)
    if closed is not None:
        return Outcome(OutcomeKind.CLOSED, closed.group(1), words=closed.group(2).strip())
    match = OUTCOME.match(segment)
    return Outcome(OutcomeKind(match.group(1)), match.group(2), commit=match.group(3)) if match else None


class Op(StrEnum):
    APPEND = "append"
    CLAIM = "claim"
    RELEASE = "release"
    SET_STATUS = "set_status"
    EDIT = "edit"
    DELETE = "delete"
    ASSIGN = "assign"
    SET_SKILLS = "set_skills"
    SET_GROUP = "set_group"
    #: The owner's answer to an owner decision: a ``RULED`` record before the status, the status READY
    #: (RT-WORK-ANSWER-VERB).
    ANSWER = "answer"
    #: The close: the row moves to its archive month file with ONE outcome segment (RT-QUEUE-ARCHIVE-GRAMMAR).
    CLOSE = "close"
    #: Not a row edit: a workspace's machine-written chat logs (plan project-slots-and-shared-chats §5) —
    #: appended lines, whole files and removed folders under the writer's root, one commit.
    CHAT_TURNS_APPENDED = "chat_turns_appended"


@dataclass(frozen=True)
class RowRef:
    """A task's key on a board: the slot (the workspace's, RT-WS-ABSORB-RETIRE-PROJECT), the note
    (repo-relative, posix) and the row ID."""

    slot: str
    note: str
    id: str

    @property
    def key(self) -> str:
        """The board key the ref addresses: the slot."""
        return self.slot

    def items(self) -> list[str]:
        """The persisted list form: ``[slot, note, id]``."""
        return [self.slot, self.note, self.id]

    @classmethod
    def of(cls, item: Any) -> RowRef | None:
        """A ref from its list form (three strings); None for anything else."""
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            return None
        return cls(*(str(part) for part in item))

    @classmethod
    def from_dict(cls, raw: Any) -> RowRef:
        """A ref from its persisted dict form; a key an older record carried (``project_id``) is not read."""
        return cls(str(raw["slot"]), str(raw["note"]), str(raw["id"]))


@dataclass(frozen=True)
class Claim:
    date: str
    who: str

    @property
    def persona_instance_id(self) -> str | None:
        return self.who[len(PERSONA_PREFIX):] if self.who.startswith(PERSONA_PREFIX) else None

    @property
    def machine(self) -> str | None:
        """The ``on <machine>`` part of a lane claim, or None when the mark leaves it out."""
        match = CLAIM_WHO.match(self.who)
        return match.group(2) if match else None

    @property
    def missing_place(self) -> bool:
        """A lane claim from :data:`PLACE_REQUIRED_FROM` on with no ``on <machine>`` (persona claims exempt)."""
        return self.persona_instance_id is None and self.machine is None and self.date >= PLACE_REQUIRED_FROM


@dataclass(frozen=True)
class Assignee:
    """``assignee: persona:<token>`` — a persona instance id or a persona id (resolved by W2)."""

    token: str


@dataclass(frozen=True)
class Row:
    ref: RowRef
    title: str
    status: Status | None
    status_date: str | None
    status_body: str
    recommend: str | None
    assignee: Assignee | None
    taken: Claim | None
    rulings: tuple[str, ...]
    pointers: tuple[str, ...]
    segments: tuple[str, ...]
    heading: str
    line_no: int
    raw: str
    defects: tuple[str, ...] = ()
    #: The skills the row lends whoever works it (``skills:`` segment); never a pointer.
    skills: tuple[str, ...] = ()
    #: The hosts the row's ``REQUIRES`` segment names, in order; empty when it runs anywhere.
    requires: tuple[str, ...] = ()
    #: The feature the row belongs to (``group:`` segment); None when it names none.
    group: str | None = None
    #: The slug this row is the TASK of (``task:`` segment); None on a subtask or an untasked row.
    task: str | None = None
    #: An archived row's one outcome (None on a live row, or when it has none or several).
    outcome: Outcome | None = None
    #: An archived row's ``result:`` / ``review:`` records.
    result: str | None = None
    review: str | None = None


def domain_of(row: Row) -> Domain:
    """The row's batching key (dispatcher plan §3.1): its slot, note and queue heading."""
    return Domain(row.ref.slot, row.ref.note, row.heading)


def split_segments(line: str) -> list[str]:
    """The `` · ``-separated segments of ``line``, never splitting inside a code span.

    Split on backticks: an even-numbered piece is outside every code span, and `` · `` holds no
    backtick, so it splits only there. One ``str.split`` per piece instead of a Python loop per
    character (FH-PREPUSH-GATES-OVER-BUDGET): the sibling brains' ~17,000 live and archived rows
    took 7.4 s of the prepush gates step at load ~40 through the per-character loop."""
    out = [""]
    for index, piece in enumerate(line.split("`")):
        tick = "`" if index else ""
        if index % 2:
            out[-1] += tick + piece
            continue
        first, *rest = piece.split(SEPARATOR)
        out[-1] += tick + first
        out.extend(rest)
    return out


def requires_hosts(segment: str) -> tuple[str, ...] | None:
    """The hosts of a ``REQUIRES`` segment, or None when it names none, an unknown one, or one twice."""
    match = REQUIRES.match(segment)
    if match is None:
        return None
    hosts = [part.strip() for part in (match.group(1) or "").split(",")]
    if any(host not in HOSTS for host in hosts) or len(set(hosts)) != len(hosts):
        return None
    return tuple(hosts)


def blocked_reason(body: str) -> str | None:
    for reason in BLOCKED_REASONS:
        if body == reason or any(body.startswith(reason + c) for c in " :(,"):
            return reason
    return None


# ── defects (the lint's checks, the lint's words) ───────────────────────────


def _lead_defects(line: str) -> list[str]:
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
    lead = line.index("**")
    if line.find("**", lead + 2) == -1:
        defects.append("the bold lead does not close on this line")
    return defects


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


# ── the waits: field (FH-QUEUE-WAITS-FIELD; launcher ``tool/queue/queue_waits.dart``) ──────────────────────────

#: The events a row may wait for, beside a row ID — the launcher's ``kWaitEvents``; a new one is added in all three
#: brains in the same change.
WAIT_EVENTS = frozenset({"mac-sitting", "phone-sitting", "v0.1", "android-box", "stripe-enrol", "owner-ruling"})
WAITS_PREFIX = "waits:"
_ROW_ENTRY = re.compile(r"^(?:(launcher|hermes|backend)\s+)?`([A-Z0-9][A-Z0-9._-]*)`$")
_JOINER = re.compile(r"\s*,\s*|\s+and\s+")


@dataclass(frozen=True)
class WaitTarget:
    """One entry: a row ``row_id`` of ``brain``, or an ``event``."""

    row_id: str | None = None
    brain: str | None = None
    event: str | None = None


def parse_waits(body: str, own: str) -> tuple[list[WaitTarget], str | None]:
    """``(targets, problem)`` of a ``waits:`` segment's body read for a row of brain ``own``; a problem empties the
    targets."""

    text = body.strip()
    if not text:
        return [], "WAITS FIELD NAMES NOTHING"
    targets: list[WaitTarget] = []
    for entry in _JOINER.split(text):
        if entry in WAIT_EVENTS:
            targets.append(WaitTarget(event=entry))
            continue
        match = _ROW_ENTRY.match(entry)
        # MUTATION: accept any entry here and test_an_unknown_event_or_a_bare_word_is_a_problem reds.
        if match is None:
            return [], (f"WAITS FIELD: {entry[:40]!r} is neither a backticked row ID (a brain word may come first) nor "
                        f"an event ({', '.join(sorted(WAIT_EVENTS))})")
        targets.append(WaitTarget(row_id=match.group(2), brain=match.group(1) or own))
    return targets, None


def waits_segment_defects(segments: Iterable[str]) -> list[str]:
    """The grammar's verdict on a row's ``waits:`` segments (the lead excluded): a malformed one, or two."""

    fields = [s for s in segments if s.startswith(WAITS_PREFIX)]
    defects = [problem for s in fields if (problem := parse_waits(s[len(WAITS_PREFIX):], "hermes")[1])]
    if len(fields) > 1:
        defects.append("2 waits segments; at most one")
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


def row_defects(line: str, *, archived: bool = False) -> list[str]:
    """Every grammar defect of one row line (empty when the row is canonical) — the lint's verdict.

    ``archived``: the line is from a ``type: queue-archive`` note, so an outcome replaces the status.
    """

    segments = [s.strip() for s in split_segments(line)]
    status = [] if archived else _status_defects(segments)
    return (_lead_defects(line) + status + _segment_defects(segments) + _outcome_defects(segments, line, archived=archived)
            + _claim_defects(line))


# ── parse ────────────────────────────────────────────────────────────────────


def parse_row(line: str, *, slot: str, note: str, line_no: int, heading: str = "",
              archived: bool = False) -> Row | None:
    """The row on ``line``, or None when the line is not a row. A defective row still parses."""

    if not ROW.match(line):
        return None
    segments = tuple(s.strip() for s in split_segments(line))
    id_match = re.search(r"\*\*`([^`]*)` — ", line)
    title = TITLE.match(line)
    statuses = [m for m in map(STATUS.match, segments[1:]) if m]
    status = statuses[0] if statuses else None
    recommend = next((m.group(1).strip() for m in map(RECOMMEND.match, segments[1:]) if m), None)
    assignee = next((Assignee(m.group(1)) for m in map(ASSIGNEE.match, segments[1:]) if m), None)
    lent = next((s for s in segments[1:] if SKILLS.match(s)), None)
    hosts = next((h for h in map(requires_hosts, segments[1:]) if h is not None), ())
    group = next((m.group(1) for m in map(GROUP.match, segments[1:]) if m), None)
    task = next((m.group(1) for m in map(TASK.match, segments[1:]) if m), None)
    taken = claim_mark(line)
    outcomes = [o for o in map(parse_outcome, (s for s in segments[1:] if OUTCOME_OPEN.match(s)))]
    result = next((s[len("result:"):].strip() for s in segments[1:] if s.startswith("result:")), None)
    review = next((s[len("review:"):].strip() for s in segments[1:] if s.startswith("review:")), None)
    return Row(
        ref=RowRef(slot, note, id_match.group(1) if id_match else ""),
        title=title.group(1).strip() if title else "",
        status=Status(status.group(1)) if status else None,
        status_date=status.group(2) if status else None,
        status_body=(status.group(3) or "").strip() if status else "",
        recommend=recommend,
        assignee=assignee,
        taken=Claim(taken.group(1), taken.group(2).strip()) if taken else None,
        rulings=tuple(s for s in segments[1:] if s.startswith("RULED")),
        pointers=tuple(span for s in segments[1:] if not s.startswith("skills:") for span in CODE_SPAN.findall(s)),
        segments=segments,
        heading=heading,
        line_no=line_no,
        raw=line,
        defects=tuple(row_defects(line, archived=archived)),
        skills=tuple(CODE_SPAN.findall(lent)) if lent else (),
        requires=hosts,
        group=group,
        task=task,
        outcome=outcomes[0] if len(outcomes) == 1 else None,
        result=result[:RESULT_LIMIT] if result is not None else None,
        review=review,
    )


def _continues(following: str) -> bool:
    return bool(following.strip()) and following[:1].isspace() and not following.lstrip().startswith(("- ", "#"))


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


def parse_note(text: str, *, slot: str, note: str, archived: bool | None = None) -> list[Row]:
    """Every row of one queue note, each with the ``##``/``###`` heading it sits under.

    ``archived`` (default: read off the note's frontmatter) parses the rows under the archive grammar.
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
        row = parse_row(line, slot=slot, note=note, line_no=i + 1, heading=heading, archived=archived)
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


def find(rows: Iterable[Row], row_id: str) -> Row | None:
    return next((row for row in rows if row.ref.id == row_id), None)


# ── write: the one-line edit ─────────────────────────────────────────────────


def render_status(status: Status, date: str, body: str = "") -> str:
    return f"{status.value} {date}" + (f": {body}" if body else "")


def segment_text(value: str, limit: int = 300) -> str:
    """One grammar-safe segment text: no code span, bold or separator can leak into the row."""

    return " ".join(_SEGMENT_FORBIDDEN.sub("-", str(value or "")).split())[:limit]


def local_day(moment: datetime, zone: tzinfo | None = None) -> str:
    """The calendar day a row write stamps: ``moment`` on THIS machine's clock, never UTC's
    (RT-WORK-DATES-LOCAL-DAY — a 22:53 EST move wrote tomorrow's UTC date). A naive moment is local already.
    ``zone`` stands in for the machine's zone (None = the process's own), so a check can pin one on any OS."""

    return (moment.astimezone(zone) if moment.tzinfo is not None else moment).date().isoformat()


def mint_id(rand: bytes | None = None) -> str:
    """``WORK-`` + six base32 characters; a collision is the writer's ``id_exists``, never a retry here."""

    return "WORK-" + base64.b32encode(rand or os.urandom(5)).decode()[:6]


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

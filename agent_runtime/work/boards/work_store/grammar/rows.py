"""The work-queue row grammar — the Python twin of the launcher's ``WorkQueueRowParser``.

Grammar home: ``Harness_Brain/30 — Decisions/0011 — One brain per repo, one Mission Control queue
in the launcher.md`` § Row grammar (with its 2026-10-18 Work W1, 2026-10-19 p10-work S1 ``skills:``
and 2026-11-02 ``group:`` amendments). The regexes are the
vault lint's (``tests/tooling/test_work_queue_row_grammar.py``) and the two are proven to agree on
the shared fixtures (``tests/fixtures/work_queue/``) by
``tests/agent_runtime/work_store/test_grammar.py::test_the_twin_agrees_with_the_lint_on_every_fixture_row``.

This module is the row's words, patterns and types: the constants and regexes, ``Status``, ``Outcome``, ``Row`` and the
small readers and renderers over them.
"""

from __future__ import annotations

import base64
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, tzinfo
from enum import StrEnum
from typing import Any

from agent_runtime.work.boards.work_store.models import PERSONA_PREFIX

__layer__ = "policy"
__all__ = [
    "ARCHIVE_DIR",
    "ASSIGNEE",
    "Assignee",
    "BLOCKED_REASONS",
    "BODY_REQUIRED",
    "CLAIM_WHO",
    "CLOSED_OUTCOME",
    "CODE_SPAN",
    "Claim",
    "GROUP",
    "GROUP_SLUG",
    "HANDOFF",
    "HOSTS",
    "ID_SHAPE",
    "LIVE_CHECK_NEEDS_HANDOFF",
    "OUTCOME",
    "OUTCOME_OPEN",
    "OUTCOME_REPO",
    "OWNER_DECISION",
    "Op",
    "Outcome",
    "OutcomeKind",
    "PLACE_REQUIRED_FROM",
    "RECOMMEND",
    "REQUIRES",
    "RESULT_LIMIT",
    "RETIRED",
    "ROW",
    "ROW_ID",
    "RULED",
    "Row",
    "RowRef",
    "SEPARATOR",
    "SKILLS",
    "SKILL_SLUG",
    "STARTABLE",
    "STATUS",
    "STATUS_WORDS",
    "Status",
    "TAKEN",
    "TASK",
    "TITLE",
    "WORK_ID",
    "asks_owner",
    "blocked_reason",
    "find",
    "local_day",
    "mint_id",
    "parse_outcome",
    "render_status",
    "requires_hosts",
    "segment_text",
    "row_segments",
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
#: A lane claim's ``<who>``: ``<lane>[ on <machine>][ as <git account>][ in <worktree>][ at <branch>]``. The account may
#: hold spaces (``as Maximus Shaban``): it spans to `` in <worktree>`` or the end (RT-WORK-GRAMMAR-CLAIM-ACCOUNT-SPACES).
#: ``at <branch>`` is a batch lane's: an agent's claim of a task's row (``persona:<id> on <machine> at q/<task>/<row>``).
CLAIM_WHO = re.compile(r"^(.+?)(?: on (\S+))?(?: as (.+?))?(?: in (\S+))?(?: at (\S+))?$")
#: The first claim date that must name its machine (launcher ADR 0025's 2026-10-26 amendment).
PLACE_REQUIRED_FROM = "2026-10-27"
#: ``REQUIRES <host>[, <host>…]`` — the OS a row must be worked on; a record, never a status.
REQUIRES = re.compile(r"^REQUIRES(?:\s+(.*))?$", re.DOTALL)
HOSTS = ("windows", "macos", "linux")
RECOMMEND = re.compile(r"^Recommend:\s*(.*)$", re.DOTALL)
#: How every segment the grammar gives a meaning opens; any other is prose, and no pattern above or below is tried
#: on it. A new segment word is added here too.
MARKED = re.compile(r"READY |BLOCKED |DEFERRED |NEEDS PLAN |LIVE CHECK |DECISION |RULED|VERDICT|DESIGN|OWNER|PLAN|VERIFY"
                    r"|handoff |assignee:|skills:|group:|task:|REQUIRES|Recommend:|DONE |REFUTED |CLOSED |result:|review:"
                    r"|waits:")
#: The title spans code spans whole: a title quoting ``**…**`` in backticks is not cut at its stars.
TITLE = re.compile(r"^\s*- (?:\[[ xX]\] )?\*\*`[^`]*` — ((?:`[^`]*`|[^`])*?)\*\*")
CODE_SPAN = re.compile(r"`([^`]+)`")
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
    #: The owner's answer to an owner decision: a ``RULED`` record before the status, the status READY
    #: (RT-WORK-ANSWER-VERB).
    ANSWER = "answer"
    #: The close: the row moves to its archive month file with ONE outcome segment (RT-QUEUE-ARCHIVE-GRAMMAR).
    CLOSE = "close"
    #: Not a row edit: a workspace's machine-written chat logs (02-runtime-data-and-shapes § Shared workspace chats) —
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
    def claimant(self) -> str:
        """Who holds the row, without its place: ``persona:<id>`` of ``persona:<id> on <machine>``, or a lane."""
        match = CLAIM_WHO.match(self.who)
        return match.group(1) if match else self.who

    @property
    def persona_instance_id(self) -> str | None:
        claimant = self.claimant
        return claimant[len(PERSONA_PREFIX):] if claimant.startswith(PERSONA_PREFIX) else None

    @property
    def machine(self) -> str | None:
        """The ``on <machine>`` part of a lane claim, or None when the mark leaves it out."""
        match = CLAIM_WHO.match(self.who)
        return match.group(2) if match else None

    @property
    def branch(self) -> str | None:
        """The ``at <branch>`` of a batch lane's claim (``q/<task>/<row>``), or None."""
        match = CLAIM_WHO.match(self.who)
        return match.group(5) if match else None

    @property
    def place(self) -> str:
        """The claim without its ``at <branch>``: who holds the row, and where."""
        return self.who.removesuffix(f" at {self.branch}")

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



def split_segments(line: str) -> list[str]:
    """The `` · ``-separated segments of ``line``, never splitting inside a code span.

    Split on the separator, then join again what opened inside a code span: a separator is outside one when the
    backticks before it are even in number. No Python loop per character or per backtick
    (FH-PREPUSH-GATES-OVER-BUDGET): a task list reads every closed row of a workspace's brains, 10,000 and more."""
    out: list[str] = []
    inside = False
    for piece in line.split(SEPARATOR):
        if inside:
            out[-1] += SEPARATOR + piece
        else:
            out.append(piece)
        if piece.count("`") % 2:
            inside = not inside
    return out


def row_segments(line: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The stripped segments of ``line``, and its lead with only those that carry a meaning (:data:`MARKED`)."""

    segments = tuple(s.strip() for s in split_segments(line))
    return segments, (segments[0], *(s for s in segments[1:] if MARKED.match(s)))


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


def find(rows: Iterable[Row], row_id: str) -> Row | None:
    return next((row for row in rows if row.ref.id == row_id), None)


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

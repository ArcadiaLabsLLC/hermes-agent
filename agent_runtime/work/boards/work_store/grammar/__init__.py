"""The work-queue row grammar — the Python twin of the launcher's ``WorkQueueRowParser``; this package is its one door.

- ``rows``: the row's words, patterns and types — constants, regexes, ``Status``, ``Outcome``, ``Row`` and the
  small readers over them.
- ``waits``: the ``waits:`` segment grammar — the events a row may wait for and the ``WaitTarget`` it parses to.
- ``defects``: what is wrong with one row line — the vault lint's checks, in the twin (``row_defects``).
- ``notes``: a note's rows parsed, and the queue and archive notes (``parse_note``, ``is_queue``,
  ``archive_note_for``).
- ``edits``: ``apply``, the pure one-line edit every write-back is.
"""

from __future__ import annotations

from agent_runtime.work.boards.work_store.grammar.defects import (
    claim_mark,
    row_defects,
)
from agent_runtime.work.boards.work_store.grammar.edits import (
    apply,
)
from agent_runtime.work.boards.work_store.grammar.notes import (
    archive_note_for,
    archive_note_text,
    is_queue,
    is_queue_archive,
    parse_note,
    parse_row,
)
from agent_runtime.work.boards.work_store.grammar.rows import (
    ARCHIVE_DIR,
    ASSIGNEE,
    BLOCKED_REASONS,
    BODY_REQUIRED,
    CLAIM_WHO,
    GROUP_SLUG,
    HOSTS,
    LIVE_CHECK_NEEDS_HANDOFF,
    OUTCOME_REPO,
    OWNER_DECISION,
    RECOMMEND,
    ROW,
    SEPARATOR,
    STARTABLE,
    STATUS,
    STATUS_WORDS,
    WORK_ID,
    Assignee,
    Claim,
    Op,
    Outcome,
    OutcomeKind,
    Row,
    RowRef,
    Status,
    asks_owner,
    blocked_reason,
    domain_of,
    find,
    local_day,
    mint_id,
    parse_outcome,
    render_status,
    requires_hosts,
    segment_text,
    split_segments,
)
from agent_runtime.work.boards.work_store.grammar.waits import (
    WAIT_EVENTS,
    WAITS_PREFIX,
    WaitTarget,
    parse_waits,
    waits_segment_defects,
)

__layer__ = "policy"
__all__ = [
    "ARCHIVE_DIR",
    "ASSIGNEE",
    "Assignee",
    "BLOCKED_REASONS",
    "BODY_REQUIRED",
    "CLAIM_WHO",
    "Claim",
    "GROUP_SLUG",
    "HOSTS",
    "LIVE_CHECK_NEEDS_HANDOFF",
    "OUTCOME_REPO",
    "OWNER_DECISION",
    "Op",
    "Outcome",
    "OutcomeKind",
    "RECOMMEND",
    "ROW",
    "Row",
    "RowRef",
    "SEPARATOR",
    "STARTABLE",
    "STATUS",
    "STATUS_WORDS",
    "Status",
    "WAITS_PREFIX",
    "WAIT_EVENTS",
    "WORK_ID",
    "WaitTarget",
    "apply",
    "archive_note_for",
    "archive_note_text",
    "asks_owner",
    "blocked_reason",
    "claim_mark",
    "domain_of",
    "find",
    "is_queue",
    "is_queue_archive",
    "local_day",
    "mint_id",
    "parse_note",
    "parse_outcome",
    "parse_row",
    "parse_waits",
    "render_status",
    "requires_hosts",
    "row_defects",
    "segment_text",
    "split_segments",
    "waits_segment_defects",
]

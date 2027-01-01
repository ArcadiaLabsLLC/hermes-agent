"""Every row of this vault's queues is one the Tasks board can read and edit.

The board, its writer and this check read a row with one judge, ``agent_runtime.work.row_defects`` (through
``parse_note``). The rules are shown by the example rows in ``tests/fixtures/work_queue/``, which Eternia and the
backend run their own readers over too, and are told in
``Harness_Brain/30 — Decisions/0011 — One brain per repo, one Mission Control queue in the launcher.md`` § Row grammar.

What one line cannot show is checked here over the vault: an ID is there once, live or closed; a row waits on a row
its brain holds; a waiting row names its wait; every row is under a task; a plan row names its group; an archive note
sits in ``80 — Archive/Queues/`` and names its month.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pytest

from agent_runtime.work import Row, Status, is_queue, is_queue_archive, parse_note

pytestmark = pytest.mark.gate

REPO = Path(__file__).resolve().parents[2]
BRAIN = REPO / "Harness_Brain"
ARCHIVE = BRAIN / "80 — Archive" / "Queues"
ARCHIVE_NAME = re.compile(r"^(.+)-(\d{4}-\d{2})\.md$")


FIXTURES = REPO / "tests" / "fixtures" / "work_queue"


def _examples(name: str) -> list[Row]:
    return parse_note((FIXTURES / name).read_text(encoding="utf-8"), slot="fx", note=name)


def test_the_shared_examples_pass_and_fail_as_their_file_says() -> None:
    """The examples ARE the row format: each reader, here and in the other two repositories, answers them alike, and
    knows no status, reason, host or event that no accepted example shows."""

    from agent_runtime.work.boards.work_store.grammar import BLOCKED_REASONS, HOSTS, WAIT_EVENTS, blocked_reason
    from agent_runtime.work.boards.work_store.waits import waits_of

    good = _examples("grammar_valid.md") + _examples("grammar_tasks.md")
    refused = [row.raw for row in good + _examples("archive_valid.md") + _examples("archive_live_overlap.md")
               if row.defects]
    broken = _examples("grammar_defects.md") + _examples("archive_defects.md")
    ids = [row.ref.id for row in broken]
    accepted = [row.raw for row in broken if not row.defects and ids.count(row.ref.id) == 1]
    assert (refused, accepted) == ([], []) and len(good) >= 40 and len(broken) >= 60
    assert {row.status for row in good} == set(Status)
    assert {blocked_reason(row.status_body) for row in good if row.status is Status.BLOCKED} == set(BLOCKED_REASONS)
    assert {host for row in good for host in row.requires} == set(HOSTS)
    assert {wait.event for row in good for wait in waits_of(row, "hermes") or () if wait.event} == WAIT_EVENTS


@cache
def _rows(archived: bool = False) -> list[Row]:
    """Every row of the vault's queue notes, or of its archive notes."""

    kind = is_queue_archive if archived else is_queue
    return [row for path in sorted(BRAIN.rglob("*.md")) if kind(text := path.read_text(encoding="utf-8"))
            for row in parse_note(text, slot="hermes", note=path.relative_to(REPO).as_posix())]


def _at(row: Row) -> str:
    return f"{row.ref.note}:{row.line_no}  {row.ref.id}"


def test_every_row_is_one_the_board_can_read_and_edit() -> None:
    """An ID is there once, over the live and the closed rows: a close moves a row, it never copies it."""

    live, closed = _rows(), _rows(archived=True)
    assert live and closed, "the vault's queues are not where the walk looks"
    bad = [f"{_at(row)}: {defect}" for row in (*live, *closed) for defect in row.defects]
    seen: dict[str, Row] = {}
    for row in (*live, *closed):
        if (first := seen.setdefault(row.ref.id, row)) is not row:
            bad.append(f"{_at(row)}: the ID is also at {_at(first)}")
    assert not bad, "\n".join(bad)


def listed_dangling(rows, live: set[str], siblings: dict[str, set[str]]) -> list[str]:
    """Rows of ``rows`` whose block lists a row its brain does not hold, each entry read in ITS brain
    (``wake.blockers_of``): a hermes entry must be a live row here; a launcher / backend entry must be a row
    (live or archived) in that brain when ``siblings`` holds it."""

    from agent_runtime.work import blockers_of

    return [
        f"{row.ref.note}:{row.line_no}: `{row.ref.id}` waits on {brain} `{blocker}`, which no {brain} queue holds"
        for row in rows
        for blocker, brain in blockers_of(row.status_body)
        if (brain == "hermes" and blocker not in live)
        or (brain != "hermes" and brain in siblings and blocker not in siblings[brain])
    ]


def test_a_list_names_each_row_in_its_own_brain() -> None:
    """FH-QUEUE-BLOCKED-LIST-NAMES-ROWS-IN-OTHER-BRAINS (twin of the launcher's 5cfeff2093). KILLING MUTATION:
    ``blockers_of`` gives every entry the reason's brain -> ``BE-OPEN`` resolves in hermes and dangles, red."""
    note = (
        "- **`RT-BOTH` — x** · group: g · BLOCKED 2026-11-14: hermes — `RT-OPEN` and backend `BE-OPEN`: both\n"
        "- **`RT-GONE` — x** · group: g · BLOCKED 2026-11-14: hermes — `RT-OPEN` then backend `BE-GONE`\n"
        "- **`RT-LATE` — x** · group: g · BLOCKED 2026-11-14: launcher — `MC-OPEN`, hermes `RT-NONE`\n"
        "- **`RT-OPEN` — x** · group: g · READY 2026-11-14\n"
    )
    rows = parse_note(note, slot="hermes", note="q.md")
    live = {row.ref.id for row in rows}
    siblings = {"backend": {"BE-OPEN"}, "launcher": {"MC-OPEN"}}
    assert listed_dangling(rows, live, siblings) == [
        "q.md:2: `RT-GONE` waits on backend `BE-GONE`, which no backend queue holds",
        "q.md:3: `RT-LATE` waits on hermes `RT-NONE`, which no hermes queue holds",
    ]
    assert listed_dangling(rows, live, {}) == [
        "q.md:3: `RT-LATE` waits on hermes `RT-NONE`, which no hermes queue holds"], "a brain not checked out is skipped"


def test_every_row_a_block_lists_is_a_row_in_its_brain() -> None:
    from agent_runtime.work import sibling_rows
    from agent_runtime.work.boards.work_store.sibling_queues import sibling_archived_ids

    rows = _rows()
    siblings = {brain: {row.ref.id for row in found} for brain, found in sibling_rows(REPO).items()}
    for brain, archived in sibling_archived_ids(REPO).items():
        siblings.setdefault(brain, set()).update(archived)
    dangling = listed_dangling(rows, {row.ref.id for row in rows}, siblings)
    assert not dangling, ("BLOCKED on a row its brain does not hold (misspelled, renamed or closed): point it at the "
                          "real row, or name the brain it lives in before it (`` `A` and backend `B` ``):\n"
                          + "\n".join(dangling))


def test_a_waiting_row_names_its_wait_and_a_plan_row_its_group() -> None:
    """A row BLOCKED on a brain's row opens with that row's ID, a DEFERRED one carries `` · waits: <ID>|<event>``, and
    a row citing a ``planned/`` doc, any repository's, says which feature it belongs to."""

    from agent_runtime.work.boards.work_store.grammar import blocked_reason
    from agent_runtime.work.boards.work_store.waits import missing_waits
    from agent_runtime.work.boards.work_store.wake import REASON_BRAINS, blocked_on

    rows = _rows()
    bad = [f"{_at(row)}: names no wait" for row in missing_waits(rows, "hermes")]
    bad += [f"{_at(row)}: `BLOCKED <date>: {reason} — ` opens with the blocking row's `ID`" for row in rows
            if row.status == "BLOCKED" and (reason := blocked_reason(row.status_body)) in REASON_BRAINS
            and blocked_on(row.status_body) is None]
    bad += [f"{_at(row)}: cites a plan and names no `group: <slug>`" for row in rows
            if row.group is None and any("/planned/" in f"/{pointer}" for pointer in row.pointers)]
    assert not bad, "\n".join(bad)


def test_every_row_is_a_task_or_a_subtask_and_a_task_is_one_per_slug_with_a_plain_title() -> None:
    from agent_runtime.work import sibling_rows, tasks

    found = sibling_rows(REPO)
    bad = tasks.task_defects(_rows(), [row for brain in found.values() for row in brain],
                             siblings_visible=tasks.siblings_visible(found))
    assert not bad, "file a row under a task (`group: <slug>`) or as one:\n" + "\n".join(bad)


def test_every_archive_note_sits_in_the_archive_and_names_its_month() -> None:
    bad = []
    for path in sorted(BRAIN.rglob("*.md")):
        text, where = path.read_text(encoding="utf-8"), path.relative_to(REPO).as_posix()
        name = ARCHIVE_NAME.match(path.name)
        if is_queue_archive(text):
            if path.parent != ARCHIVE:
                bad.append(f"{where}: a type: queue-archive note outside `80 — Archive/Queues/`")
            elif name is None or f"month: {name.group(2)}" not in text.split("\n---", 1)[0]:
                bad.append(f"{where}: an archive note is <queue stem>-<YYYY-MM>.md with that `month:`")
        elif path.parent == ARCHIVE and is_queue(text):
            bad.append(f"{where}: a type: queue note inside the archive directory")
    assert not bad, "\n".join(bad)

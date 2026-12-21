"""The Python twin of the row grammar (plan ``work-on-markdown-2026-10-18.md`` §6.1, W1).

The twin and the vault lint read the same shared fixtures (``tests/fixtures/work_queue/``, the
launcher's canonical files plus the W1 rows) and must agree row by row; :func:`grammar.apply` is
the one-line edit every write-back is.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from agent_runtime.work import grammar
from agent_runtime.work import Op, Status
from agent_runtime.work import Reason, WorkRefused
from tests.tooling.test_work_queue_row_grammar import STRICTER_HERE, row_defects as lint_defects

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "work_queue"
DATE = "2026-10-18"


def _rows(name: str) -> list[grammar.Row]:
    return grammar.parse_note((FIXTURES / name).read_text(encoding="utf-8"), slot="fx", note=name)


def _duplicated(rows: list[grammar.Row]) -> set[str]:
    ids = [row.ref.id for row in rows]
    return {row_id for row_id in ids if row_id and ids.count(row_id) > 1}


def test_every_valid_fixture_row_parses_with_no_defect() -> None:
    rows = _rows("grammar_valid.md")
    assert len(rows) >= 26
    for row in rows:
        if row.ref.id in STRICTER_HERE:
            assert any(STRICTER_HERE[row.ref.id] in d for d in row.defects), row
        else:
            assert row.defects == (), (row.ref.id, row.defects)
    by_id = {row.ref.id: row for row in rows}
    assert by_id["FX-OWNER-DECISION"].status is Status.BLOCKED
    assert by_id["FX-OWNER-DECISION"].recommend == "yes, writes wait for an ask"
    assert by_id["FX-NEEDS-PLAN"].status is Status.NEEDS_PLAN and by_id["FX-NEEDS-PLAN"].status_date == "2026-10-16"
    assert by_id["FX-LIVE-CHECK"].status is Status.LIVE_CHECK and by_id["FX-LIVE-CHECK"].requires == ("windows", "linux")
    assert by_id["FX-LIVE-CHECK"].status_body == "open the board and read the pill"
    assert by_id["FX-DECISION"].status is Status.DECISION and by_id["FX-DECISION"].status_body == "Should the pill be amber?"
    assert by_id["FX-DECISION"].recommend == "yes, it waits on you"
    assert by_id["FX-TAKEN"].taken == grammar.Claim("2026-10-16", "w1016c-mc")
    assert by_id["FX-RULED"].rulings == ("RULED 2026-10-16: one board per repo",)
    assert by_id["FX-READY-PLAN"].pointers == ("docs/mission_control/subsystems/WORK_QUEUE_BOARD_2026-10-16.md",)
    assert by_id["FX-READY"].title == "Ready row"


def test_every_defect_fixture_row_is_a_defect() -> None:
    rows = _rows("grammar_defects.md")
    assert len(rows) >= 28
    duplicated = _duplicated(rows)
    clean = [row.raw for row in rows if not row.defects and row.ref.id not in duplicated]
    assert not clean, clean


def test_a_live_check_says_why_its_builder_could_not_check_it() -> None:
    """RT-QUEUE-LIVE-CHECK-NEEDS-HANDOFF (owner 2026-11-12, "yes"). KILLING MUTATIONS: ``if False and Status(...) is
    Status.LIVE_CHECK`` in ``grammar.defects._status_defects`` -> the bare rows read clean and the lane's set-status is
    written, red (and the shared defects fixture reds on FX-LIVE-CHECK-NO-HANDOFF / -EMPTY-HANDOFF); drop the
    ``payload.handoff`` append in ``grammar.edits._set_status`` -> the board's drop is refused, red."""
    live = "- **`RT-L` — a row** · group: p · LIVE CHECK 2026-11-12: open the board, read the pill"
    for said in (" · handoff 2026-11-12: context spent", " · handoff 2026-11-12 (w1112b-x): REQUIRES windows",
                 " · handoff 2026-11-12 w1112b-x: waits on another landing"):
        assert grammar.row_defects(live + said) == [], said
    for missing in ("", " · handoff 2026-11-12:", " · handoff 2026-11-12 (w1112b-x):", " · handoff: context spent",
                    " · the handoff 2026-11-12: context spent"):
        assert grammar.row_defects(live + missing) == [grammar.LIVE_CHECK_NEEDS_HANDOFF], missing
    assert "add ` · handoff <date>: <why" in grammar.LIVE_CHECK_NEEDS_HANDOFF
    # Only a live LIVE CHECK row owes one.
    assert grammar.row_defects("- **`RT-L` — a row** · group: p · READY 2026-11-12") == []
    assert grammar.row_defects("- **`RT-L` — a row** · group: p · DONE 2026-11-12 abcdef1", archived=True) == []
    # A lane's set-status (``scripts/work_row.py``: no ``payload.handoff``) is refused in words that say what to add.
    ready = "- **`RT-L` — a row** · group: p · READY 2026-11-12"
    with pytest.raises(WorkRefused) as bare:
        grammar.apply(ready, Op.SET_STATUS, who="q", date="2026-11-12", payload={"status": "LIVE CHECK 2026-11-12: read the pill"})
    assert bare.value.reason is Reason.GRAMMAR_INVALID and "add ` · handoff <date>:" in str(bare.value)
    # A row that already says why keeps its own words.
    handed = ready + " · handoff 2026-11-11: the pill shows only on Windows"
    kept = grammar.apply(handed, Op.SET_STATUS, who="q", date="2026-11-12",
                         payload={"status": "LIVE CHECK 2026-11-12: read the pill", "handoff": "x"})
    assert kept == handed.replace("READY 2026-11-12", "LIVE CHECK 2026-11-12: read the pill")
    # A board's drop gives no reason; the row says who set it and that none was recorded.
    dropped = grammar.apply(ready, Op.SET_STATUS, who="q", date="2026-11-12",
                            payload={"status": "LIVE CHECK 2026-11-12: read the pill", "handoff": "q set it; no reason"})
    assert dropped == ready.replace("READY 2026-11-12", "LIVE CHECK 2026-11-12: read the pill"
                                                        " · handoff 2026-11-12: q set it; no reason")
    # ``payload.handoff`` is for LIVE CHECK only.
    plain = grammar.apply(ready, Op.SET_STATUS, who="q", date="2026-11-12",
                          payload={"status": "DEFERRED 2026-11-12: later", "handoff": "x"})
    assert plain == ready.replace("READY 2026-11-12", "DEFERRED 2026-11-12: later")


@pytest.mark.parametrize("name", ["grammar_valid.md", "grammar_defects.md", "grammar_tasks.md",
                                  "grammar_task_defects.md"])
def test_the_twin_agrees_with_the_lint_on_every_fixture_row(name: str) -> None:
    rows = _rows(name)
    disagree = [row.raw for row in rows if bool(grammar.row_defects(row.raw)) != bool(lint_defects(row.raw))]
    assert not disagree, disagree
    words = [row.raw for row in rows if grammar.row_defects(row.raw) != lint_defects(row.raw)]
    assert not words, "the twin names a defect in different words from the lint: " + repr(words)


def test_apply_claim_release_set_status_round_trip() -> None:
    line = "- **`RT-A` — a row** · `agent_runtime/x.py` · assignee: persona:alice · READY 2026-10-18"
    claimed = grammar.apply(line, Op.CLAIM, who="persona:pi_alice_01", date=DATE, payload={})
    assert claimed == line + " · **TAKEN 2026-10-18 persona:pi_alice_01**"
    row = grammar.parse_row(claimed, slot="s", note="n", line_no=1)
    assert row.taken.persona_instance_id == "pi_alice_01" and row.assignee == grammar.Assignee("alice")
    with pytest.raises(WorkRefused) as again:
        grammar.apply(claimed, Op.CLAIM, who="lane-x", date=DATE, payload={})
    assert again.value.reason is Reason.ALREADY_TAKEN
    asked = grammar.apply(claimed, Op.SET_STATUS, who="persona:pi_alice_01", date=DATE,
                          payload={"status": "BLOCKED 2026-10-18: owner decision — A or B? · Recommend: A"})
    assert asked.endswith("BLOCKED 2026-10-18: owner decision — A or B? · Recommend: A · **TAKEN 2026-10-18 persona:pi_alice_01**")
    released = grammar.apply(asked, Op.RELEASE, who="persona:pi_alice_01", date=DATE, payload={})
    assert "TAKEN" not in released and grammar.row_defects(released) == []
    ready = grammar.apply(released, Op.SET_STATUS, who="operator", date=DATE, payload={"status": "READY 2026-10-18"})
    assert ready == line
    assert grammar.apply(ready, Op.DELETE, who="operator", date=DATE, payload={}) is None


def test_set_status_keeps_exactly_one_status() -> None:
    line = "- **`RT-B` — row** · surface · NEEDS PLAN 2026-10-18: the shape **TAKEN 2026-10-18 q**"
    edited = grammar.apply(line, Op.SET_STATUS, who="q", date=DATE,
                           payload={"status": "DEFERRED 2026-10-18: stopped — the box"})
    segments = [s.strip() for s in grammar.split_segments(edited)]
    assert sum(1 for s in segments if grammar.STATUS.match(s)) == 1
    assert edited == "- **`RT-B` — row** · surface · DEFERRED 2026-10-18: stopped — the box · **TAKEN 2026-10-18 q**"
    with pytest.raises(WorkRefused) as bad:
        grammar.apply(line, Op.SET_STATUS, who="q", date=DATE, payload={"status": "VERDICT keep"})
    assert bad.value.reason is Reason.INVALID
    with pytest.raises(WorkRefused) as unasked:
        grammar.apply(line, Op.SET_STATUS, who="q", date=DATE, payload={"status": "BLOCKED 2026-10-18: owner decision — ?"})
    assert unasked.value.reason is Reason.GRAMMAR_INVALID


def test_a_live_check_is_startable_and_a_decision_is_the_owners_to_answer() -> None:
    """RT-QUEUE-LIVE-CHECK-STATUS. KILLING MUTATIONS: drop ``LIVE CHECK|DECISION`` from ``grammar.STATUS`` -> both
    rows read 0 status segments, red; drop the ``DECISION`` arm of ``grammar.asks_owner`` -> the answer refuses
    ``invalid`` and the re-status loses its ``Recommend:``, red."""
    assert grammar.STARTABLE == {Status.READY, Status.NEEDS_PLAN, Status.LIVE_CHECK}
    line = ("- **`RT-L` — a row** · group: p · handoff 2026-11-12: context spent · READY 2026-11-12"
            " · **TAKEN 2026-11-12 q on box as me in wt**")
    live = grammar.apply(line, Op.SET_STATUS, who="q", date="2026-11-12",
                         payload={"status": "LIVE CHECK 2026-11-12: open the board, read the pill"})
    assert live == line.replace("READY 2026-11-12", "LIVE CHECK 2026-11-12: open the board, read the pill")
    assert grammar.row_defects(live) == [] and grammar.parse_row(live, slot="s", note="n", line_no=1).status is Status.LIVE_CHECK
    asked = grammar.apply(live, Op.SET_STATUS, who="q", date="2026-11-12",
                          payload={"status": "DECISION 2026-11-12: round or square? · Recommend: round"})
    row = grammar.parse_row(asked, slot="s", note="n", line_no=1)
    assert (row.status, row.status_body, row.recommend, row.defects) == (Status.DECISION, "round or square?", "round", ())
    reworded = grammar.apply(asked, Op.SET_STATUS, who="q", date="2026-11-12",
                             payload={"status": "DECISION 2026-11-12: round, square or none?"})
    assert " · DECISION 2026-11-12: round, square or none? · Recommend: round · **TAKEN" in reworded
    answered = grammar.apply(asked, Op.ANSWER, who="operator", date="2026-11-13", payload={"answer": "round"})
    assert answered == line.replace("READY 2026-11-12", "RULED 2026-11-13: owner — round · READY 2026-11-13")
    with pytest.raises(WorkRefused) as built:
        grammar.apply(live, Op.ANSWER, who="operator", date="2026-11-13", payload={"answer": "round"})
    assert built.value.reason is Reason.INVALID
    # A live check that says nothing and a question that asks nothing are defects (the launcher's FX-BARE-* rows).
    for bare in ("LIVE CHECK 2026-11-12", "DECISION 2026-11-12"):
        assert any("with no body" in d for d in grammar.row_defects(f"- **`RT-L` — a row** · group: p · {bare}")), bare


def test_mint_id_is_work_six_base32() -> None:
    minted = {grammar.mint_id() for _ in range(64)}
    assert all(re.fullmatch(r"WORK-[A-Z2-7]{6}", m) and grammar.row_defects(f"- **`{m}` — x** · READY {DATE}") == []
               for m in minted)
    assert grammar.mint_id(b"\xff\xff\xff\xff\xff") == "WORK-777777"
    assert grammar.mint_id(b"\x00\x00\x00\x00\x00") == "WORK-AAAAAA"


def test_split_segments_never_splits_in_a_code_span() -> None:
    assert grammar.split_segments("- **`A` — t** · the `a · b` span · READY 2026-10-18") == [
        "- **`A` — t**", "the `a · b` span", "READY 2026-10-18"]


def test_assignee_persona_instance_vs_persona_token() -> None:
    instance = grammar.parse_row(f"- **`A` — t** · assignee: persona:pi_alice_01 · READY {DATE}", slot="s", note="n", line_no=1)
    persona = grammar.parse_row(f"- **`B` — t** · assignee: persona:alice · READY {DATE} · **TAKEN {DATE} lane-x**",
                                slot="s", note="n", line_no=2)
    assert instance.assignee.token == "pi_alice_01" and persona.assignee.token == "alice"
    assert persona.taken.who == "lane-x" and persona.taken.persona_instance_id is None
    assert grammar.parse_row("plain text", slot="s", note="n", line_no=3) is None


def test_parse_note_tracks_headings_skips_frontmatter_fences_and_flags_wraps() -> None:
    text = ("---\ntype: queue\n---\n\n## First\n\n- **`A` — a** · READY 2026-10-18\n\n```\n- **`F` — fenced** · READY 2026-10-18\n```\n"
            "### Second\n- **`B` — b** · READY 2026-10-18\n  wrapped on\n")
    rows = grammar.parse_note(text, slot="s", note="n.md")
    assert [(r.ref.id, r.heading, r.line_no) for r in rows] == [("A", "First", 7), ("B", "Second", 13)]
    assert any("next line" in d for d in rows[1].defects)
    assert grammar.find(rows, "B") is rows[1] and grammar.find(rows, "F") is None
    assert grammar.is_queue(text) and not grammar.is_queue("---\ntype: moc\n---\n")


def test_set_skills_inserts_replaces_and_removes_the_one_segment() -> None:
    """p10-work S1: ``Op.SET_SKILLS`` keeps at most one ``skills:`` segment, after ``assignee:`` (else the title)."""

    line = "- **`RT-S` — row** · `agent_runtime/x.py` · assignee: persona:alice · READY 2026-10-19"
    lent = grammar.apply(line, Op.SET_SKILLS, who="operator", date=DATE, payload={"skills": ["git-workflow", "eternia/qa"]})
    assert lent == ("- **`RT-S` — row** · `agent_runtime/x.py` · assignee: persona:alice · "
                    "skills: `git-workflow`, `eternia/qa` · READY 2026-10-19")
    row = grammar.parse_row(lent, slot="s", note="n", line_no=1)
    assert row.skills == ("git-workflow", "eternia/qa") and row.defects == ()
    assert row.pointers == ("agent_runtime/x.py",), "a lent skill is never a file pointer"
    replaced = grammar.apply(lent, Op.SET_SKILLS, who="operator", date=DATE, payload={"skills": ["eternia/qa"]})
    assert replaced.count("skills:") == 1 and grammar.parse_row(replaced, slot="s", note="n", line_no=1).skills == ("eternia/qa",)
    assert grammar.apply(replaced, Op.SET_SKILLS, who="operator", date=DATE, payload={"skills": []}) == line
    bare = "- **`RT-T` — row** · READY 2026-10-19"
    assert grammar.apply(bare, Op.SET_SKILLS, who="operator", date=DATE, payload={"skills": ["a"]}) == (
        "- **`RT-T` — row** · skills: `a` · READY 2026-10-19")
    with pytest.raises(WorkRefused) as bad:
        grammar.apply(bare, Op.SET_SKILLS, who="operator", date=DATE, payload={"skills": ["no spaces"]})
    assert bad.value.reason is Reason.INVALID


def test_requires_names_the_hosts_in_order_and_is_not_a_status() -> None:
    """RT-QUEUE-REQUIRES-SEGMENT. KILLING MUTATION: make ``requires_hosts`` drop an unknown host
    (``hosts = [h for h in hosts if h in HOSTS]``) -> ``REQUIRES windos`` parses clean, red."""

    row = grammar.parse_row("- **`H-1` — golden** · READY 2026-10-26 · REQUIRES windows, macos · regenerate there",
                            slot="s", note="n", line_no=1)
    assert row.requires == ("windows", "macos") and row.status is Status.READY and row.defects == ()
    # POSITIVE CONTROL: the same row without the segment runs anywhere; every host alone is clean.
    assert grammar.parse_row("- **`H-1` — golden** · READY 2026-10-26", slot="s", note="n", line_no=1).requires == ()
    for host in grammar.HOSTS:
        alone = grammar.parse_row(f"- **`H-2` — x** · READY 2026-10-26 · REQUIRES {host}", slot="s", note="n", line_no=1)
        assert alone.requires == (host,) and alone.defects == (), host
    for bad in ("REQUIRES windos", "REQUIRES", "REQUIRES windows, windows", "REQUIRES Windows",
                "REQUIRES windows · REQUIRES linux"):
        parsed = grammar.parse_row(f"- **`H-2` — x** · READY 2026-10-26 · {bad}", slot="s", note="n", line_no=1)
        assert parsed.defects and all("REQUIRES" in d for d in parsed.defects), (bad, parsed.defects)
        assert parsed.status is Status.READY, bad


def test_a_lane_claim_from_2026_10_27_must_name_its_machine() -> None:
    """RT-CLAIM-MARK-PLACE-GATE. KILLING MUTATION: drop the ``self.machine is None`` term from
    ``Claim.missing_place`` -> the placed claim below is a defect too, red."""

    bare = grammar.parse_row("- **`A-1` — x** · READY 2026-10-27 · **TAKEN 2026-10-27 w1027a-core**",
                             slot="s", note="n", line_no=1)
    assert bare.taken.missing_place and bare.taken.machine is None
    assert len(bare.defects) == 1 and "names no machine" in bare.defects[0]
    # POSITIVE CONTROLS: with its place, a day earlier, and the engine's persona claim, all clean.
    for clean in ("**TAKEN 2026-10-27 w1027a-core on box-1 as nekwo in w1027a-core**",
                  "**TAKEN 2026-10-26 w1027a-core**", "**TAKEN 2026-10-27 persona:pi_alice_01**"):
        parsed = grammar.parse_row(f"- **`A-1` — x** · READY 2026-10-27 · {clean}", slot="s", note="n", line_no=1)
        assert parsed.taken is not None and not parsed.taken.missing_place and parsed.defects == (), clean
    assert grammar.parse_row("- **`A-1` — x** · READY 2026-10-27 · **TAKEN 2026-10-27 w1027a-core on box-1**",
                             slot="s", note="n", line_no=1).taken.machine == "box-1"
    # The one-line edit refuses to write a placeless lane claim, and still writes a persona one.
    line = "- **`A-1` — x** · READY 2026-10-27"
    with pytest.raises(WorkRefused) as placeless:
        grammar.apply(line, Op.CLAIM, who="w1027a-core", date="2026-10-27", payload={})
    assert placeless.value.reason is Reason.GRAMMAR_INVALID
    assert grammar.apply(line, Op.CLAIM, who="persona:pi_alice_01", date="2026-10-27", payload={}).endswith(
        "**TAKEN 2026-10-27 persona:pi_alice_01**")


def test_group_names_the_feature_and_is_not_a_status() -> None:
    """RT-QUEUE-ROW-GROUP-GRAMMAR (launcher plan QUEUE_ROW_GROUPS_2026-11-01 §S2). KILLING MUTATION: allow
    uppercase in ``GROUP`` (``[A-Za-z0-9]``) -> ``group: Companion`` parses clean here and in the lint, red."""

    from agent_runtime.work import listing, store, wire

    line = "- **`RT-G` — row** · group: companion-templates · plan `docs/x/planned/p.md` · READY 2026-11-02"
    row = grammar.parse_row(line, slot="s", note="n", line_no=1)
    assert row.group == "companion-templates" and row.status is Status.READY and row.defects == ()
    assert row.pointers == ("docs/x/planned/p.md",), "a group is never a pointer"
    assert wire.project(row, None, program=None)["group"] == "companion-templates"
    for bad in ("group:", "group: Companion", "group: `a`", "group: a · group: b"):
        parsed = grammar.parse_row(f"- **`RT-G` — x** · {bad} · READY 2026-11-02", slot="s", note="n", line_no=1)
        assert parsed.defects and all("group" in d for d in parsed.defects), (bad, parsed.defects)
        assert lint_defects(parsed.raw) == list(parsed.defects), bad
    # Op.SET_GROUP: insert first after the lead, replace, remove; a bad slug is refused.
    bare = "- **`RT-H` — row** · `agent_runtime/x.py` · READY 2026-11-02"
    grouped = grammar.apply(bare, Op.SET_GROUP, who="operator", date=DATE, payload={"group": "eternia-lens"})
    assert grouped == "- **`RT-H` — row** · group: eternia-lens · `agent_runtime/x.py` · READY 2026-11-02"
    moved = grammar.apply(grouped, Op.SET_GROUP, who="operator", date=DATE, payload={"group": "git-course"})
    assert moved.count("group:") == 1 and grammar.parse_row(moved, slot="s", note="n", line_no=1).group == "git-course"
    assert grammar.apply(moved, Op.SET_GROUP, who="operator", date=DATE, payload={"group": None}) == bare
    with pytest.raises(WorkRefused) as refused:
        grammar.apply(bare, Op.SET_GROUP, who="operator", date=DATE, payload={"group": "Upper"})
    assert refused.value.reason is Reason.INVALID
    # runtime.work.list ``group?``: exact match keeps only the feature's rows; a bad slug is refused.
    rows = [grammar.parse_row(text, slot="s", note="n", line_no=i) for i, text in enumerate((line, bare, moved))]
    keep = listing._row_filter({"group": "git-course"}, None)
    assert [r.ref.id for r in rows if keep(r)] == ["RT-H"]
    assert all(listing._row_filter({}, None)(r) for r in rows)
    with pytest.raises(WorkRefused):
        listing._row_filter({"group": "Companion"}, None)
    # runtime.work.start ``group?``: the minted row carries it first after its lead.
    started = store._start_row("WORK-ABCDEF", "t", None, None, "2026-11-02", group="eternia-lens")
    assert started == "- **`WORK-ABCDEF` — t** · group: eternia-lens · READY 2026-11-02"
    assert grammar.parse_row(started, slot="s", note="n", line_no=1).defects == ()


def test_task_names_the_slug_and_never_sits_beside_a_group() -> None:
    """RT-QUEUE-TASKS-GRAMMAR (launcher plan QUEUE_TASKS_AND_SUBTASKS_2026-11-09 D1). KILLING MUTATIONS: drop the
    ``task=`` read in ``parse_row`` -> ``row.task`` is None, red; drop the task-beside-group arm of
    ``_task_defects`` -> the grouped task row parses clean, red."""

    line = "- **`TASK-PILLS` — Pills on the board** · task: board-pills · READY 2026-11-09"
    row = grammar.parse_row(line, slot="s", note="n", line_no=1)
    assert (row.task, row.group, row.defects, row.pointers) == ("board-pills", None, (), ())
    sub = grammar.parse_row("- **`RT-S` — sub** · group: board-pills.hermes · READY 2026-11-09", slot="s", note="n",
                            line_no=2)
    assert (sub.task, sub.group) == (None, "board-pills.hermes")
    for bad in ("task:", "task: Pills", "task: `a`", "task: a · task: b", "task: a · group: a"):
        parsed = grammar.parse_row(f"- **`RT-T` — x** · {bad} · READY 2026-11-09", slot="s", note="n", line_no=1)
        assert parsed.defects and all(d.startswith("BAD TASK") for d in parsed.defects), (bad, parsed.defects)
        assert lint_defects(parsed.raw) == list(parsed.defects), bad


# ── the closed-row archive (RT-QUEUE-ARCHIVE-GRAMMAR) ─────────────────────────


@pytest.mark.parametrize("name", ["archive_valid.md", "archive_defects.md", "archive_live_overlap.md"])
def test_the_twin_agrees_with_the_lint_on_every_archive_fixture_row(name: str) -> None:
    rows = _rows(name)
    assert rows and all(grammar.is_queue_archive((FIXTURES / name).read_text(encoding="utf-8")) for _ in rows[:1])
    words = [row.raw for row in rows
             if list(row.defects) != lint_defects(row.raw, archived=True)]
    assert not words, words


def test_an_archived_row_carries_its_outcome_and_records() -> None:
    by_id = {row.ref.id: row for row in _rows("archive_valid.md")}
    assert all(row.defects == () for row in by_id.values()), {i: r.defects for i, r in by_id.items() if r.defects}
    assert by_id["FX-ARCH-DONE-HERE"].outcome == grammar.Outcome(grammar.OutcomeKind.DONE, "2026-11-02", commit="here")
    assert by_id["FX-ARCH-CLOSED"].outcome.words == '"drop it, the dock covers it"'
    assert by_id["FX-ARCH-RESULT"].result.startswith("red recorded:")
    assert by_id["FX-ARCH-REVIEW"].review == "owner looked 2026-11-03"
    assert by_id["FX-ARCH-RULED"].rulings == ("RULED 2026-11-01: one archive per queue",)


def test_close_archives_the_row() -> None:
    """The rendered line equals the launcher's fixture line. Mutation: keep the claim mark in ``_close_line`` -> red."""
    live = ("- **`FX-ARCH-RULED` — Ruled row kept whole** · group: queue-row-archive · `tool/queue/queue_grammar.dart`"
            " · RULED 2026-11-01: one archive per queue · REQUIRES linux · READY 2026-11-01"
            " · **TAKEN 2026-11-02 w1102a-x on box-1 as nekwo in wt-x**")
    fixture = next(row.raw for row in _rows("archive_valid.md") if row.ref.id == "FX-ARCH-RULED")
    closed = grammar.apply(live, Op.CLOSE, who="w1102a-x", date="2026-11-02",
                           payload={"outcome": "DONE", "commit": "3f9c2a1"})
    assert closed == fixture
    asked = "- **`RT-A` — ask** · BLOCKED 2026-10-18: owner decision — A or B? · Recommend: A · `x.py`"
    owner = grammar.apply(asked, Op.CLOSE, who="operator", date="2026-11-03",
                          payload={"outcome": "CLOSED", "words": '"drop it"', "result": "folded into `RT-B`"})
    assert owner == "- **`RT-A` — ask** · CLOSED 2026-11-03: owner — \"drop it\" · `x.py` · result: folded into -RT-B-"
    assert grammar.row_defects(owner, archived=True) == []
    assert any("CLOSED ROW LIVE" in d for d in grammar.row_defects(closed))  # an outcome on a live row
    for bad in ({"outcome": "DONE", "commit": "XYZ"}, {"outcome": "SHIPPED"}, {"outcome": "CLOSED"}):
        with pytest.raises(WorkRefused):
            grammar.apply(live, Op.CLOSE, who="w", date="2026-11-02", payload=bad)


def test_archive_note_for_names_the_month_file() -> None:
    assert grammar.archive_note_for("Harness_Brain/20 — Active Initiatives/runtime-queue.md", "2026-11-03") == (
        "Harness_Brain/80 — Archive/Queues/runtime-queue-2026-11.md")
    assert grammar.archive_note_for("Work_Brain/20 — Active Initiatives/work-queue.md", "2026-12-01") == (
        "Work_Brain/80 — Archive/Queues/work-queue-2026-12.md")
    assert grammar.archive_note_for("Work_Brain/20 — Active Initiatives/alpha/task.md", "2026-12-01") == (
        "Work_Brain/80 — Archive/Queues/alpha/task-2026-12.md")
    assert grammar.archive_note_for("Notes/todo/beta/task.MD", "2026-12-01", queue_dir="Notes/todo") == (
        "Notes/80 — Archive/Queues/beta/task-2026-12.md")


def test_a_claim_account_with_a_space_still_names_its_machine() -> None:
    """RT-WORK-GRAMMAR-CLAIM-ACCOUNT-SPACES. KILLING MUTATION: put ``as (\\S+)`` back in
    ``CLAIM_WHO`` → the machine reads None and the row carries "names no machine"."""

    line = ("- **`A-1` — x** · READY 2026-11-02 · **TAKEN 2026-11-02 profile-final-acceptance on "
            "MUltiversalLabsInc as Maximus Shaban in profile-final-acceptance**")
    row = grammar.parse_row(line, slot="s", note="n", line_no=1)
    assert row.taken.machine == "MUltiversalLabsInc" and row.defects == ()
    who = grammar.CLAIM_WHO.match(row.taken.who)
    assert who.groups() == ("profile-final-acceptance", "MUltiversalLabsInc", "Maximus Shaban",
                            "profile-final-acceptance", None)
    assert grammar.CLAIM_WHO.match("w1 on box-1 as Maximus Shaban").group(3) == "Maximus Shaban"


def test_a_claim_mark_quoted_in_the_title_or_a_code_span_is_not_the_rows_claim() -> None:
    """KILLING MUTATIONS: read the claim with ``TAKEN.search(line)`` in ``claim_mark`` (no scan
    mask) → the quoted mark reads as the row's claim and ``taken is None`` reds; put ``(.*?)`` back
    in ``TITLE`` → the title is cut at the quoted stars and the title assertion reds."""

    quoted = "**TAKEN 2026-11-02 lane-q on box-q as A B in wt-q**"
    in_title = f"- **`A-2` — the mark `{quoted}` trips it** · READY 2026-11-06"
    assert grammar.parse_row(in_title, slot="s", note="n", line_no=1).title == f"the mark `{quoted}` trips it"
    for line in (in_title, f"- **`A-2` — a title** · `{quoted}` · READY 2026-11-06"):
        row = grammar.parse_row(line, slot="s", note="n", line_no=1)
        assert row.taken is None and row.defects == (), line
        claimed = grammar.apply(line, grammar.Op.CLAIM, who="w1 on box-1 as nekwo in wt", date="2026-11-06", payload={})
        assert grammar.parse_row(claimed, slot="s", note="n", line_no=1).taken.who == "w1 on box-1 as nekwo in wt"
        released = grammar.apply(claimed, grammar.Op.RELEASE, who="w1", date="2026-11-06", payload={})
        assert released == line

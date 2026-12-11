"""``BatchLaneExecutor`` and ``GitLander`` (dispatcher plan §2.2 B5, §3.2, §3.3) over REAL git in tmp repos.

Each test builds a bare ``origin.git`` and its clone under ``tmp_path``; the persona turn is a fake (it records
the brief and the workdir, and the test's hand settles it), everything else — worktrees, branches, merges, the
fast-forward push into the tmp origin — is git. Nothing reaches a real remote.

Killing mutations (plan §6 B5), each red recorded in the B5 commit body:
* ``lane_git.worktree_beside`` roots the worktree in the clone → ``test_worktree_beside_clone`` red;
* ``render_lane_brief`` budgets the body without the report ask → ``test_brief_cap`` red;
* the lane executor pushes ``land/<batch>`` to main when the landing starts →
  ``test_landing_never_pushes_before_approve`` red;
* ``BatchDispatcher.land`` without ``_one_landing`` → ``test_one_landing_at_a_time_holds_the_machine`` red.

RT-BATCH-GATE-RECEIPT (owner ruling 2026-10-18): the landing settle runs ``planner.LANDING_GATE`` — the tmp repo
carries a ``scripts/run_tests_bundled.sh`` that prints a Summary line and exits ``$GATE_EXIT`` — off the settle's
thread in the landing worktree. Killing mutation, red recorded in its commit body:
* ``GitLander.push`` without its ``require_green`` HEAD check → ``test_a_commit_after_the_gate_is_not_approved`` red.

RT-BATCH-GATE-PER-SLOT-COMMAND (p10-work §3 G1, owner ruling 2026-10-19): each landing site runs its own slot's
``Lane.gates`` entry; None is a RED receipt "no gate declared" and ``GATE_NONE`` a green one, neither through a
subprocess. Killing mutations, each red recorded in its commit body:
* the executor keeps ``(LANDING_GATE,)`` as the fallback for a slot with no gate →
  ``test_a_slot_with_no_gate_is_a_red_receipt_without_a_subprocess`` red (a green receipt appears);
* ``GateRunner.run`` sends ``GATE_NONE`` through the subprocess → ``test_the_default_brain_is_green_without_a_subprocess``
  red (the recording ``run`` sees a call);
* ``_gate_then_deliver`` runs the first slot's commands at every site →
  ``test_the_landing_gate_runs_each_slots_own_command`` red.
"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime import chat_root_send_queue as send_queue
from agent_runtime.install_roots import paths
from agent_runtime.batch.gate import GATE_NONE, GATES_BY_TOOLCHAIN_KIND, GateRunner, require_green
from agent_runtime.batch.lane_executor import BatchLaneExecutor, render_lane_brief
from agent_runtime.batch.lane_git import Clone, LaneGit, Site
from agent_runtime.batch.lander import GitLander
from agent_runtime.batch.machine import BatchState, LaneState
from agent_runtime.batch.planner import LANDING_GATE, Member
from agent_runtime.store.locks import batch_landing_lock
from agent_runtime.mission_chat_workdir import (
    RUN_WORKDIR_ARG, WORKDIR_SOURCE_RUN_OVERRIDE, MissionChatWorkdir, RunWorkdirRefused, with_run_override,
)
from agent_runtime.work_store.executor import Assignment, Outcome, Verdict
from agent_runtime.work_store.grammar import RowRef
from agent_runtime.work_store.models import Brief
from agent_runtime.work_store.persona_turn import BRIEF_MAX_LINES, REPORT_INFO, PersonaTurnExecutor
from agent_runtime.work_store.reasons import Reason, WorkRefused

from batch_support import WS, FakeManifests, dispatcher, qrow
from contract_fakes import FakeExecutor, FakeSource

ROSTER = [Member("inst-a", "alice", "engineer")]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """``origin.git`` (bare) and ``clone`` on ``main`` with one commit."""

    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                       "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("GATE_EXIT", "0")
    return _init_repo(tmp_path)


def _init_repo(tmp_path: Path) -> SimpleNamespace:
    tmp_path.mkdir(parents=True, exist_ok=True)
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
    git(clone, "checkout", "-q", "-b", "main")
    (clone / "README.md").write_text("base\n", encoding="utf-8")
    (clone / "scripts").mkdir()
    (clone / "scripts" / "run_tests_bundled.sh").write_text(
        'echo "ran in $(pwd)"\necho "=== Summary: 3 files, 12 tests passed, 0 failed ==="\nexit "${GATE_EXIT:-0}"\n',
        encoding="utf-8", newline="\n")
    git(clone, "add", "README.md", "scripts/run_tests_bundled.sh")
    git(clone, "commit", "-q", "-m", "base")
    git(clone, "push", "-q", "origin", "main")
    return SimpleNamespace(origin=origin, clone=clone, tmp=tmp_path)


class FakeTurns(FakeExecutor):
    """The persona-turn executor's surface the lane executor uses; ``start_from`` records brief and workdir."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: dict[str, tuple[str, str]] = {}

    def start_from(self, a, origin, *, message=None, workdir=None):
        self.sent[a.request_id] = (message, workdir)
        return self.start(a)


class ThreadNotingGate(GateRunner):
    """The real ``GateRunner``, noting which thread ran it."""

    def __init__(self) -> None:
        super().__init__(timeout=120)
        self.threads: list[str] = []

    def run(self, site, commands):
        self.threads.append(threading.current_thread().name)
        return super().run(site, commands)


class RecordingGate(GateRunner):
    """The real ``GateRunner`` over a recording ``run``: every subprocess it would start, and where."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []
        super().__init__(run=self._record, timeout=120)

    def _record(self, argv, *, cwd, **_kw):
        self.calls.append((list(argv), cwd))
        return subprocess.CompletedProcess(argv, 0, "=== Summary: recorded ===\n")


def lanes_over(repo, rows, *, clones=None, gate=None, **kw):
    manifests = FakeManifests()
    turns = FakeTurns()
    clone_of = lambda _ws, slot: Clone((clones or {}).get(slot, repo.clone))
    executor = BatchLaneExecutor(inner=turns, manifests=manifests, workspaces=lambda: [WS],
                                 clone_of=clone_of, gate=gate or ThreadNotingGate())
    d = dispatcher(FakeSource(rows), manifests=manifests, executor=executor, roster=ROSTER,
                   lander=GitLander(clone_of=clone_of), **kw)
    batch = d.start(WS, d.plan(WS).id)
    return d, turns, batch


def commit_in(worktree: Path, name: str, text: str) -> str:
    (worktree / name).write_text(text, encoding="utf-8")
    git(worktree, "add", name)
    git(worktree, "commit", "-q", "-m", f"edit {name}")
    return git(worktree, "rev-parse", "HEAD")


def worktree_of(turns, request_id) -> Path:
    return Path(turns.sent[request_id][1])


def test_worktree_beside_clone(repo):
    d, turns, batch = lanes_over(repo, [qrow("RT-A", assignee="inst-a")])
    lane = batch.lanes[0]
    assert lane.state is LaneState.RUNNING
    where = worktree_of(turns, f"{batch.id}:{lane.id}")
    assert where == repo.tmp / ".worktrees" / f"clone-{batch.id}-{lane.id}".lower()
    assert repo.clone not in where.parents
    assert git(where, "rev-parse", "--abbrev-ref", "HEAD") == f"q/{batch.id}/{lane.id}"
    assert git(where, "rev-parse", "HEAD") == git(repo.clone, "rev-parse", "origin/main")
    # RT-BATCH-LANE-WORKTREES-AND-USAGE: the RUNNING line names the cut worktree, so a reader sees "running".
    assert d.load(WS, batch.id).lanes[0].worktrees == (str(where),)
    brief = turns.sent[f"{batch.id}:{lane.id}"][0]
    assert str(where) in brief and "Never push main" in brief
    assert (where.with_name(where.name + "-scratch") / "brief.md").read_text(encoding="utf-8").rstrip() == brief
    # A replayed start reuses the worktree (never removed, never re-cut).
    marker = commit_in(where, "a.txt", "a\n")
    d.executor.start(Assignment(lane.lane.rows, "inst-a", lane.lane.brief, f"{batch.id}:{lane.id}"))
    assert git(where, "rev-parse", "HEAD") == marker


def test_brief_cap(repo):
    site = Site("hermes", Clone(repo.clone), repo.tmp / ".worktrees" / "clone-b-l1", "q/B/L1", "origin/main")
    brief = Brief(title="lane L1", objective="\n".join(f"step {i}" for i in range(30)),
                  inputs=tuple(f"input {i}" for i in range(30)), constraints=("a", "b", "c", "d"),
                  acceptance="every row done")
    rows = tuple(RowRef("hermes", "q.md", f"RT-{i}") for i in range(12))
    text = render_lane_brief(Assignment(rows, "inst-a", brief, "B:L1"), [site], landing=False)
    lines = text.splitlines()
    assert len(lines) <= BRIEF_MAX_LINES
    assert lines[0].startswith("lane L1:") and lines[0].endswith("Never push main.")
    assert f"```{REPORT_INFO}" in lines and lines[-1] == "```"
    assert any(str(site.worktree) in line for line in lines) and any("git push -u origin q/B/L1" in line for line in lines)


def test_a_lane_on_a_slot_with_no_remote_is_never_told_to_push(repo):
    """RT-WORK-LANE-BRIEF-PUSH-WITH-NO-REMOTE: a lane on the local default brain was told ``git push -u origin …``,
    committed, then reported ``blocked`` "what remote URL?". Killing mutation: the brief's push line without
    its ``clone.local`` arm -> the push line is back, red."""

    site = Site("brain", Clone(repo.clone, local=True), repo.tmp / ".worktrees" / "clone-b-l1", "q/B/L1", "main")
    brief = Brief(title="lane L1", objective="do it")
    text = render_lane_brief(Assignment((RowRef("brain", "q.md", "RT-1"),), "inst-a", brief, "B:L1"), [site],
                             landing=False)
    assert "git push" not in text and "origin" not in text
    assert "there is no remote, so never push" in text


def test_a_lane_on_a_brain_only_slot_is_not_told_to_run_a_test_script(repo):
    """RT-WORK-LANE-BRIEF-TESTS-ON-BRAIN-SLOT: the Run line named ``scripts/run_tests.sh`` for every slot; on a
    brain-only slot (gate ``GATE_NONE``) the lane ran it and got exit 127. The Run line follows the slot's gate.
    Killing mutations, each red recorded: ``start`` passing no ``gate`` to ``render_lane_brief``, or the planner's
    lane constraint naming ``scripts/run_tests.sh`` again -> the brain lane's brief names it, red."""

    _d, turns, batch = lanes_over(repo, [qrow("RT-A", assignee="inst-a")], slot_gates={"hermes": (GATE_NONE,)})
    brief = turns.sent[f"{batch.id}:{batch.lanes[0].id}"][0]
    assert "scripts/run_tests" not in brief and "Run: no tests" in brief
    _d, turns, batch = lanes_over(_init_repo(repo.tmp / "code"), [qrow("RT-A", assignee="inst-a")],
                                  slot_gates={"hermes": (LANDING_GATE,)})
    assert "scripts/run_tests.sh -j 4" in turns.sent[f"{batch.id}:{batch.lanes[0].id}"][0]


def test_settle_reports_the_lanes_commits_and_a_sequenced_lane_is_cut_from_its_predecessor(repo):
    rows = [qrow("RT-A", heading="One", files=["pkg/shared.py"], assignee="inst-a"),
            qrow("RT-B", heading="Two", files=["pkg/shared.py"], assignee="inst-a")]
    d, turns, batch = lanes_over(repo, rows)
    first, second = batch.lanes
    assert second.lane.after == (first.id,) and second.state is LaneState.CLAIMED
    sha = commit_in(worktree_of(turns, f"{batch.id}:{first.id}"), "shared.txt", "one\n")
    turns.settle(f"{batch.id}:{first.id}", Outcome(Verdict.DONE, report="ok"))
    after = d.load(WS, batch.id)
    assert after.lane(first.id).commits == (sha,) and after.lane(second.id).state is LaneState.RUNNING
    later = worktree_of(turns, f"{batch.id}:{second.id}")
    assert git(later, "rev-parse", "HEAD") == sha and (later / "shared.txt").is_file()


def _land(repo, rows=None, **kw):
    rows = rows or [qrow("RT-A", heading="One", assignee="inst-a"), qrow("RT-B", heading="Two", assignee="inst-a")]
    d, turns, batch = lanes_over(repo, rows, **kw)
    shas = {}
    for lane, (name, text) in zip(batch.lanes, [("a.txt", "a\n"), ("b.txt", "b\n")]):
        shas[lane.id] = commit_in(worktree_of(turns, f"{batch.id}:{lane.id}"), name, text)
        turns.settle(f"{batch.id}:{lane.id}", Outcome(Verdict.DONE, report="ok"))
    assert d.load(WS, batch.id).state is BatchState.READY_TO_LAND
    return d, turns, batch, shas


def test_landing_never_pushes_before_approve(repo):
    d, turns, batch, shas = _land(repo)
    main_before = git(repo.origin, "rev-parse", "main")
    landing = d.land(WS, batch.id)
    assert landing.state is BatchState.LANDING and landing.landing.state is LaneState.RUNNING
    land = worktree_of(turns, f"{batch.id}:LAND:1")
    assert land.name == f"clone-{batch.id}-land".lower()
    assert git(land, "rev-parse", "--abbrev-ref", "HEAD") == f"land/{batch.id}"
    for sha in shas.values():
        git(land, "merge-base", "--is-ancestor", sha, "HEAD")
    assert len(git(land, "rev-list", "--merges", "origin/main..HEAD").splitlines()) == 2  # --no-ff
    assert "Merged --no-ff:" in turns.sent[f"{batch.id}:LAND:1"][0]
    assert git(repo.origin, "rev-parse", "main") == main_before
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green: 4 passed"))
    d.executor.wait_for_gates(120)
    assert d.executor._gate.threads == [f"batch-gate-{batch.id}:LAND:1"], "the gate runs off the settle's thread"
    waiting = d.load(WS, batch.id)
    assert waiting.state is BatchState.AWAITING_APPROVAL
    assert waiting.landing.commits == (git(land, "rev-parse", "HEAD"),)
    (receipt,) = waiting.gate_receipts
    assert receipt.command == LANDING_GATE and receipt.exit_code == 0 and receipt.slot == "hermes"
    assert receipt.summary == "=== Summary: 3 files, 12 tests passed, 0 failed ==="
    assert receipt.sha == git(land, "rev-parse", "HEAD")
    log = (land.with_name(land.name + "-scratch") / "gate-hermes.log").read_text(encoding="utf-8")
    assert "ran in" in log and land.name in log.replace("\\", "/")
    assert git(repo.origin, "rev-parse", "main") == main_before
    landed = d.approve(WS, batch.id)
    assert landed.state is BatchState.LANDED and landed.landing_sha == git(land, "rev-parse", "HEAD")
    assert git(repo.origin, "rev-parse", "main") == landed.landing_sha


def test_approve_refuses_a_moved_main_and_pushes_nothing(repo):
    """RT-WORK-STALE-APPROVAL-HOLDS-LANDING: an Approve refused for a moved main sends the wave back to
    READY_TO_LAND (freeing the machine's one landing slot), and its land again merges the fresh tip so the next
    Approve passes. Killing mutations, each red recorded: ``approve`` without ``_approve_contended`` -> the wave
    stays AWAITING_APPROVAL and still holds the slot, red; ``_land`` without the tip merge on a standing landing
    worktree -> the land again merges nothing (no "Merged --no-ff: origin/main"), red."""

    d, turns, batch, _shas = _land(repo)
    d.land(WS, batch.id)
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green"))
    d.executor.wait_for_gates(120)
    other = repo.tmp / "other"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True, capture_output=True)
    moved = commit_in(other, "c.txt", "c\n")
    git(other, "push", "-q", "origin", "HEAD:main")
    assert d._landing_elsewhere("BATCH-OTHER") == batch.id
    with pytest.raises(WorkRefused) as refused:
        d.approve(WS, batch.id)
    assert refused.value.reason is Reason.PUSH_CONTENDED
    assert git(repo.origin, "rev-parse", "main") == moved
    assert d.load(WS, batch.id).state is BatchState.READY_TO_LAND
    assert d._landing_elsewhere("BATCH-OTHER") is None, "a wave no Approve can pass holds no landing slot"
    d.land(WS, batch.id)
    assert "Merged --no-ff: origin/main" in turns.sent[f"{batch.id}:LAND:2"][0]
    turns.settle(f"{batch.id}:LAND:2", Outcome(Verdict.DONE, report="green"))
    d.executor.wait_for_gates(120)
    landed = d.approve(WS, batch.id)
    assert landed.state is BatchState.LANDED
    assert git(repo.origin, "merge-base", "--is-ancestor", moved, "main") == ""


def test_approve_lands_over_the_dispatchers_own_bookkeeping_on_main(repo):
    """RT-WORK-APPROVE-REFUSED-BY-OWN-BOOKKEEPING: on a brain slot the dispatcher appends the batch's own manifest
    lines to ``main`` after ``land/<batch>`` was cut, and Approve answered "main moved; land again" forever.
    A tip that gained only ``…/50 — Agent Handoffs/batches/…`` commits is merged onto the gated HEAD and pushed;
    the landing worktree stays at the gated HEAD. Killing mutation: ``check_ff`` without its
    ``_tip_moved_by_bookkeeping_only`` arm -> refused ``push_contended``, red."""

    d, turns, batch, _shas = _land(repo)
    d.land(WS, batch.id)
    land = worktree_of(turns, f"{batch.id}:LAND:1")
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green"))
    d.executor.wait_for_gates(120)
    gated = git(land, "rev-parse", "HEAD")
    other = repo.tmp / "other"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True, capture_output=True)
    manifest = Path("Brain") / "50 — Agent Handoffs" / "batches"
    (other / manifest).mkdir(parents=True)
    moved = commit_in(other, (manifest / f"{batch.id}.md").as_posix(), "awaiting approval\n")
    git(other, "push", "-q", "origin", "HEAD:main")
    landed = d.approve(WS, batch.id)
    assert landed.state is BatchState.LANDED
    main = git(repo.origin, "rev-parse", "main")
    assert landed.landing_sha == main
    assert git(repo.origin, "rev-list", "--parents", "-n", "1", "main").split()[1:] == [gated, moved]
    assert git(land, "rev-parse", "HEAD") == gated
    assert git(repo.origin, "show", f"main:{(manifest / f'{batch.id}.md').as_posix()}") == "awaiting approval"


def test_approve_still_refuses_a_tip_that_moved_beside_the_bookkeeping(repo):
    """A bookkeeping commit AND anyone else's file: still ``push_contended``, nothing pushed. Killing mutation:
    ``is_bookkeeping`` answering True for every path -> approved, red."""

    d, turns, batch, _shas = _land(repo)
    d.land(WS, batch.id)
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green"))
    d.executor.wait_for_gates(120)
    other = repo.tmp / "other"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True, capture_output=True)
    (other / "50 — Agent Handoffs" / "batches").mkdir(parents=True)
    commit_in(other, f"50 — Agent Handoffs/batches/{batch.id}.md", "landing\n")
    moved = commit_in(other, "batches.txt", "someone else\n")
    git(other, "push", "-q", "origin", "HEAD:main")
    with pytest.raises(WorkRefused) as refused:
        d.approve(WS, batch.id)
    assert refused.value.reason is Reason.PUSH_CONTENDED
    assert git(repo.origin, "rev-parse", "main") == moved


def test_a_local_landing_lands_over_bookkeeping_through_the_checkout(tmp_path, monkeypatch):
    """The default brain (no remote, ``main`` checked out): the manifest commit on ``main`` after the cut is merged
    and ``main`` fast-forwards through its checkout to the merge, clean. Killing mutation: ``check_ff``
    without its ``_tip_moved_by_bookkeeping_only`` arm -> refused ``push_contended``, red."""

    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(key, "t")
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, "t@t.invalid")
    landing = _local_landing(tmp_path)
    batches = landing.clone / "Brain" / "50 — Agent Handoffs" / "batches"
    batches.mkdir(parents=True)
    (batches / "B.md").write_text("awaiting approval\n", encoding="utf-8")
    landing.git(landing.clone, "add", "Brain")
    landing.git(landing.clone, "commit", "-q", "-m", "B:awaiting_approval")
    lane_git = LaneGit()
    assert lane_git.check_ff(landing.site) == landing.head
    pushed = lane_git.catch_up(landing.site, landing.head)
    lane_git.push_ff(landing.site, pushed)
    assert landing.git(landing.clone, "rev-parse", "HEAD").strip() == pushed != landing.head
    assert landing.git(landing.clone, "status", "--porcelain") == ""
    assert (landing.clone / "batch.md").read_text(encoding="utf-8") == "landed\n"
    assert (batches / "B.md").read_text(encoding="utf-8") == "awaiting approval\n"


def test_a_red_gate_returns_the_batch_whatever_the_persona_said(repo, monkeypatch):
    d, turns, batch, _shas = _land(repo)
    monkeypatch.setenv("GATE_EXIT", "1")
    d.land(WS, batch.id)
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="all green"))
    d.executor.wait_for_gates(120)
    again = d.load(WS, batch.id)
    assert again.state is BatchState.READY_TO_LAND
    assert [g.exit_code for g in again.gate_receipts] == [1]


def test_a_commit_after_the_gate_is_not_approved(repo):
    d, turns, batch, _shas = _land(repo)
    main_before = git(repo.origin, "rev-parse", "main")
    d.land(WS, batch.id)
    land = worktree_of(turns, f"{batch.id}:LAND:1")
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green"))
    d.executor.wait_for_gates(120)
    assert d.load(WS, batch.id).state is BatchState.AWAITING_APPROVAL
    commit_in(land, "late.txt", "after the gate\n")
    with pytest.raises(WorkRefused) as refused:
        d.approve(WS, batch.id)
    assert refused.value.reason is Reason.GATE_NOT_GREEN
    assert git(repo.origin, "rev-parse", "main") == main_before


def test_a_conflicting_lane_is_named_and_the_landing_tree_stays_clean(repo):
    rows = [qrow("RT-A", heading="One", assignee="inst-a"), qrow("RT-B", heading="Two", assignee="inst-a")]
    d, turns, batch = lanes_over(repo, rows)
    for lane, text in zip(batch.lanes, ["one\n", "two\n"]):
        commit_in(worktree_of(turns, f"{batch.id}:{lane.id}"), "README.md", text)
        turns.settle(f"{batch.id}:{lane.id}", Outcome(Verdict.DONE, report="ok"))
    d.land(WS, batch.id)
    land = worktree_of(turns, f"{batch.id}:LAND:1")
    brief = turns.sent[f"{batch.id}:LAND:1"][0]
    assert f"Conflicted, merge it by hand first: q/{batch.id}/{batch.lanes[1].id}" in brief
    assert git(land, "status", "--porcelain") == ""


def test_one_landing_at_a_time_holds_the_machine(repo):
    d, _turns, batch, _shas = _land(repo)
    with batch_landing_lock():
        with pytest.raises(WorkRefused) as refused:
            d.land(WS, batch.id)
    assert refused.value.reason is Reason.LANDING_IN_PROGRESS
    assert d.load(WS, batch.id).state is BatchState.READY_TO_LAND


def test_the_run_workdir_outranks_the_ladder_and_a_missing_one_refuses(tmp_path):
    ladder = MissionChatWorkdir(path=str(tmp_path), source="user_home")
    there = tmp_path / "lane"
    there.mkdir()
    assert with_run_override(ladder, None) is ladder
    won = with_run_override(ladder, str(there))
    assert won.path == str(there.resolve()) and won.source == WORKDIR_SOURCE_RUN_OVERRIDE
    with pytest.raises(RunWorkdirRefused) as refused:
        with_run_override(ladder, str(tmp_path / "gone"))
    assert refused.value.reason == "missing"


def test_a_lane_turn_whose_worktree_is_gone_is_refused_not_grounded_on_the_ladder(tmp_path, monkeypatch):
    """RT-BATCH-RUN-WORKDIR-FAILS-OPEN: the admit phase refuses with a typed reason before anything runs."""

    from hermes_cli.harness_parts.persona.chat_turn_commit import admit

    emitted = []
    monkeypatch.setattr(admit, "_mission_chat_emit", lambda _args, data: emitted.append(data))
    turn = SimpleNamespace(
        args=SimpleNamespace(**{RUN_WORKDIR_ARG: str(tmp_path / "gone")}), instance=SimpleNamespace(id="inst-a"),
        normalized_persona="neko", session_id="root-lane", client_message_id="cm-1",
    )
    assert admit._AdmitPhases._admit_run_workdir(turn) == 2
    assert emitted[0]["ok"] is False and emitted[0]["reason"] == "run_workdir_unavailable"
    assert emitted[0]["run_workdir_reason"] == "missing"
    (tmp_path / "here").mkdir()
    turn.args = SimpleNamespace(**{RUN_WORKDIR_ARG: str(tmp_path / "here")})
    assert admit._AdmitPhases._admit_run_workdir(turn) is None
    turn.args = SimpleNamespace()
    assert admit._AdmitPhases._admit_run_workdir(turn) is None and len(emitted) == 1


def test_the_persona_turn_carries_the_lane_brief_and_workdir(tmp_path):
    instances = SimpleNamespace(get=lambda _id: SimpleNamespace(id="inst-a", persona_id="neko",
                                                               runtime_root=str(paths.store_root())))
    turns = PersonaTurnExecutor(instances=instances, root_of=lambda store, **_: "root-lane", wake=lambda: None,
                                workdir_of=lambda _instance: None)
    a = Assignment((RowRef("hermes", "q.md", "RT-A"),), "inst-a", Brief(title="t", objective="o"), "BATCH-X:L1")
    run = turns.start_from(a, {"batch_lane": "L1"}, message="the lane brief", workdir=str(tmp_path))
    entry = send_queue.find("root-lane", run.client_message_id)
    assert entry.args["message"] == "the lane brief" and entry.args[RUN_WORKDIR_ARG] == str(tmp_path)


def test_lane_git_refuses_a_path_that_is_not_a_worktree(repo):
    site = Site("hermes", Clone(repo.clone), repo.tmp / ".worktrees" / "clone-b-l9", "q/B/L9", "origin/main")
    site.worktree.mkdir(parents=True)
    (site.worktree / "stray.txt").write_text("x", encoding="utf-8")
    with pytest.raises(WorkRefused) as refused:
        LaneGit().ensure(site)
    assert refused.value.reason is Reason.WORKTREE_FAILED


FLUTTER_GATE = GATES_BY_TOOLCHAIN_KIND["flutter"][0]


def _settle_landing(d, turns, batch):
    d.land(WS, batch.id)
    turns.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green"))
    d.executor.wait_for_gates(120)
    return d.load(WS, batch.id)


def test_the_landing_gate_runs_each_slots_own_command(repo):
    launcher = _init_repo(repo.tmp / "launcher")
    gate = RecordingGate()
    rows = [qrow("RT-A", assignee="inst-a"), qrow("RT-L", assignee="inst-a", slot="launcher")]
    d, turns, batch, _shas = _land(repo, rows, clones={"launcher": launcher.clone}, gate=gate,
                                   slot_gates={"hermes": (LANDING_GATE,), "launcher": (FLUTTER_GATE,)})
    assert dict(batch.landing.lane.gates) == {"hermes": (LANDING_GATE,), "launcher": (FLUTTER_GATE,)}
    waiting = _settle_landing(d, turns, batch)
    by_root = {Path(cwd).parent.parent: argv for argv, cwd in gate.calls}
    assert len(gate.calls) == 2
    assert by_root[repo.tmp.resolve()][-2:] == ["scripts/run_tests_bundled.sh", "tests"]
    assert by_root[launcher.tmp.resolve()] == ["dart", "tool/heavy_run/run.dart", "--", "dart", "tool/run_tier.dart"]
    assert {g.slot: g.command for g in waiting.gate_receipts} == {"hermes": LANDING_GATE, "launcher": FLUTTER_GATE}
    assert waiting.state is BatchState.AWAITING_APPROVAL


def test_a_slot_with_no_gate_is_a_red_receipt_without_a_subprocess(repo):
    gate = RecordingGate()
    d, turns, batch, _shas = _land(repo, gate=gate, slot_gates={})
    assert dict(batch.landing.lane.gates) == {"hermes": None}
    again = _settle_landing(d, turns, batch)
    assert gate.calls == [], "no gate declared runs nothing"
    (receipt,) = again.gate_receipts
    assert (receipt.slot, receipt.command, receipt.exit_code) == ("hermes", "", -1)
    assert receipt.summary == "no gate declared for slot hermes; set context.gate"
    assert again.state is BatchState.READY_TO_LAND
    with pytest.raises(WorkRefused) as refused:
        require_green(again.gate_receipts, ["hermes"])
    assert refused.value.reason is Reason.GATE_NOT_GREEN and "no gate declared" in str(refused.value)
    with pytest.raises(WorkRefused):
        d.approve(WS, batch.id)


def test_the_default_brain_is_green_without_a_subprocess(repo):
    gate = RecordingGate()
    d, turns, batch, _shas = _land(repo, gate=gate, slot_gates={"hermes": (GATE_NONE,)})
    waiting = _settle_landing(d, turns, batch)
    assert gate.calls == [], "the brain-only no-op starts no subprocess"
    (receipt,) = waiting.gate_receipts
    assert (receipt.command, receipt.exit_code, receipt.summary) == (GATE_NONE, 0, "no code to test: brain-only slot")
    assert waiting.state is BatchState.AWAITING_APPROVAL
    assert d.approve(WS, batch.id).state is BatchState.LANDED


def test_a_qa_namespace_landing_never_pushes_to_a_network_remote(tmp_path, monkeypatch):
    """RT-BATCH-QA-NAMESPACE-PUSH-FENCE: ``push_ff`` asks ``namespace.qa_blocked_push_url`` first. Every git call is
    a stub (``push`` included), so a regressed fence reds here without a network push. Killing mutation: drop the
    fence from ``push_ff`` -> the network URLs reach the stubbed ``push`` and this goes red."""

    from agent_runtime.install_roots import namespace

    calls: list[list[str]] = []
    push_url = {"value": ""}

    def stub(args, **kwargs):
        calls.append(list(args))
        stdout = push_url["value"] + "\n" if args[:2] == ["remote", "get-url"] else ""
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(namespace, "qa_namespace", lambda env=None: True)
    site = Site("hermes", Clone(tmp_path / "clone"), tmp_path / "wt", "land/B", "origin/main")
    for url in ("https://github.com/acme/brain.git", "git@github.com:acme/brain.git", "relative/brain.git", ""):
        push_url["value"] = url
        calls.clear()
        with pytest.raises(WorkRefused) as refused:
            LaneGit(run=stub).push_ff(site, "abc123")
        assert refused.value.reason is Reason.PUSH_REFUSED and "github" not in refused.value.detail, url
        assert not any(call[:1] == ["push"] for call in calls), url
    push_url["value"] = str(tmp_path / "origin.git")  # control: a local origin lands
    calls.clear()
    LaneGit(run=stub).push_ff(site, "abc123")
    assert ["push", "-q", "origin", "abc123:refs/heads/main"] in calls


def _local_landing(tmp_path: Path) -> SimpleNamespace:
    """A local clone with ``main`` checked out (the default brain's own checkout) and a landing worktree one
    commit ahead of it."""

    ident = ("-c", "user.name=t", "-c", "user.email=t@t.invalid")

    def git(repo: Path, *args: str) -> str:
        return subprocess.run(["git", *ident, "-C", str(repo), *args], check=True, capture_output=True,
                              text=True).stdout

    clone, land = tmp_path / "brain", tmp_path / "land"
    clone.mkdir()
    git(clone, "init", "-q", "-b", "main")
    (clone / "q.md").write_text("row\n", encoding="utf-8")
    git(clone, "add", "q.md")
    git(clone, "commit", "-q", "-m", "seed")
    git(clone, "worktree", "add", "-q", "-b", "land/B", str(land), "main")
    (land / "batch.md").write_text("landed\n", encoding="utf-8")
    git(land, "add", "batch.md")
    git(land, "commit", "-q", "-m", "landing")
    site = Site("brain", Clone(clone, local=True), land, "land/B", "main")
    return SimpleNamespace(git=git, clone=clone, site=site, head=git(land, "rev-parse", "HEAD").strip(),
                           seed=git(clone, "rev-parse", "main").strip())


def test_a_local_landing_moves_main_through_the_checkout_that_holds_it(tmp_path):
    """RT-WORK-DEFAULT-BRAIN-CHECKOUT-STALE-INDEX: a landing on a local board moved ``main`` with ``update-ref``
    under the default brain's checkout, whose index and files stayed at the old tip (the w1106d rows read as
    staged deletions) and every later Work write refused ``worktree_dirty``. Killing mutation: ``push_ff``'s local
    arm back to a bare ``update-ref`` -> the checkout reads ``D  batch.md`` and the file is absent, red."""

    landing = _local_landing(tmp_path)
    LaneGit().push_ff(landing.site, landing.head)
    assert landing.git(landing.clone, "rev-parse", "HEAD").strip() == landing.head
    assert landing.git(landing.clone, "status", "--porcelain") == ""
    assert (landing.clone / "batch.md").read_text(encoding="utf-8") == "landed\n"


def test_a_local_landing_refuses_when_the_checkout_cannot_fast_forward(tmp_path):
    """The user's own untracked ``batch.md`` is in the way: refused ``worktree_dirty``, ``main`` unmoved."""

    landing = _local_landing(tmp_path)
    (landing.clone / "batch.md").write_text("mine\n", encoding="utf-8")
    with pytest.raises(WorkRefused) as refused:
        LaneGit().push_ff(landing.site, landing.head)
    assert refused.value.reason is Reason.WORKTREE_DIRTY
    assert landing.git(landing.clone, "rev-parse", "main").strip() == landing.seed

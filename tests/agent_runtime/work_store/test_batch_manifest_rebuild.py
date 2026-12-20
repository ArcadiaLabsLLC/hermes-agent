"""Nothing hidden (dispatcher plan §3.4): a batch is rebuilt from its manifest note and its rows' claim
marks alone, the manifest lives in the workspace's default brain, written through the W2 writer.

Killing mutation (plan §6 B2): ``BatchDispatcher._run`` stops appending the lane's ``RUNNING`` line →
``test_rebuild_from_manifest_and_rows`` red (the rebuilt lane reads ``CLAIMED`` and a second dispatcher
would start it again).

RT-BATCH-PLANNED-STOP-SCOPE: ``LaneRecord.wire`` answering ``planned_rows`` from ``self.rows`` →
``test_a_started_lane_still_planned_answers_its_planned_refs`` red (empty scope before the claim).

RT-BATCH-LANE-WORKTREES-AND-USAGE: drop ``worktrees`` from ``manifest._LANE_KEYS`` →
``test_lane_worktrees_and_times_fold`` red (the RUNNING line's worktrees never reach the record).
"""

from __future__ import annotations
from tests.serve_authority import minted

from pathlib import Path
from types import SimpleNamespace

from agent_runtime.install_roots import roots
from agent_runtime.work import work_runs_dir
from agent_runtime.office import office_surface_path
from agent_runtime.work import BoardSource
from agent_runtime.work import BatchDispatcher
from agent_runtime.work import BatchState, LaneState
from agent_runtime.work import (
    BATCHES_DIR, BrainManifestStore, entry_line, fold, held_refs, manifest_path, parse,
)
from agent_runtime.work import Member
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.devices.gateway_identity import ensure_install_identity
from agent_runtime.store import WorkspaceStore
from agent_runtime.work import service
from agent_runtime.work import synced
from agent_runtime.work import Board
from agent_runtime.work import WorkEngine
from agent_runtime.work import Outcome, RunStatus, Verdict
from agent_runtime.work import RowRef
from agent_runtime.workspaces import machine_id
from tests.agent_runtime.persona_instance_mint import mint_free_floating

from batch_support import WS, FakeManifests, dispatcher, qrow
from contract_fakes import FakeExecutor, FakeSource

ROSTER = [Member("inst-a", "alice", "engineer")]


def test_line_round_trip_escapes_a_backtick():
    line = entry_line("2026-10-18T12:00:00+00:00", "lane L1", "CLAIMED", {"note": "a `code` span", "rows": []})
    assert line.count("`") == 2
    (entry,) = parse(line)
    assert (entry.subject, entry.word, entry.data["note"]) == ("lane L1", "CLAIMED", "a `code` span")


def test_rebuild_from_manifest_and_rows():
    source, manifests = FakeSource([qrow("RT-A", assignee="inst-a"), qrow("RT-B", heading="Seams", assignee="inst-a")]), \
        FakeManifests()
    first = dispatcher(source, manifests=manifests, roster=ROSTER)
    batch = first.start(WS, first.plan(WS).id)
    first.executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE))
    before = first.load(WS, batch.id)

    later = FakeExecutor()
    rebuilt = dispatcher(source, manifests=manifests, executor=later, roster=ROSTER)
    after = rebuilt.load(WS, batch.id)
    assert after == before
    assert [(lane.id, lane.state) for lane in after.lanes] == [("L1", LaneState.REPORTED), ("L2", LaneState.RUNNING)]
    assert after.lanes[1].run_id == f"run-{batch.id}:L2"
    rebuilt.tick()
    assert later.runs == {}, "a rebuilt dispatcher never starts a lane the manifest says is running"
    marks = rebuilt.status(WS, batch.id)["batches"][0]["marks"]
    assert marks == {"hermes/RT-A": "gone", "hermes/RT-B": "persona:inst-a"}
    assert fold(manifests.notes[WS][batch.id]) == before


def _view_over(root: Path, text: str, batch_id: str) -> SimpleNamespace:
    brain = root / "Harness_Brain"
    (brain / BATCHES_DIR).mkdir(parents=True)
    (brain / manifest_path(batch_id)).write_text(text, encoding="utf-8")
    (brain / "20 — Active Initiatives").mkdir(parents=True)
    board = Board(WS, "hermes", root, "Harness_Brain/20 — Active Initiatives", "main", None, False, True, False, root)
    return SimpleNamespace(boards=[board], read_roots={"hermes": root})


def test_held_refs_names_the_rows_of_live_lanes_only(tmp_path):
    source, manifests = FakeSource([qrow("RT-A", assignee="inst-a"), qrow("RT-B", heading="Seams", assignee="inst-a")]), \
        FakeManifests()
    d = dispatcher(source, manifests=manifests, roster=ROSTER)
    batch = d.start(WS, d.plan(WS).id)
    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE))
    view = _view_over(tmp_path, manifests.notes[WS][batch.id], batch.id)
    assert held_refs(WS, view) == {batch.lanes[1].rows[0]}


def test_the_engine_skips_a_row_a_batch_lane_holds(tmp_path):
    queue = tmp_path / "Harness_Brain" / "20 — Active Initiatives"
    queue.mkdir(parents=True)
    (queue / "q.md").write_text("---\ntype: queue\n---\n\n## Open\n\n"
                                "- **`RT-A` — a** · READY 2026-10-18 · **TAKEN 2026-10-18 persona:inst-a**\n",
                                encoding="utf-8")
    board = Board("ws-e", "hermes", tmp_path, "Harness_Brain/20 — Active Initiatives", "main", None, False, True, False,
                  tmp_path)
    view = SimpleNamespace(boards=[board], writers={"hermes": SimpleNamespace(worktree=tmp_path)},
                           read_roots={"hermes": tmp_path})
    ref = RowRef("hermes", "Harness_Brain/20 — Active Initiatives/q.md", "RT-A")
    for held, started in ((set(), 1), ({ref}, 0)):
        executor = FakeExecutor()
        engine = WorkEngine(executor=executor, sync=lambda _ws: view, workspaces=lambda: ["ws-e"],
                            held=lambda _ws, _view, held=held: held)
        engine.tick()
        assert len(executor.runs) == started
        for path in work_runs_dir("ws-e").glob("*.json"):
            path.unlink()


def test_the_manifest_lives_in_the_default_brain_through_the_writer():
    ws = WorkspaceStore().create(name="Desk").id
    surface = office_surface_path(ws)
    surface.parent.mkdir(parents=True, exist_ok=True)
    surface.write_text("{}", encoding="utf-8")
    ensure_install_identity(roots.store_root())
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    assert caps["default_brain"][ws]["state"] == "missing"
    owner = next(row["owner"] for row in caps["owners"] if row["workspace_id"] == ws)
    service.work_request("create_brain", {"install_id": caps["install_id"], "owner": owner, "request_id": "setup"}, minted("runtime.work.create_brain", caller=STDIO_OWNER))
    alice = mint_free_floating("alice")
    for i, title in enumerate(("Review", "Ship")):
        service.work_request("start", {"install_id": caps["install_id"], "owner": owner, "request_id": f"r{i}",
                                  "title": title, "assignee": f"persona:{alice.id}"}, minted("runtime.work.start", caller=STDIO_OWNER))
    executor, manifests = FakeExecutor(), BrainManifestStore()
    d = BatchDispatcher(source_for=BoardSource, manifests=manifests, executor=executor, machine=machine_id,
                        roster=lambda _ws: [Member(alice.id, alice.persona_id, alice.role)],
                        workspaces=lambda: [ws])
    executor.on_settle(d.settled)
    batch = d.start(ws, d.plan(ws).id)
    assert [lane.state for lane in batch.lanes] == [LaneState.RUNNING]
    view = synced(ws)
    brain = view.read_roots["brain"] / "Work_Brain"
    text = (brain / manifest_path(batch.id)).read_text(encoding="utf-8")
    assert text.startswith("---\ntype: batch\n") and f"owner_machine: {machine_id()}" in text
    assert (brain / BATCHES_DIR / batch.id / "L1.md").is_file()
    rows = [row for board in view.boards for row in BoardSource(ws).rows(ws, slot=board.slot)]
    assert {row.taken.who for row in rows} == {f"persona:{alice.id}"}
    assert held_refs(ws, view) == {row.ref for row in rows}
    manifests.append(ws, batch.id, ["- replayed line"], f"{batch.id}:L1:running")
    assert "replayed line" not in (synced(ws).read_roots["brain"] / "Work_Brain" / manifest_path(batch.id)).read_text(
        encoding="utf-8"), "a repeated request id is a replay"
    executor.statuses[batch.lanes[0].run_id] = RunStatus.RUNNING
    executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE))
    assert BoardSource(ws).rows(ws) == []
    landed = d.load(ws, batch.id)
    assert landed.state is BatchState.READY_TO_LAND and landed.lanes[0].done_rows == 2
    lines = [entry.word for entry in parse((synced(ws).read_roots["brain"] / "Work_Brain" /
                                            manifest_path(batch.id)).read_text(encoding="utf-8"))]
    assert lines == ["STARTED", "CLAIMED", "RUNNING", "REPORTED", "READY_TO_LAND"]


def test_lane_worktrees_and_times_fold():
    """RT-BATCH-LANE-WORKTREES-AND-USAGE: the RUNNING line carries the lane's worktrees (the lane executor's
    sites) and the fold keeps them and each lane state's ``at``; the wire answers both."""
    from dataclasses import replace

    source, manifests, executor = FakeSource([qrow("RT-A", assignee="inst-a")]), FakeManifests(), FakeExecutor()
    started = executor.start
    site = "/work/.worktrees/hermes-agent-BATCH-L1"
    executor.start = lambda a: replace(started(a), worktrees=(site,))
    d = dispatcher(source, manifests=manifests, executor=executor, roster=ROSTER)
    batch = d.start(WS, d.plan(WS).id)
    stamp = "2026-10-18T12:00:00+00:00"
    running = d.load(WS, batch.id).lanes[0]
    assert running.state is LaneState.RUNNING and running.worktrees == (site,)
    assert running.at == {"CLAIMED": stamp, "RUNNING": stamp}
    later = "2026-10-18T13:30:00+00:00"
    text = manifests.notes[WS][batch.id] + entry_line(later, "lane L1", "REPORTED", {"verdict": "done"}) + "\n"
    settled = fold(text).lanes[0]
    assert settled.state is LaneState.REPORTED and settled.worktrees == (site,)
    assert settled.at == {"CLAIMED": stamp, "RUNNING": stamp, "REPORTED": later}
    wire = settled.wire()
    assert (wire["worktrees"], wire["claimed_at"], wire["running_at"], wire["settled_at"]) == (
        [site], stamp, stamp, later)
    assert running.wire()["settled_at"] is None
    # A lane executor that cut no site writes no ``worktrees`` key; the fold reads an empty tuple.
    plain = dispatcher(FakeSource([qrow("RT-B", assignee="inst-a")]), roster=ROSTER)
    plain_batch = plain.start(WS, plain.plan(WS).id)
    assert plain.load(WS, plain_batch.id).lanes[0].worktrees == ()


def test_a_started_lane_still_planned_answers_its_planned_refs():
    """RT-BATCH-PLANNED-STOP-SCOPE: a STARTED wave whose lane has no CLAIMED line yet answers the plan's exact
    four-part refs as ``planned_rows`` (``rows`` stays the claim's truth, empty); once claimed, ``planned_rows``
    is empty and ``rows`` carries the claim."""
    source, manifests = FakeSource([qrow("RT-A", assignee="inst-a")]), FakeManifests()
    d = dispatcher(source, manifests=manifests, roster=ROSTER)
    batch = d.start(WS, d.plan(WS).id)
    text = manifests.notes[WS][batch.id]
    started = "".join(line + "\n" for line in text.split("\n") if line and " CLAIMED " not in line
                      and " RUNNING " not in line)
    planned = fold(started).lanes[0]
    assert planned.state is LaneState.PLANNED and planned.rows == ()
    wire = planned.wire()
    assert wire["rows"] == [] and wire["planned_rows"] == [ref.items() for ref in planned.lane.rows] != []
    claimed = d.load(WS, batch.id).lanes[0].wire()
    assert claimed["planned_rows"] == [] and claimed["rows"] == wire["planned_rows"]

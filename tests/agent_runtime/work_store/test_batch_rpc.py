"""``runtime.batch.status | land | approve``: a batch is a task (owner ruling 2026-12-21). Three console methods,
deferred off the reader lane, scoped like Work, refusals typed; land merges a task's lane branches and approve
answers at once while its gate and push run as a one-shot."""

from __future__ import annotations
from tests.serve_authority import minted

import subprocess
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.office import office_surface_path
from agent_runtime.rpc_methods import batch as batch_rpc
from agent_runtime.vocabulary import STDIO_OWNER, UNKNOWN_CALLER
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.serve import handle_request, method_tier
from agent_runtime.serve import DEFERRED, RpcContext
from agent_runtime.store import WorkspaceStore
from agent_runtime.work import service
from agent_runtime.work import WorkScope
from agent_runtime.work import BATCH_OPERATIONS, Reason, WorkRefused, batch_request
from agent_runtime.work.boards.batch import landing
from agent_runtime.work.boards.batch.lane_git import Clone, landing_site


def test_three_console_methods_deferred(monkeypatch):
    calls, replies = [], []
    monkeypatch.setattr(batch_rpc, "batch_request", lambda operation, params, caller: calls.append(operation) or {"v": 1})
    assert BATCH_OPERATIONS == ("status", "land", "approve")
    for operation in BATCH_OPERATIONS:
        name = "runtime.batch." + operation
        request = {"jsonrpc": "2.0", "id": operation, "method": name, "params": {}}
        assert method_tier(name) == "console"
        assert "error" in handle_request(request, RpcContext(caller=UNKNOWN_CALLER))
        context = RpcContext(caller=STDIO_OWNER, spawn_reply=lambda job: replies.append(job) or True)
        assert handle_request(request, context) is DEFERRED and operation not in calls
        assert replies.pop()()["result"] == {"v": 1} and calls[-1] == operation


def test_a_refusal_carries_its_reason_and_a_crash_leaks_nothing(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise WorkRefused(Reason.LANDING_IN_PROGRESS, "TASK-A")
    monkeypatch.setattr(batch_rpc, "batch_request", refuse)
    reply = batch_rpc._batch_reply("r", "land", {}, RpcContext(caller=STDIO_OWNER))
    assert reply["error"]["code"] == 4090
    assert reply["error"]["data"] == {"reason": "landing_in_progress", "detail": "TASK-A"}

    def crash(*_args, **_kwargs):
        raise RuntimeError("private token")
    monkeypatch.setattr(batch_rpc, "batch_request", crash)
    reply = batch_rpc._batch_reply("r", "status", {}, RpcContext(caller=STDIO_OWNER))
    assert reply["error"]["data"]["reason"] == "work_outcome_unknown" and "private" not in str(reply)


@pytest.fixture
def scope():
    ws = WorkspaceStore().create(name="Desk").id
    surface = office_surface_path(ws)
    surface.parent.mkdir(parents=True, exist_ok=True)
    surface.write_text("{}", encoding="utf-8")
    install = ensure_install_identity(roots.store_root()).install_id
    assert ws in service.workspace_ids()
    return SimpleNamespace(ws=ws, params={"install_id": install, "owner": WorkScope(install, ws).owner}, install=install)


def test_a_request_resolves_its_owners_workspace_and_refuses_everyone_else(scope, monkeypatch):
    calls = []
    monkeypatch.setattr(landing, "land", lambda ws, task: calls.append((ws, task)) or {"id": task})
    out = batch_request("land", {**scope.params, "batch_id": "TASK-A"}, minted("runtime.batch.land", caller=STDIO_OWNER))
    assert out == {"version": 1, "install_id": scope.install, "owner": scope.params["owner"], "batch": {"id": "TASK-A"}}
    assert calls == [(scope.ws, "TASK-A")]
    for bad in ({**scope.params, "owner": "nobody"}, {**scope.params, "install_id": "other"}):
        with pytest.raises(WorkRefused) as refused:
            batch_request("land", {**bad, "batch_id": "TASK-A"}, minted("runtime.batch.land", caller=STDIO_OWNER))
        assert refused.value.reason is Reason.OWNER_CHANGED
    with pytest.raises(WorkRefused) as denied:
        batch_request("land", scope.params, minted("runtime.batch.land", caller=UNKNOWN_CALLER))
    assert denied.value.reason is Reason.DENIED
    # The id names git branches and worktrees: only a row id's shape reaches git.
    for bad_id in ("../../etc", "task-a", "TASK A", ""):
        with pytest.raises(WorkRefused) as invalid:
            batch_request("land", {**scope.params, "batch_id": bad_id}, minted("runtime.batch.land", caller=STDIO_OWNER))
        assert invalid.value.reason is Reason.INVALID
    assert calls == [(scope.ws, "TASK-A")]


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def test_land_merges_a_tasks_lanes_and_approve_gates_and_pushes_them(tmp_path, monkeypatch):
    """A task's rows are its lanes; their branches land together. Killing mutations: ``land`` skips a lane
    branch (the landing lacks ``two.txt``, red); ``approve`` pushes without ``require_green`` (the red gate's
    landing reaches origin, red); ``approve`` runs the gate before it answers (no job is left to run, red)."""

    from agent_runtime.work.boards import sync
    from agent_runtime.work.boards.work_store import board
    from agent_runtime.work.boards.work_store.engine import claimant
    from agent_runtime.work.boards.work_store.grammar.rows import Claim

    origin, code = tmp_path / "origin.git", tmp_path / "code"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(code)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t")):
        _git(code, "config", key, value)
    (code / "base.txt").write_text("base\n")
    _git(code, "add", ".")
    _git(code, "commit", "-qm", "base")
    _git(code, "push", "-q", "origin", "main")
    for lane, name in (("ROW-1", "one.txt"), ("ROW-2", "two.txt")):
        _git(code, "switch", "-qc", f"q/TASK-A/{lane}", "main")
        (code / name).write_text(lane)
        _git(code, "add", ".")
        _git(code, "commit", "-qm", lane)
    _git(code, "switch", "-q", "main")
    # A lane's claim names its branch; the row tool and a schedule fire compare the claim without it.
    claim = Claim("2026-12-21", claimant("inst-a", "q/TASK-A/ROW-1"))
    assert claim.branch == "q/TASK-A/ROW-1" and claim.place == claimant("inst-a") and claim.persona_instance_id == "inst-a"

    open_rows = [SimpleNamespace(ref=SimpleNamespace(id="ROW-1", slot="code", note="q.md"), taken=claim)]
    monkeypatch.setattr(landing, "_clones", lambda _ws: [("code", Clone(code, "main"))])
    monkeypatch.setattr(sync, "observed", lambda _ws: SimpleNamespace(boards=["board"]))
    monkeypatch.setattr(board, "board_rows", lambda _board: list(open_rows))
    gates = {"code": ("false",)}
    monkeypatch.setattr(landing, "slot_gates", lambda _ws: gates)

    batch = landing.status("ws")["batches"][0]
    assert batch["id"] == "TASK-A" and batch["state"] == "STARTED"
    assert [lane["id"] for lane in batch["lanes"]] == ["ROW-1", "ROW-2"]
    assert batch["lanes"][0]["rows"] == [["code", "q.md", "ROW-1"]] and batch["lanes"][0]["persona"] == "inst-a"
    with pytest.raises(WorkRefused) as early:
        landing.land("ws", "TASK-A")
    assert early.value.reason is Reason.STATE_TRANSITION_INVALID

    open_rows.clear()  # both rows closed: they left the board, their branches stay
    assert landing.status("ws", "TASK-A")["batches"][0]["state"] == "READY_TO_LAND"
    landed = landing.land("ws", "TASK-A")
    worktree = landing_site(Clone(code, "main"), "code", "TASK-A").worktree
    assert landed["state"] == "AWAITING_APPROVAL" and landed["offers"]["approve"]["offered"]
    assert (worktree / "one.txt").exists() and (worktree / "two.txt").exists()

    # approve answers at once, APPROVING; the gate and the push run after it, as a one-shot.
    jobs = []
    approving = landing.approve("ws", "TASK-A", spawn=jobs.append)
    assert approving["state"] == "APPROVING" and not approving["offers"]["approve"]["offered"]
    assert landing.status("ws", "TASK-A")["batches"][0]["state"] == "APPROVING"
    jobs.pop()()
    red = landing.status("ws", "TASK-A")["batches"][0]
    assert red["state"] == "AWAITING_APPROVAL" and red["gate_receipts"][0]["exit_code"] == 1
    assert _git(origin, "rev-parse", "main") == _git(code, "rev-parse", "main")

    gates["code"] = ("true",)
    assert landing.approve("ws", "TASK-A", spawn=jobs.append)["state"] == "APPROVING"
    jobs.pop()()
    done = landing.status("ws", "TASK-A")["batches"][0]
    assert done["state"] == "LANDED" and done["landing_sha"] == _git(origin, "rev-parse", "main")
    assert done["gate_receipts"][0]["exit_code"] == 0
    assert _git(origin, "show", "main:two.txt") == "ROW-2"
    with pytest.raises(WorkRefused) as again:
        landing.approve("ws", "TASK-A")
    assert again.value.reason is Reason.STATE_TRANSITION_INVALID
    with pytest.raises(WorkRefused) as missing:
        landing.status("ws", "TASK-B")
    assert missing.value.reason is Reason.BATCH_MISSING

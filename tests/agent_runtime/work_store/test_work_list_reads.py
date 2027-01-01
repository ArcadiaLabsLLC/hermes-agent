"""``runtime.work.list`` reads every board it can: a brain hermes just created, and the boards beside a failing one.

RT-WORK-LIST-READS-CREATED-BRAIN: ``create_brain`` commits the slot's brain in hermes's own worktree and
pushes it; the operator's checkout never holds it, so the list must find it in that worktree.
RT-WORK-LIST-ONE-BOARD-REFUSAL: one board's sync refusal is that board's ``refused``, never the list's.
Both found live (launcher MC-WORKSPACE-TODO-ALL-PROJECTS, w1101d steps 4 and 5).
"""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
from agent_runtime.work import WorkScope

from agent_runtime.work import listing as work_listing
from agent_runtime.work import store as work_store
from agent_runtime.work import sync as work_sync
from agent_runtime.workspaces import bind
from agent_runtime.workspace_admin.workspace_slot_declare import declare

T0 = "2026-11-02T10:00:00+00:00"
NOTE = "Launcher_Brain/20 — Active Initiatives/q.md"
HEAD = "---\ntype: queue\nprogram: test\n---\n\n## Open\n\n"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _repo(tmp_path: Path, name: str, row_id: str | None) -> SimpleNamespace:
    """A bare origin and a clone of it; with ``row_id`` a brain holding that row, else only a README."""

    origin = tmp_path / f"{name}.git"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    clone = tmp_path / name
    git("clone", "-q", str(origin), str(clone), cwd=tmp_path)
    if row_id is None:
        (clone / "README.md").write_text("no brain here\n", encoding="utf-8")
    else:
        (clone / NOTE).parent.mkdir(parents=True)
        (clone / NOTE).write_text(HEAD + f"- **`{row_id}` — a row** · READY 2026-11-02\n", encoding="utf-8",
                                  newline="\n")
    git("add", "-A", cwd=clone)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "seed", cwd=clone)
    git("push", "-q", "origin", "main", cwd=clone)
    return SimpleNamespace(origin=origin, clone=clone, url=f"https://example.com/{name}.git")


def _slots(workspace: str, **repos: SimpleNamespace) -> None:
    """Declare one slot per repo on the workspace and bind each to its clone here."""

    declare(workspace, [{"name": name, "repo": {"clone_url": repo.url, "default_branch": "main"}}
                        for name, repo in repos.items()], issued_at=T0, machine="m")
    for name, repo in repos.items():
        bind(workspace, name, str(repo.clone), issued_at=T0)


def _rows(board: dict) -> list[str]:
    return [row["id"] for queue in board["queues"] for row in queue["rows"]]


def test_a_brain_create_brain_made_lists_at_once(tmp_path, workspace):
    """Mutation: drop the worktree arm (``worktree_brain`` returns ``board``) -> the board lists no queue."""
    repo = _repo(tmp_path, "bare", None)
    _slots(workspace, launcher=repo)
    scope = WorkScope("install", workspace)
    made = work_store.create_brain(scope, {"request_id": "brain-1", "slot": "launcher"}, "operator")
    assert made["receipt"]["pushed"] is True
    # The operator's checkout never holds the brain: it lives in hermes's worktree and at the origin's tip.
    assert not (repo.clone / "Work_Brain").exists()
    (board,) = work_listing.list_work(scope, {})["boards"]
    assert (board["brain_dir"], board["readable"]) == ("Work_Brain/20 — Active Initiatives", True)
    assert [queue["note"] for queue in board["queues"]] == ["Work_Brain/20 — Active Initiatives/work-queue.md"]
    # A second create answers the brain it already made, writing nothing.
    again = work_store.create_brain(scope, {"request_id": "brain-2", "slot": "launcher"}, "operator")
    assert again["receipt"] is None


def _two(tmp_path: Path, workspace: str) -> SimpleNamespace:
    alpha, beta = _repo(tmp_path, "alpha", "AL-1"), _repo(tmp_path, "beta", "BE-1")
    _slots(workspace, alpha=alpha, beta=beta)
    scope = WorkScope("install", workspace)
    worktree = work_sync.synced(workspace).writers["beta"].worktree
    lock = Path(git("rev-parse", "--path-format=absolute", "--git-path", "index.lock", cwd=worktree).strip())
    lock.write_bytes(b"")  # a git that crashed (or still runs) holding beta's worktree index
    return SimpleNamespace(scope=scope, lock=lock)


def test_one_boards_refusal_is_that_boards_answer_and_every_other_board_lists(tmp_path, workspace):
    """Mutation: re-raise in ``synced``'s per-board ``except`` -> the whole list refuses."""
    two = _two(tmp_path, workspace)
    alpha, beta = work_listing.list_work(two.scope, {})["boards"]
    assert (alpha["slot"], _rows(alpha), alpha["refused"]) == ("alpha", ["AL-1"], None)
    assert (beta["slot"], beta["readable"], beta["queues"]) == ("beta", False, [])
    assert beta["refused"]["reason"] == "index_locked" and "index.lock" in beta["refused"]["detail"]
    # A write naming the refused board answers its refusal, not ``no_brain``.
    try:
        work_listing.inspect(two.scope, {"slot": "beta", "task_id": "BE-1"})
    except work_store.WorkRefused as refused:
        assert refused.reason.value == "index_locked"
    else:
        raise AssertionError("inspect of a refused board answered")


def test_a_held_lock_is_index_locked_and_a_stale_one_is_moved_aside(tmp_path, workspace):
    """Mutation: drop the ``_INDEX_LOCKED`` arm of ``_must`` -> ``branch_missing``; drop the heal -> beta refused."""
    two = _two(tmp_path, workspace)
    assert work_listing.list_work(two.scope, {})["boards"][1]["refused"]["reason"] == "index_locked"
    old = two.lock.stat().st_mtime - 3600
    os.utime(two.lock, (old, old))
    alpha, beta = work_listing.list_work(two.scope, {})["boards"]
    assert (_rows(alpha), _rows(beta), beta["refused"]) == (["AL-1"], ["BE-1"], None)
    assert not two.lock.exists() and list(two.lock.parent.glob("index.lock.stale-*"))


def test_an_old_closed_row_stays_in_the_history_and_the_board_reads_whole(tmp_path, workspace):
    """Closed rows older than a rule for live rows were hidden, and the board said it could not be read whole.
    Mutation: judge a closed row's segments as a live row's -> ``complete`` is False and ``done`` 0."""
    repo = _repo(tmp_path, "alpha", "AL-1")
    archive = repo.clone / "Launcher_Brain/80 — Archive/Queues/q-2026-10.md"
    archive.parent.mkdir(parents=True)
    old = "".join(f"- **`{row_id}` — {row_id}{says} · DONE 2026-10-20 here\n" for row_id, says in {
        "OLD-1": "** · RULED owner 2026-10-01: yes", "OLD-2": "** · OWNER RULING 2026-10-01: yes",
        "OLD-3": "** · waits: v0.1 · waits: a mac", "OLD-4": ""}.items())

    def listed(text: str) -> tuple:
        archive.write_text(f"---\ntype: queue-archive\nmonth: 2026-10\n---\n\n{text}", encoding="utf-8", newline="\n")
        git("add", "-A", cwd=repo.clone)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "archive", cwd=repo.clone)
        git("push", "-q", "origin", "main", cwd=repo.clone)
        counts = work_listing.list_work(WorkScope("install", workspace), {"history_month": "2026-10"})["counts"]
        return counts["open"], counts["done"], counts["complete"]

    _slots(workspace, alpha=repo)
    assert listed(old) == (1, 4, True)
    # A closed row with no outcome is truly unreadable: still said, never counted.
    assert listed(old + "- **`OLD-5` — x** · READY 2026-10-01\n") == (1, 4, False)


def _synced_slots(monkeypatch) -> list[str]:
    """Every ``Writer.sync`` from here on, by the board's slot (a sync is a worktree add, fetch and reset)."""

    seen: list[str] = []
    real = work_store.Writer.sync

    def sync(self, *args, **kwargs):
        if threading.current_thread() is threading.main_thread():  # not the push behind an answer
            seen.append(self.board.slot)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(work_store.Writer, "sync", sync)
    return seen


def test_a_start_syncs_only_the_board_it_writes(tmp_path, workspace, monkeypatch):
    """RT-WORK-START-SYNCS-EVERY-BOARD. Mutation: ``_create_target`` syncs ``synced(workspace_id)`` (every board)
    -> beta is synced too, red."""
    alpha, beta = _repo(tmp_path, "alpha", "AL-1"), _repo(tmp_path, "beta", "BE-1")
    _slots(workspace, alpha=alpha, beta=beta)
    scope = WorkScope("install", workspace)
    seen = _synced_slots(monkeypatch)
    made = work_store.start(scope, {"request_id": "s1", "title": "One"}, "operator")
    assert made["task"]["slot"] == "alpha" and set(seen) == {"alpha"}
    seen.clear()
    named = work_store.start(scope, {"request_id": "s2", "title": "Two", "slot": "beta"}, "operator")
    assert named["task"]["slot"] == "beta" and set(seen) == {"beta"}


def test_a_start_passes_a_refused_board_to_the_next(tmp_path, workspace):
    """Mutation: return the first candidate whatever its sync answered -> the start refuses ``no_brain``, red."""
    alpha, beta = _repo(tmp_path, "alpha", "AL-1"), _repo(tmp_path, "beta", "BE-1")
    _slots(workspace, alpha=alpha, beta=beta)
    worktree = work_sync.synced(workspace).writers["alpha"].worktree
    lock = Path(git("rev-parse", "--path-format=absolute", "--git-path", "index.lock", cwd=worktree).strip())
    lock.write_bytes(b"")
    made = work_store.start(WorkScope("install", workspace), {"request_id": "s1", "title": "One"}, "operator")
    assert made["task"]["slot"] == "beta"


def test_an_unchanged_note_is_not_parsed_again(tmp_path, workspace, monkeypatch):
    """A list parses the notes that changed since the last one, told by their text: an edit from outside that keeps the
    file's size and time is read too. Only the workspace read last is kept (MUTATION: keep the earlier ones too)."""
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.work.boards import row_facts

    alpha, beta = _repo(tmp_path, "alpha", "AL-1"), _repo(tmp_path, "beta", "BE-1")
    _slots(workspace, alpha=alpha, beta=beta)
    other = WorkspaceStore().create(name="Other").id
    _slots(other, gamma=_repo(tmp_path, "gamma", "GA-1"))
    parsed, parse = [], row_facts.parse_note
    monkeypatch.setattr(row_facts, "parse_note", lambda text, **at: parsed.append(at["slot"]) or parse(text, **at))

    def listed(of, **params):
        parsed.clear()
        boards = work_listing.list_work(WorkScope("install", of), params)["boards"]
        return [row["title"] for board in boards for queue in board["queues"] for row in queue["rows"]], list(parsed)

    assert listed(workspace) == (["a row", "a row"], ["alpha", "beta"])
    assert listed(workspace, observe=True) == (["a row", "a row"], [])
    note = work_sync.observed(workspace).writers["beta"].worktree / NOTE
    was = note.stat()
    note.write_bytes(note.read_bytes().replace(b"a row", b"b row"))
    os.utime(note, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert listed(workspace, observe=True) == (["a row", "b row"], ["beta"])
    assert listed(other) == (["a row"], ["gamma"])
    assert listed(workspace, observe=True)[1] == ["alpha", "beta"]

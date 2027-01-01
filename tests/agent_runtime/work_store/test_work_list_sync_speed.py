"""A lifecycle ``runtime.work.list`` stays fast as boards are bound, and returns what it always did.

RT-WORK-LIST-SYNC-SERIAL-BOARDS (launcher rows COMP-WORK-PILL-REFRESH-RECONCILIATION-PAST-HALF and
COMP-WORK-REFRESH-OWNER-SIZE-PAST-HALF): the list synced every bound board one after another and ran one
``git log`` per queue note on every call — 7.4–8.3 s for four boards and 960 rows on a loaded box. Now the
boards sync at once (one thread per git repository), a worktree already in place skips ``worktree prune``,
and a note's commit time is worked out behind the list, kept, and carried over when the tip moves.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from agent_runtime.work import WorkScope

import pytest

from agent_runtime.vocabulary import git_cmd
from agent_runtime.work import listing as work_listing
from agent_runtime.work import store as work_store
from agent_runtime.work import sync as work_sync
from agent_runtime.workspaces import bind
from agent_runtime.workspace_admin.workspace_slot_declare import declare

from tests.waiting import wait_until
from work_store_support import list_with_times

T0 = "2026-11-10T10:00:00+00:00"
BRAIN = "Launcher_Brain/20 — Active Initiatives"
#: Every test builds bare origins and clones and lists through real git: slow on a loaded box.
pytestmark = pytest.mark.timeout(180)

HEAD = "---\ntype: queue\nprogram: test\n---\n\n## Open\n\n"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _commit(clone: Path, message: str, when: int) -> None:
    env_date = f"{when} +0000"
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", message],
                   cwd=clone, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_DATE": env_date, "GIT_COMMITTER_DATE": env_date})


def _row(row_id: str) -> str:
    return f"- **`{row_id}` — a row** · READY 2026-11-10\n"


def _repo(tmp_path: Path, name: str) -> SimpleNamespace:
    """A bare origin and a clone of it holding a brain of two queue notes, ``a.md`` and ``b.md``."""

    origin = tmp_path / f"{name}.git"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    clone = tmp_path / name
    git("clone", "-q", str(origin), str(clone), cwd=tmp_path)
    (clone / BRAIN).mkdir(parents=True)
    for note in ("a", "b"):
        (clone / BRAIN / f"{note}.md").write_text(HEAD + _row(f"{name.upper()}-{note.upper()}1"), encoding="utf-8",
                                                  newline="\n")
    git("add", "-A", cwd=clone)
    _commit(clone, "seed", 1_700_000_000)
    git("push", "-q", "origin", "main", cwd=clone)
    return SimpleNamespace(origin=origin, clone=clone, url=f"https://example.com/{name}.git")


def _bound(workspace: str, **repos: SimpleNamespace) -> WorkScope:
    declare(workspace, [{"name": name, "repo": {"clone_url": repo.url, "default_branch": "main"}}
                        for name, repo in repos.items()], issued_at=T0, machine="m")
    for name, repo in repos.items():
        bind(workspace, name, str(repo.clone), issued_at=T0)
    return WorkScope("install", workspace)


def _git_calls(monkeypatch) -> list[list[str]]:
    seen: list[list[str]] = []
    real = git_cmd.run_git

    def run(args, *rest, **kwargs):
        seen.append(list(args))
        return real(args, *rest, **kwargs)

    monkeypatch.setattr(git_cmd, "run_git", run)
    return seen


def _listed(scope: WorkScope) -> dict:
    return list_with_times(lambda: work_listing.list_work(scope, {}))


def _times(listed: dict, slot: str) -> dict[str, int | None]:
    (board,) = [b for b in listed["boards"] if b["slot"] == slot]
    out = {"<board>": board["committed_at"]}
    for queue in board["queues"]:
        (stamp,) = {row["updated_at"] for row in queue["rows"]}
        out[queue["note"].rsplit("/", 1)[-1]] = stamp
    return out


def test_bound_boards_sync_at_once_and_list_in_board_order(tmp_path, workspace, monkeypatch):
    """Mutation: run the batches one after another in ``synced`` (no pool) -> at most one sync at a time, red."""
    scope = _bound(workspace, alpha=_repo(tmp_path, "alpha"), beta=_repo(tmp_path, "beta"))
    work_listing.list_work(scope, {})
    live, peak, lock = [0], [0], threading.Lock()
    real = work_store.Writer.sync

    def sync(self, *args, **kwargs):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        try:
            time.sleep(0.3)
            return real(self, *args, **kwargs)
        finally:
            with lock:
                live[0] -= 1

    monkeypatch.setattr(work_store.Writer, "sync", sync)
    listed = work_listing.list_work(scope, {})
    assert peak[0] >= 2
    assert [board["slot"] for board in listed["boards"]] == ["alpha", "beta"]
    assert all(board["refused"] is None and board["readable"] for board in listed["boards"])


def test_boards_of_one_repository_sync_one_after_another(tmp_path, workspace, monkeypatch):
    """Two boards keyed by one checkout share its fetch: never synced at once.
    Mutation: group by ``board.key`` instead of ``checkout_key`` -> both sync together, red."""
    scope = _bound(workspace, alpha=_repo(tmp_path, "alpha"), beta=_repo(tmp_path, "beta"))
    work_listing.list_work(scope, {})
    monkeypatch.setattr(work_store.Writer, "checkout_key", property(lambda self: "one-repository"))
    live, peak, lock = [0], [0], threading.Lock()
    real = work_store.Writer.sync

    def sync(self, *args, **kwargs):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        try:
            time.sleep(0.3)
            return real(self, *args, **kwargs)
        finally:
            with lock:
                live[0] -= 1

    monkeypatch.setattr(work_store.Writer, "sync", sync)
    listed = work_listing.list_work(scope, {})
    assert peak[0] == 1 and [b["readable"] for b in listed["boards"]] == [True, True]


def test_a_board_this_thread_holds_syncs_here_not_in_a_waiting_thread(tmp_path, workspace, monkeypatch):
    """Mutation: drop the ``held_here`` arm -> a pool thread waits on this thread's admission, refused, red."""
    from agent_runtime.store import locks

    scope = _bound(workspace, alpha=_repo(tmp_path, "alpha"), beta=_repo(tmp_path, "beta"))
    work_listing.list_work(scope, {})
    monkeypatch.setattr(locks, "_lock_timeout_seconds", lambda value: 0.5)
    held = work_sync.synced(workspace).writers["alpha"]
    with held.admitted():
        listed = work_listing.list_work(scope, {})
    assert [(b["slot"], b["refused"]) for b in listed["boards"]] == [("alpha", None), ("beta", None)]


def test_a_list_at_an_unmoved_tip_asks_git_no_log_and_no_prune(tmp_path, workspace, monkeypatch):
    """Mutation: forget the times known (``_keep`` writes nothing) -> the list never has them, red;
    run ``worktree prune`` before the in-place check -> a prune per board, red;
    ``Writer._tracks`` always False -> a fetch per board, red (RT-WORK-SYNC-FETCH-UNMOVED-TIP)."""
    scope = _bound(workspace, alpha=_repo(tmp_path, "alpha"), beta=_repo(tmp_path, "beta"))
    first = _listed(scope)
    calls = _git_calls(monkeypatch)
    again = work_listing.list_work(scope, {})
    # Read time is the one volatile field even when the checked contents are identical.
    for read in (first, again):
        for board in read["boards"]:
            assert board["sync"].pop("checked_at") == read["read_at"]
    assert again["boards"] == first["boards"]
    # What waits to be sent is asked for past the tip alone, never of the history.
    assert [args for args in calls if args[0] in ("log", "diff-tree", "rev-list") and "^origin/main" not in args] == []
    assert [args for args in calls if args[:2] == ["worktree", "prune"]] == []
    # Freshness unchanged: every board still asks origin for its tip; the tip has not moved, so none fetches.
    assert sum(1 for args in calls if args[0] == "ls-remote") == 2
    assert [args for args in calls if args[0] == "fetch"] == []


def test_an_unreachable_origin_lists_stale_without_a_second_wait(tmp_path, workspace, monkeypatch):
    """The tip ask failing IS the fetch failing: ``stale_ok`` lists the last tip as stale and runs no fetch.
    Mutation: on a failed ``ls-remote`` run the fetch anyway -> a fetch call (a second network wait), red."""
    alpha = _repo(tmp_path, "alpha")
    scope = _bound(workspace, alpha=alpha)
    work_listing.list_work(scope, {})
    git("remote", "set-url", "origin", str(tmp_path / "nowhere.git"), cwd=alpha.clone)
    calls = _git_calls(monkeypatch)
    listed = work_listing.list_work(scope, {"stale_ok": True})
    assert listed["stale"] is True and [b["readable"] for b in listed["boards"]] == [True]
    assert [args[0] for args in calls if args[0] in ("ls-remote", "fetch")] == ["ls-remote"]


def test_a_branch_gone_from_origin_still_refuses_branch_missing(tmp_path, workspace):
    """Origin advertises no tip: the fetch runs and refuses, never a read of the clone's old tracking ref.
    Mutation: read an absent advertised tip as tracked in ``Writer._tracks`` -> the board lists, red."""
    from agent_runtime.work import Reason

    alpha = _repo(tmp_path, "alpha")
    _bound(workspace, alpha=alpha)
    work_sync.synced(workspace)
    git("update-ref", "-d", "refs/heads/main", cwd=alpha.origin)
    assert [refusal.reason for refusal in work_sync.synced(workspace).refused.values()] == [Reason.BRANCH_MISSING]


def _push_from(tmp_path: Path, repo: SimpleNamespace, name: str) -> Path:
    other = tmp_path / name
    git("clone", "-q", str(repo.origin), str(other), cwd=tmp_path)
    return other


def test_a_moved_tip_lists_the_same_times_a_cold_read_gives(tmp_path, workspace, monkeypatch):
    """A teammate's commits move the tip: the touched note's time moves, the untouched one's stays, and both
    equal what a fresh ``git log -n 1`` says, across a merge too.
    Mutation: keep the time held for a touched note -> ``a.md`` lists the seed's time, red."""
    alpha = _repo(tmp_path, "alpha")
    scope = _bound(workspace, alpha=alpha)
    seed = _times(_listed(scope), "alpha")
    assert seed == {"<board>": 1_700_000_000, "a.md": 1_700_000_000, "b.md": 1_700_000_000}

    mate = _push_from(tmp_path, alpha, "mate")
    (mate / BRAIN / "a.md").write_text(HEAD + _row("ALPHA-A1") + _row("ALPHA-A2"), encoding="utf-8", newline="\n")
    git("add", "-A", cwd=mate)
    _commit(mate, "a row", 1_700_000_500)
    (mate / "README.md").write_text("outside the brain\n", encoding="utf-8")
    git("add", "-A", cwd=mate)
    _commit(mate, "readme", 1_700_000_900)
    git("push", "-q", "origin", "main", cwd=mate)
    calls = _git_calls(monkeypatch)
    moved = _times(_listed(scope), "alpha")
    assert moved == {"<board>": 1_700_000_500, "a.md": 1_700_000_500, "b.md": 1_700_000_000}
    assert [args for args in calls if args[0] == "log" and "-n" in args and args[args.index("-n") + 1] == "1"] == []

    git("checkout", "-q", "-b", "side", cwd=mate)
    (mate / BRAIN / "b.md").write_text(HEAD + _row("ALPHA-B1") + _row("ALPHA-B2"), encoding="utf-8", newline="\n")
    git("add", "-A", cwd=mate)
    _commit(mate, "b on a side", 1_700_001_000)
    git("checkout", "-q", "main", cwd=mate)
    (mate / "NOTES.md").write_text("main moves too\n", encoding="utf-8")
    git("add", "-A", cwd=mate)
    _commit(mate, "main", 1_700_001_100)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "--no-ff", "-m", "merge", "side"],
                   cwd=mate, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_DATE": "1700001200 +0000",
                        "GIT_COMMITTER_DATE": "1700001200 +0000"})
    git("push", "-q", "origin", "main", cwd=mate)
    merged = _times(_listed(scope), "alpha")
    worktree = work_sync.synced(workspace).writers["alpha"].worktree
    cold = {name: int(git("log", "-n", "1", "--format=%ct", "origin/main", "--", path, cwd=worktree).strip())
            for name, path in (("<board>", BRAIN), ("a.md", f"{BRAIN}/a.md"), ("b.md", f"{BRAIN}/b.md"))}
    assert merged == cold and merged["b.md"] == 1_700_001_000


def test_batch_git_failure_keeps_each_path_log_answer(tmp_path, workspace, monkeypatch):
    alpha = _repo(tmp_path, "alpha")
    scope = _bound(workspace, alpha=alpha)
    real = git_cmd.run_git
    commands = []

    def fail_diffs(args, **kwargs):
        commands.append(list(args))
        if args[0] == "diff-tree":
            return subprocess.CompletedProcess(args, 1, b"", b"failed to compare trees")
        return real(args, **kwargs)

    monkeypatch.setattr(git_cmd, "run_git", fail_diffs)
    assert _times(_listed(scope), "alpha") == {
        "<board>": 1_700_000_000, "a.md": 1_700_000_000, "b.md": 1_700_000_000}
    assert sum(args[0] == "diff-tree" for args in commands) == 1
    assert sum(args[:3] == ["log", "-n", "1"] for args in commands) == 3


def test_rewritten_tip_discards_cached_times_and_rows(tmp_path, workspace, monkeypatch):
    alpha = _repo(tmp_path, "alpha")
    scope = _bound(workspace, alpha=alpha)
    before = _listed(scope)
    git("checkout", "-q", "--orphan", "replacement", cwd=alpha.clone)
    (alpha.clone / BRAIN / "a.md").write_text(HEAD + _row("ALPHA-NEW"), encoding="utf-8", newline="\n")
    git("add", "-A", cwd=alpha.clone)
    _commit(alpha.clone, "replace the history", 1_700_002_000)
    git("push", "--force", "origin", "replacement:main", cwd=alpha.clone)
    calls = _git_calls(monkeypatch)
    after = _listed(scope)
    assert _times(after, "alpha") == dict.fromkeys(_times(before, "alpha"), 1_700_002_000)
    assert [row["id"] for q in after["boards"][0]["queues"] for row in q["rows"]] == ["ALPHA-NEW", "ALPHA-B1"]
    assert sum(args[0] == "diff-tree" for args in calls) == 1


def test_a_list_answers_while_its_times_are_unknown(tmp_path, workspace, monkeypatch):
    """The rows are here before the history is read; their times come behind, and a restart has them at once.
    MUTATION: read the times in ``list_work`` -> the first list waits on the held history, red; keep them in memory
    alone -> the list after the restart is pending, red; count the time in ``project``'s revision -> the drop of the
    card drawn before its time was known is refused ``row_changed``, red."""
    from agent_runtime.work.boards.work_store import commit_times

    alpha = _repo(tmp_path, "alpha")
    scope = _bound(workspace, alpha=alpha)
    release, real = threading.Event(), git_cmd.run_git

    def held(args, *rest, **kwargs):
        if args[0] == "rev-list" and "--topo-order" in args:
            assert release.wait(20)
        return real(args, *rest, **kwargs)

    monkeypatch.setattr(git_cmd, "run_git", held)
    first = work_listing.list_work(scope, {})
    assert first["times_pending"] is True and set(_times(first, "alpha").values()) == {None}
    release.set()
    assert set(_times(_listed(scope), "alpha").values()) == {1_700_000_000}
    commit_times._reset()
    calls = _git_calls(monkeypatch)
    observed = work_listing.list_work(scope, {"observe": True})
    assert observed["times_pending"] is False and _times(observed, "alpha")["a.md"] == 1_700_000_000
    assert not [args for args in calls if args[0] in ("ls-remote", "fetch", "log") and "^origin/main" not in args]
    card = first["boards"][0]["queues"][0]["rows"][0]
    moved = work_store.move(scope, {"slot": "alpha", "task_id": card["id"], "to": "DEFERRED", "request_id": "m1",
                                    "revision": card["revision"]}, "operator")["task"]
    # A write of its own leaves no time unknown.
    # MUTATION: drop ``_keep_own`` and the written row has no time.
    assert moved["status"] == "DEFERRED" and moved["updated_at"] > 1_700_000_000


def test_a_remote_that_never_answers_holds_up_no_other_board(tmp_path, workspace, monkeypatch):
    """One board's remote takes the call and says nothing: past its own bound the list is here, that board with the rows
    it held, marked, and the other as fresh as ever.
    MUTATION: ask it with ``_git`` -> nothing returns on Windows, 120 s elsewhere, red; drop the held rows in
    ``synced`` -> the silent board is empty, red."""
    import socket

    from agent_runtime.work.boards.work_store import worktrees

    alpha, beta = _repo(tmp_path, "alpha"), _repo(tmp_path, "beta")
    scope = _bound(workspace, alpha=alpha, beta=beta)
    _listed(scope)
    monkeypatch.setattr(worktrees, "ASK_REMOTE_SECONDS", 0.5)
    with socket.create_server(("127.0.0.1", 0)) as silent:
        git("remote", "set-url", "origin", f"http://127.0.0.1:{silent.getsockname()[1]}/x.git", cwd=alpha.clone)
        began = time.monotonic()
        listed = work_listing.list_work(scope, {})
        assert time.monotonic() - began < 10
    mute, fine = listed["boards"]
    assert mute["refused"]["reason"] == "fetch_failed" and listed["stale"] is True
    assert [row["id"] for queue in mute["queues"] for row in queue["rows"]] == ["ALPHA-A1", "ALPHA-B1"]
    assert fine["refused"] is None and fine["readable"] is True


def test_a_write_waits_for_no_other_boards_remote(tmp_path, workspace):
    """A card of one board is dropped with the guard it was drawn with while the other board's remote is gone.
    MUTATION: sync every board in ``synced_to_write`` and refuse on any refusal in ``reviewed`` -> ``board_stale``, red;
    offer nothing on any board while one is stale (``Authority.stale`` true for all) -> the card offers no move, red."""
    alpha, beta = _repo(tmp_path, "alpha"), _repo(tmp_path, "beta")
    scope = _bound(workspace, alpha=alpha, beta=beta)
    work_listing.list_work(scope, {})
    git("remote", "set-url", "origin", str(tmp_path / "gone.git"), cwd=beta.clone)
    fine, gone = work_listing.list_work(scope, {})["boards"]
    card, held = (board["queues"][0]["rows"][0] for board in (fine, gone))
    assert held["board"]["offers"]["edit"] == {"offered": False, "reason": "board_stale", "detail": None}
    assert card["board"]["offers"]["edit"]["offered"] is True
    drop = next(drop for drop in card["board"]["drops"] if drop["column"] == "needs_you")
    done = work_store.move(scope, {"slot": "alpha", "task_id": card["id"], "note": card["note"], "request_id": "m1",
                                   "revision": card["revision"], "guard": card["board"]["guard"],
                                   "drop_id": drop["drop_id"], "question": "which one?"}, "operator")
    assert done["task"]["status"] == "DECISION"
    wait_until(lambda: "which one?" in git("show", f"main:{BRAIN}/a.md", cwd=alpha.origin), timeout=20)

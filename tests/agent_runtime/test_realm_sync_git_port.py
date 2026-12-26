"""The realm-sync git port's contract (``agent_runtime.realm_git.git_port.SyncGit``), held per backend.

Every test runs once per backend through the ``sync_git_backend`` fixture and asks
``agent_runtime.realm_git.git_plumbing.sync_git`` for the port, so a second backend answers the same
contract (``docs/agent-runtime-harness/01-system-architecture.md`` § Which git runs a sync).
Real repositories in ``tmp_path``; the FIXTURES build remotes and teammates' commits with the git
program, the code under test answers through the port.

Killing mutation (recorded in the S1 commit): swap ``ahead`` and ``behind`` in
``git_binary.BinarySyncGit.state`` -> ``test_state_counts_ahead_and_behind_apart`` reds.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from agent_runtime.realm_git.git_program import SYNC_IDENTITY
from agent_runtime.realm_git import sync_git
from agent_runtime.realm_git.git_port import FetchOutcome, RepoState
from agent_runtime.realm_git import PushOutcome
from agent_runtime.realm_kit import RealmSyncError

pytestmark = pytest.mark.usefixtures("sync_git_backend")
# A test the DULWICH arm cannot run yet is named in ``conftest.DULWICH_NOT_YET`` (shrink-only).

_TEAMMATE = ("-c", "user.name=Teammate", "-c", "user.email=teammate@example.invalid")


def _sh(cwd: Path, *args: str) -> str:
    """The FIXTURE's git (a teammate's machine), never the code under test."""

    proc = subprocess.run(["git", *_TEAMMATE, "-c", "init.defaultBranch=main", *args], cwd=cwd,
                          capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _commit_file(cwd: Path, rel: str, text: str, message: str) -> str:
    path = cwd / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")  # the bytes it names: no CRLF on Windows
    _sh(cwd, "add", "--", rel)
    _sh(cwd, "commit", "-q", "-m", message)
    return _sh(cwd, "rev-parse", "HEAD")


@pytest.fixture
def remote(tmp_path) -> Path:
    """A bare remote holding one commit on ``main`` (``realms/r/a.txt``)."""

    bare = tmp_path / "remote.git"
    _sh(tmp_path, "init", "-q", "--bare", str(bare))
    seed = tmp_path / "seed"
    _sh(tmp_path, "clone", "-q", str(bare), str(seed))
    _commit_file(seed, "realms/r/a.txt", "one\n", "seed")
    _sh(seed, "push", "-q", "origin", "HEAD:main")
    return bare


def _teammate_publishes(tmp_path: Path, bare: Path, rel: str, text: str, name: str = "mate") -> str:
    mate = tmp_path / name
    if not mate.exists():
        _sh(tmp_path, "clone", "-q", str(bare), str(mate))
    else:
        _sh(mate, "pull", "-q", "--ff-only")
    sha = _commit_file(mate, rel, text, f"{name} {rel}")
    _sh(mate, "push", "-q", "origin", "HEAD:main")
    return sha


def _clone(tmp_path: Path, bare: Path) -> Path:
    """The member's clone, made by the FIXTURE's git (``test_clone_tracks_the_remote_branch`` holds the verb)."""

    repo = tmp_path / "member"
    _sh(tmp_path, "clone", "-q", str(bare), str(repo))
    return repo


def _member_commits(repo: Path, rel: str, text: str, message: str = "member") -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git = sync_git(repo)
    git.add([rel])
    git.commit(message)


def test_init_names_no_commit_and_rename_points_head(tmp_path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    git.init()
    assert (repo / ".git").is_dir()
    assert git.resolve("HEAD") is None
    git.rename_branch("main")
    assert git.current_branch() == "main"
    assert git.remotes() == ()
    assert git.upstream() is None


def test_rename_moves_a_branch_that_has_commits(tmp_path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    _sh(repo, "init", "-q", "-b", "master")
    sha = _commit_file(repo, "x.txt", "x\n", "first")
    git = sync_git(repo)
    git.rename_branch("main")
    assert git.current_branch() == "main"
    assert git.resolve("refs/heads/main") == sha
    assert git.resolve("refs/heads/master") is None


def test_clone_tracks_the_remote_branch(tmp_path, remote):
    repo = tmp_path / "member"
    git = sync_git(repo)
    git.clone(str(remote), None)
    assert (repo / "realms/r/a.txt").read_text(encoding="utf-8") == "one\n"
    assert git.current_branch() == "main"
    assert git.upstream() == "origin/main"
    assert git.remotes() == ("origin",)
    assert git.remote_url("origin") == str(remote)
    assert git.has_remote_refs()
    assert git.state() == RepoState(ahead=0, behind=0, conflicts=(), dirty=False)


def test_checkout_and_reset_use_only_the_sync_identity(tmp_path, remote, monkeypatch, sync_git_backend):
    from agent_runtime.realm_git import SyncGitBackend

    monkeypatch.setenv("GIT_COMMITTER_NAME", "Private Name")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "private@example.invalid")
    identity = dict(pair.split("=", 1) for pair in SYNC_IDENTITY)
    seen = []
    if sync_git_backend is SyncGitBackend.DULWICH:
        # With the branch already pointing at the target, Dulwich resolves
        # the committer but need not actually write a reflog entry.
        from dulwich import porcelain

        reset = porcelain.reset

        def observe_reset(*args, env=None, **kwargs):
            seen.append(env)
            return reset(*args, env=env, **kwargs)

        monkeypatch.setattr(porcelain, "reset", observe_reset)

    repo = tmp_path / "member"
    git = sync_git(repo)
    git.clone(str(remote), None)
    tracked = repo / "realms/r/a.txt"
    tracked.write_bytes(b"discard")
    git.reset_hard("HEAD")
    assert tracked.read_text(encoding="utf-8") == "one\n"
    if sync_git_backend is SyncGitBackend.DULWICH:
        assert seen == [{"GIT_COMMITTER_NAME": identity["user.name"],
                         "GIT_COMMITTER_EMAIL": identity["user.email"]}] * 2
    else:
        actors = _sh(repo, "reflog", "--format=%gn <%ge>").splitlines()
        assert actors and set(actors) == {f"{identity['user.name']} <{identity['user.email']}>"}
    assert os.environ["GIT_COMMITTER_NAME"] == "Private Name"
    assert os.environ["GIT_COMMITTER_EMAIL"] == "private@example.invalid"


def test_clone_of_nothing_refuses_typed(tmp_path):
    with pytest.raises(RealmSyncError) as refused:
        sync_git(tmp_path / "member").clone(str(tmp_path / "no-such.git"), None)
    assert refused.value.code == "sync_remote_unreachable"


def test_remote_remove_drops_the_tracking_refs(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    git.remote_remove("origin")
    assert git.remotes() == ()
    assert git.remote_url("origin") is None
    assert not git.has_remote_refs()
    assert git.resolve("refs/remotes/origin/main") is None
    with pytest.raises(RealmSyncError):
        git.remote_remove("origin")
    git.remote_remove("origin", missing_ok=True)
    git.remote_add("origin", str(remote))
    assert git.remote_url("origin") == str(remote)
    assert not git.has_remote_refs()  # added, never fetched


def test_state_counts_ahead_and_behind_apart(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    _teammate_publishes(tmp_path, remote, "realms/r/b.txt", "b\n")
    _teammate_publishes(tmp_path, remote, "realms/r/c.txt", "c\n")
    _member_commits(repo, "realms/r/mine.txt", "mine\n")
    git = sync_git(repo)
    _sh(repo, "fetch", "-q")
    state = git.state()
    assert (state.ahead, state.behind) == (1, 2)
    assert state.as_dict() == {"ahead": 1, "behind": 2, "conflicts": [], "dirty": False}


def test_state_without_upstream_counts_what_no_remote_holds(tmp_path, remote):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    git.init()
    git.rename_branch("main")
    _member_commits(repo, "x.txt", "x\n", "one")
    _member_commits(repo, "y.txt", "y\n", "two")
    assert git.state().ahead == 0  # no remote at all: nothing waits
    git.remote_add("origin", str(remote))
    assert git.upstream() is None
    assert git.state().ahead == 2


def test_changed_lists_tracked_and_untracked(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    assert git.changed() == ()
    (repo / "realms/r/a.txt").write_text("two\n", encoding="utf-8")
    (repo / "loose").mkdir()
    (repo / "loose/new.txt").write_text("n\n", encoding="utf-8")
    assert {(c.path, c.untracked) for c in git.changed()} == {("realms/r/a.txt", False), ("loose/", True)}
    assert {(c.path, c.untracked) for c in git.changed(untracked_all=True)} == {
        ("realms/r/a.txt", False), ("loose/new.txt", True)}
    assert [c.path for c in git.changed(["realms"])] == ["realms/r/a.txt"]
    assert git.state().dirty
    assert git.is_tracked("realms/r/a.txt")
    assert not git.is_tracked("loose/new.txt")


def test_names_with_other_letters_and_spaces_are_answered_as_they_are(tmp_path, remote):
    """git quotes such a name in its plain listings (``"gr\\303\\274n.txt"``); a rename lists both names."""
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    names = ["realms/r/grün.txt", "realms/r/two words.txt", "realms/r/a #1 & b.txt"]
    for name in names:
        (repo / name).write_text(f"{name}\n", encoding="utf-8")
    assert {(c.path, c.untracked) for c in git.changed(untracked_all=True)} == {(name, True) for name in names}
    git.add(names)
    git.commit("names")
    assert set(names) <= git.tree_paths("HEAD")
    git.move(names[0], "realms/r/später.txt")
    assert {c.path for c in git.changed()} == {names[0], "realms/r/später.txt"}


def test_a_tracked_symlink_to_a_folder_is_no_new_folder(tmp_path, remote):
    # RT-PHONE-GIT-STATUS-SHOWS-ONLY-REAL-CHANGES-AND-COMES-BACK-IN-SECONDS: dulwich's own "normal" untracked mode
    # walked into a tracked symlink to a folder and listed it as a new folder (``.claude/skills/``, seen live).
    seed = tmp_path / "linker"
    _sh(tmp_path, "clone", "-q", str(remote), str(seed))
    (seed / "realms/r/link").symlink_to("../r", target_is_directory=True)
    _sh(seed, "add", "--", "realms/r/link")
    _sh(seed, "commit", "-q", "-m", "a link to a folder")
    _sh(seed, "push", "-q", "origin", "HEAD:main")
    # Git for Windows may default to checking out a tracked link as a text file.
    repo = tmp_path / "member"
    _sh(tmp_path, "clone", "-q", "-c", "core.symlinks=true", str(remote), str(repo))
    git = sync_git(repo)
    assert (repo / "realms/r/link").is_symlink()
    assert git.changed() == ()
    assert git.changed(untracked_all=True) == ()
    assert not git.state().dirty
    (repo / "loose/deeper").mkdir(parents=True)
    (repo / "loose/deeper/new.txt").write_text("n\n", encoding="utf-8")
    (repo / "realms/r/new.txt").write_text("n\n", encoding="utf-8")
    assert {(c.path, c.untracked) for c in git.changed()} == {("loose/", True), ("realms/r/new.txt", True)}
    assert {c.path for c in git.changed(untracked_all=True)} == {"loose/deeper/new.txt", "realms/r/new.txt"}


def test_commit_is_the_sync_identity_with_trailers(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    (repo / "realms/r/a.txt").write_text("two\n", encoding="utf-8")
    git = sync_git(repo)
    git.add(["realms"])
    git.commit("Publish realm sync r", ["Published-by: m-1"])
    author = _sh(repo, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%B")
    name, email = (pair.partition("=")[2] for pair in SYNC_IDENTITY)
    who, committer, body = author.split("|", 2)
    assert who == committer == f"{name} <{email}>"
    assert body.strip() == "Publish realm sync r\n\nPublished-by: m-1"
    assert git.changed() == ()
    assert git.state().ahead == 1


def test_fast_forward_takes_the_teammates_commit(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    sha = _teammate_publishes(tmp_path, remote, "realms/r/b.txt", "b\n")
    git = sync_git(repo)
    git.fetch(None)
    git.fast_forward("origin/main")
    assert git.resolve("HEAD") == sha
    assert (repo / "realms/r/b.txt").read_text(encoding="utf-8") == "b\n"


@pytest.mark.parametrize("diverged", [False, True], ids=["fast-forward", "merge"])
def test_pull_respects_text_attributes_and_keeps_real_local_edits(tmp_path, remote, diverged):
    _teammate_publishes(tmp_path, remote, ".gitattributes", "* text=auto eol=lf\n")
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    if diverged:
        _member_commits(repo, "other.txt", "member\n")

    def pull():
        git.fetch(None)
        (git.merge_theirs if diverged else git.fast_forward)("origin/main")

    path = "realms/r/a.txt"
    _teammate_publishes(tmp_path, remote, path, "two\n")
    tracked = repo / path
    before = git.resolve("HEAD")
    tracked.write_bytes(b"unpublished\n")
    with pytest.raises(RealmSyncError):
        pull()
    assert tracked.read_bytes() == b"unpublished\n"
    assert git.resolve("HEAD") == before

    tracked.write_bytes(b"one\r\n")
    _sh(repo, "add", "--", path)
    assert _sh(repo, "status", "--porcelain") == ""
    pull()
    assert tracked.read_bytes() == b"two\n"


def test_merge_theirs_takes_theirs_on_the_same_line(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    _teammate_publishes(tmp_path, remote, "realms/r/a.txt", "theirs\n")
    _member_commits(repo, "realms/r/a.txt", "ours\n")
    git = sync_git(repo)
    sync_git(repo).fetch(None)
    outcome = git.merge_theirs("origin/main")
    assert outcome.conflicts == ()
    assert (repo / "realms/r/a.txt").read_text(encoding="utf-8") == "theirs\n"
    assert git.state() == RepoState(ahead=2, behind=0, conflicts=(), dirty=False)


def test_merge_theirs_takes_a_teammates_delete_over_our_edit(tmp_path, remote):
    """A modify/delete is settled remote-wins and named, never left in the index
    (TASK-REALM-DELETE-MEETS-AN-EDIT). MUTATION: either backend's ``_settle_modify_delete`` a no-op -> red."""

    repo = _clone(tmp_path, remote)
    mate = tmp_path / "mate"
    _sh(tmp_path, "clone", "-q", str(remote), str(mate))
    _sh(mate, "rm", "-q", "realms/r/a.txt")
    _sh(mate, "commit", "-q", "-m", "delete")
    _sh(mate, "push", "-q", "origin", "HEAD:main")
    _member_commits(repo, "realms/r/a.txt", "ours\n")
    sync_git(repo).fetch(None)
    outcome = sync_git(repo).merge_theirs("origin/main")
    assert outcome.conflicts == ()
    assert outcome.dropped == ("realms/r/a.txt",)
    assert sync_git(repo).state() == RepoState(ahead=2, behind=0, conflicts=(), dirty=False)
    assert not (repo / "realms/r/a.txt").exists()


def test_merge_theirs_lists_a_shape_conflict(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    _teammate_publishes(tmp_path, remote, "realms/r/p", "a file\n")
    _member_commits(repo, "realms/r/p/inside.txt", "a directory\n")
    sync_git(repo).fetch(None)
    outcome = sync_git(repo).merge_theirs("origin/main")
    assert outcome.conflicts
    assert sync_git(repo).state().conflicts


def test_push_sets_upstream_and_a_diverged_push_is_rejected(tmp_path, remote):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    git.init()
    git.rename_branch("main")
    bare = tmp_path / "empty.git"
    _sh(tmp_path, "init", "-q", "--bare", str(bare))
    git.remote_add("origin", str(bare))
    _member_commits(repo, "x.txt", "x\n")
    assert git.push(None, set_upstream=True).outcome is PushOutcome.PUSHED
    assert git.upstream() == "origin/main"
    assert git.state().ahead == 0

    theirs = _teammate_publishes(tmp_path, bare, "y.txt", "y\n")
    _member_commits(repo, "z.txt", "z\n")
    report = git.push(None, set_upstream=False)
    assert report.outcome is PushOutcome.REJECTED
    assert report.safe_details["git_args"] == ["push"]
    assert _sh(tmp_path, "--git-dir", str(bare), "rev-parse", "main") == theirs


def test_push_to_nowhere_refuses_typed(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    _member_commits(repo, "realms/r/x.txt", "x\n")
    _sh(repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    with pytest.raises(RealmSyncError) as refused:
        git.push(None, set_upstream=False)
    assert refused.value.code == "sync_remote_unreachable"


def test_ancestry_and_history(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    first = git.resolve("HEAD")
    _member_commits(repo, "realms/r/b.txt", "b\n", "second")
    _member_commits(repo, "outside.txt", "o\n", "not the realm")
    head = git.resolve("HEAD")
    assert git.is_ancestor(first, "HEAD")
    assert not git.is_ancestor(head, first)
    entries = git.log(["HEAD"], "realms/r", 10)
    assert [e.paths for e in entries] == [("realms/r/b.txt",), ("realms/r/a.txt",)]
    assert entries[1].sha == first
    assert entries[0].author == SYNC_IDENTITY[0].partition("=")[2]
    assert entries[0].at[:4].isdigit()
    assert len(git.log(["HEAD"], "realms/r", 1)) == 1
    assert git.newest("HEAD", "realms/r") == entries[0].sha
    assert git.newest("HEAD", "realms/none") is None


def _commit_at(cwd: Path, rel: str, when: int, message: str) -> str:
    """A FIXTURE commit whose author and committer clock read ``when`` seconds into the test's epoch."""

    path = cwd / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(message + "\n", encoding="utf-8")
    _sh(cwd, "add", "--", rel)
    stamp = f"@{1_700_000_000 + when} +0000"
    subprocess.run(["git", *_TEAMMATE, "commit", "-q", "-m", message], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    return _sh(cwd, "rev-parse", "HEAD")


def test_log_order_is_the_default_walks_under_clock_skew(tmp_path):
    # RT-PHONE-GIT-HISTORY-OPENS-WITHOUT-READING-THE-WHOLE-HISTORY: one order for both backends, git's default
    # walk (git_port.SyncGit.log). ``y2``'s clock ran behind its parent's, so the walk lists the shared base
    # (time 1000) before ``y2`` (500) and ``y1`` (2000); ``--date-order`` would hold the base back to the end.
    repo = tmp_path / "skew"
    repo.mkdir()
    _sh(repo, "init", "-q")
    base = _commit_at(repo, "realms/r/base.txt", 1_000, "base")
    _sh(repo, "checkout", "-q", "-b", "y")
    y1 = _commit_at(repo, "realms/r/y1.txt", 2_000, "y1")
    y2 = _commit_at(repo, "realms/r/y2.txt", 500, "y2")
    _sh(repo, "checkout", "-q", "-b", "x", base)
    x1 = _commit_at(repo, "realms/r/x1.txt", 3_000, "x1")
    x2 = _commit_at(repo, "realms/r/x2.txt", 3_000, "x2")
    git = sync_git(repo)
    assert [e.sha for e in git.log(["x", "y"], "realms/r", 10)] == [x2, x1, base, y2, y1]
    assert [e.sha for e in git.log(["x", "y"], "realms/r", 2)] == [x2, x1]
    assert git.newest("y", "realms/r") == y2
    # A start another start reaches is dropped first: x1 (x2's parent, made in the same second) named before x2
    # still lists after it, as History's ``HEAD`` then upstream does when the team's copy is one publish ahead.
    assert [e.sha for e in git.log([x1, "x"], "realms/r", 2)] == [x2, x1]


def test_a_shallow_clone_lists_its_history(tmp_path, remote):
    # The port's log raised KeyError on a shallow clone (seen live 2026-11-21 on flutter/flutter and nodejs/node):
    # it read the boundary commit's parents, which a shallow clone does not hold. Its boundary is a root, as in git.
    _teammate_publishes(tmp_path, remote, "realms/r/b.txt", "b\n")
    newest = _teammate_publishes(tmp_path, remote, "realms/r/c.txt", "c\n")
    repo = tmp_path / "shallow"
    _sh(tmp_path, "clone", "-q", "--depth", "2", f"file://{remote}", str(repo))
    assert (repo / ".git/shallow").is_file()
    git = sync_git(repo)
    entries = git.log(["HEAD"], "realms/r", 10)
    assert [e.paths for e in entries] == [("realms/r/c.txt",), ("realms/r/a.txt", "realms/r/b.txt")]
    assert entries[0].sha == newest
    assert git.newest("HEAD", "realms/r") == newest


def test_log_reads_no_further_back_than_its_limit(tmp_path):
    # A long history's newest entries open without reading the rest: the oldest commit is gone from the object
    # store, and a log that stops at its limit never asks for it.
    repo = tmp_path / "long"
    repo.mkdir()
    _sh(repo, "init", "-q")
    root = _commit_file(repo, "realms/r/a.txt", "a\n", "root")
    _commit_file(repo, "realms/r/b.txt", "b\n", "second")
    _commit_file(repo, "realms/r/c.txt", "c\n", "third")
    newest = _commit_file(repo, "realms/r/d.txt", "d\n", "fourth")
    loose = repo / ".git/objects" / root[:2] / root[2:]
    loose.chmod(stat.S_IWRITE)  # git writes its objects read-only, and Windows refuses to unlink one
    loose.unlink()
    git = sync_git(repo)
    assert [e.paths for e in git.log(["HEAD"], "realms/r", 1)] == [("realms/r/d.txt",)]
    assert git.newest("HEAD", "realms/r") == newest


# -- the adopter's, leave's, re-key's and restore-a-version's steps (S2) -------------------------------


def test_fetch_of_a_branch_an_empty_remote_lacks(tmp_path, remote):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    assert not git.is_repo()
    git.init()
    assert git.is_repo()
    empty = tmp_path / "empty.git"
    _sh(tmp_path, "init", "-q", "--bare", str(empty))
    git.remote_add("origin", str(empty))
    assert git.fetch(None, branch="main") is FetchOutcome.EMPTY_REMOTE
    git.remote_remove("origin")
    git.remote_add("origin", str(remote))
    assert git.fetch(None, branch="main") is FetchOutcome.FETCHED
    assert git.resolve("refs/remotes/origin/main") is not None
    git.remote_remove("origin")
    git.remote_add("origin", str(tmp_path / "gone.git"))
    with pytest.raises(RealmSyncError):
        git.fetch(None, branch="main")


def test_reset_hard_takes_the_remote_and_set_upstream_tracks_it(tmp_path, remote):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    git.init()
    git.rename_branch("main")
    git.remote_add("origin", str(remote))
    _sh(repo, "fetch", "-q", "origin", "main")
    git.reset_hard("origin/main")
    assert (repo / "realms/r/a.txt").read_text(encoding="utf-8") == "one\n"
    assert git.upstream() is None
    git.set_upstream("main")
    assert git.upstream() == "origin/main"
    assert git.merge_base("HEAD", "origin/main") == git.resolve("HEAD")


def test_push_to_a_named_branch_sets_its_upstream(tmp_path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    git.init()
    git.rename_branch("main")
    _member_commits(repo, "x.txt", "x\n")
    bare = tmp_path / "empty.git"
    _sh(tmp_path, "init", "-q", "--bare", str(bare))
    git.remote_add("origin", str(bare))
    assert git.push(None, set_upstream=True, branch="main").outcome is PushOutcome.PUSHED
    assert git.upstream() == "origin/main"
    assert _sh(tmp_path, "--git-dir", str(bare), "rev-parse", "main") == git.resolve("HEAD")


def test_unrelated_histories_merge_with_ours_on_overlap(tmp_path, remote):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git = sync_git(repo)
    git.init()
    git.rename_branch("main")
    _member_commits(repo, "mine/b.txt", "b\n")
    _member_commits(repo, ".gitattributes", "ours\n")
    git.remote_add("origin", str(remote))
    git.fetch(None, branch="main")
    assert git.merge_base("HEAD", "origin/main") is None
    assert git.tree_paths("HEAD") == {"mine/b.txt", ".gitattributes"}
    assert git.tree_paths("origin/main") == {"realms/r/a.txt"}
    assert git.tree_paths("refs/heads/none") == frozenset()
    git.merge_unrelated_ours("origin/main")
    assert git.tree_paths("HEAD") == {"mine/b.txt", ".gitattributes", "realms/r/a.txt"}
    assert git.is_ancestor("origin/main", "HEAD")


def test_move_and_add_all_under_stage_the_deletions(tmp_path, remote):
    """A re-key moves ``realms/<old>`` to ``realms/<new>`` and deletes a file under it: both reach the commit."""

    repo = _clone(tmp_path, remote)
    _member_commits(repo, "realms/r/gone.txt", "g\n")
    git = sync_git(repo)
    git.move("realms/r", "realms/s")
    (repo / "realms/s/gone.txt").unlink()
    (repo / "outside.txt").write_text("o\n", encoding="utf-8")
    git.add(["realms"], all_under=True)
    git.commit("re-key", paths=["realms"])
    assert git.tree_paths("HEAD") == {"realms/s/a.txt"}
    assert [c.path for c in git.changed()] == ["outside.txt"]


def test_add_of_a_path_that_is_gone_stages_its_deletion(tmp_path, remote):
    """Publish and re-key name a realm subtree that may no longer exist on disk; git 2.x stages its removal.

    dulwich 1.2.21's ``porcelain.add`` stages deletions under a directory it is given, but is never given
    one that is gone: the DULWICH arm's own removal is what this pins."""

    repo = _clone(tmp_path, remote)
    _member_commits(repo, "realms/q/b.txt", "b\n")
    git = sync_git(repo)
    (repo / "realms/q/b.txt").unlink()
    (repo / "realms/q").rmdir()
    git.add(["realms/q"])
    git.commit("drop q")
    assert git.tree_paths("HEAD") == {"realms/r/a.txt"}
    assert git.changed() == ()


def test_read_tree_at_writes_one_versions_subtree(tmp_path, remote):
    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    first = git.resolve("HEAD")
    _member_commits(repo, "realms/r/a.txt", "two\n")
    dest = tmp_path / "out"
    dest.mkdir()
    tree = git.read_tree_at(first, "realms/r", dest)
    assert tree is not None and (tree / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert git.read_tree_at(first, "realms/none", dest) is None
    assert git.resolve("deadbeef" * 5) is None
    assert git.resolve(first[:12]) == first
    assert (repo / "realms/r/a.txt").read_text(encoding="utf-8") == "two\n"  # no ref moved


def test_unsent_names_the_commits_a_push_would_send(tmp_path, remote):
    """Killing mutation: either backend answering every commit of ``HEAD`` -> the pushed one is named, red."""

    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    assert git.unsent() == ()
    _member_commits(repo, "realms/r/b.txt", "b\n", "one")
    first = git.resolve("HEAD")
    _member_commits(repo, "realms/r/b.txt", "c\n", "two")
    assert set(git.unsent()) == {first, git.resolve("HEAD")}
    git.remote_remove("origin")
    assert git.unsent() == ()
    git.remote_add("origin", str(tmp_path / "another.git"))
    assert len(git.unsent()) == 3  # a repository that has nothing yet gets them all


def test_changed_between_lists_a_subtrees_adds_changes_and_deletes(tmp_path, remote):
    """RT-FU-A-REALM-STATUS-SAYS-WHAT-A-PULL-WOULD-CHANGE: what a pull would bring, by path. Killing mutation
    (run 2026-11-21): either backend dropping the ``old`` side -> the deleted ``a.txt`` is missing, red."""

    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    first = git.resolve("HEAD")
    _member_commits(repo, "realms/r/b.txt", "b\n", "add")
    _member_commits(repo, "outside.txt", "o\n", "not the realm")
    (repo / "realms/r/a.txt").unlink()
    git.add(["realms/r/a.txt"])
    git.commit("delete")
    assert git.changed_between(first, "HEAD", "realms/r/") == ("realms/r/a.txt", "realms/r/b.txt")
    assert git.changed_between("HEAD", "HEAD", "realms/r/") == ()
    assert git.changed_between("deadbeef" * 5, "HEAD", "realms/r/") == ()


def test_diff_shows_an_edit_and_a_new_file_the_same_on_both_backends(tmp_path, remote):
    """MC-PHONE-FILES-GIT-STATUS-AND-DIFF-ON-A-PHONE-PROJECT-FOLDER: the path-scoped diff, ``HEAD``'s blob against
    the file, answered byte for byte alike by both backends (one expected text, run per backend). Killing
    mutation (run 2026-11-21, w1118a-pfiles): ``git_dulwich.diff`` answering the working file for both sides ->
    the edit reads ``unchanged``, red on the dulwich arm only."""

    repo = _clone(tmp_path, remote)
    git = sync_git(repo)
    (repo / "realms/r/a.txt").write_text("one\ntwo", encoding="utf-8", newline="")
    (repo / "new.txt").write_text("fresh\n", encoding="utf-8", newline="")
    (repo / "blob.bin").write_bytes(b"\x00\x01")
    edit, new, binary = git.diff(["realms/r/a.txt", "new.txt", "blob.bin"])
    assert (edit.change, edit.body) == ("modified", "text")
    assert edit.text == ("--- a/realms/r/a.txt\n+++ b/realms/r/a.txt\n@@ -1 +1,2 @@\n one\n+two\n"
                         "\\ No newline at end of file\n")
    assert (new.change, new.body, new.text) == ("added", "text", "--- /dev/null\n+++ b/new.txt\n@@ -0,0 +1 @@\n+fresh\n")
    assert (binary.change, binary.body, binary.text) == ("added", "binary", "")
    (repo / "realms/r/a.txt").unlink()
    (gone,) = git.diff(["realms/r/a.txt"])
    assert (gone.change, gone.text) == ("deleted", "--- a/realms/r/a.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-one\n")
    assert git.diff(["realms/r", "nowhere.txt"]) == ()  # a folder and an absent path are left out
    assert git.changed() != ()  # nothing was staged or committed by a diff
    assert git.resolve("HEAD") == _sh(repo, "rev-parse", "HEAD")


# -- the backend is the profile's choice (S6) ---------------------------------------------------------


def test_the_backend_is_read_from_config_per_call_and_an_unknown_one_refuses(tmp_path, sync_git_backend, monkeypatch):
    from agent_runtime.realm_git import SyncGitBackend, sync_git_backend as selector
    from agent_runtime.realm_git.git_binary import BinarySyncGit
    from agent_runtime.realm_git.git_dulwich import DulwichSyncGit
    from tests.agent_runtime.conftest import _use_realm_sync_backend

    expected = BinarySyncGit if sync_git_backend is SyncGitBackend.BINARY else DulwichSyncGit
    assert type(sync_git(tmp_path)) is expected
    _use_realm_sync_backend(monkeypatch, "svn")
    with pytest.raises(RealmSyncError) as refused:
        selector()
    assert refused.value.code == "sync_backend_unknown"


def test_a_backend_the_build_does_not_ship_refuses_typed(tmp_path, monkeypatch):
    """A desktop bundle switches ``git_dulwich`` off; a hand-edited ``git_backend: dulwich`` there gets
    a typed refusal, never a bare ImportError. Mutation: drop the ``except ImportError`` arm -> red."""

    import sys

    from tests.agent_runtime.conftest import _use_realm_sync_backend

    _use_realm_sync_backend(monkeypatch, "dulwich")
    monkeypatch.setitem(sys.modules, "agent_runtime.realm_git.git_dulwich", None)  # the module is not shipped
    with pytest.raises(RealmSyncError) as refused:
        sync_git(tmp_path)
    assert refused.value.code == "sync_backend_unavailable"

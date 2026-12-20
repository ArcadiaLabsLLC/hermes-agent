"""RT-BRAIN-PATHS-PLAIN-LIST slice 4: the brains' remote check against real git.

A bare origin two commits ahead of a clone: hermes's own brain (workspace / personal) is fast-forwarded when
clean and kept when dirty; a slot brain (the user's repo) is only counted; a brain with no upstream is null.
"""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

from agent_runtime.work import brain_paths
from agent_runtime.work import checkout_remote as brain_remote
import pytest

from agent_runtime.work import RemoteCheck, check_brain, pull_checkout
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.workspaces import BRAIN_PATH_INPUTS


@pytest.fixture(autouse=True)
def _brain_paths_listener():
    """A slot bind reaches the brain-path list through its listener, inside a serve scope, as in a serve or a harness verb."""

    from agent_runtime.vocabulary import ServeScope, serve_scope_bound

    scope = ServeScope("test")
    with serve_scope_bound(scope):
        brain_paths.register_brain_paths_listener(BRAIN_PATH_INPUTS)
        yield
    scope.close()

ID = ("-c", "user.name=t", "-c", "user.email=t@t.invalid")


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *ID, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _behind_by_two(tmp_path: Path, name: str) -> Path:
    origin = tmp_path / f"{name}.git"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    seed = tmp_path / f"{name}-seed"
    git("clone", "-q", str(origin), str(seed), cwd=tmp_path)
    (seed / "Work_Brain" / "20 — Active Initiatives").mkdir(parents=True)
    (seed / "Work_Brain" / "20 — Active Initiatives" / "q.md").write_text("---\ntype: queue\n---\n", encoding="utf-8")
    (seed / "Work_Brain" / "TODO.md").write_text("# TODO\n", encoding="utf-8")
    git("add", "-A", cwd=seed)
    git("commit", "-q", "-m", "one", cwd=seed)
    git("push", "-q", "origin", "main", cwd=seed)
    brain = tmp_path / name
    git("clone", "-q", str(origin), str(brain), cwd=tmp_path)
    for n in (2, 3):
        (seed / "Work_Brain" / f"n{n}.md").write_text(f"{n}\n", encoding="utf-8")
        git("add", "-A", cwd=seed)
        git("commit", "-q", "-m", f"c{n}", cwd=seed)
    git("push", "-q", "origin", "main", cwd=seed)
    return brain


def _head(repo: Path) -> str:
    return git("rev-parse", "HEAD", cwd=repo).strip()


def test_hermes_own_brain_fast_forwards_when_clean(tmp_path):
    """Mutation: drop the ``merge --ff-only`` arm in ``check_brain`` -> behind stays 2, red."""
    brain = _behind_by_two(tmp_path, "ws")
    before = _head(brain)
    assert check_brain(str(brain), "workspace") == 0
    assert _head(brain) != before and (brain / "Work_Brain" / "n3.md").is_file()


def test_a_dirty_workspace_brain_is_counted_not_moved(tmp_path):
    """Mutation: drop the ``_clean`` gate -> the merge runs over a dirty tree, HEAD moves, red."""
    brain = _behind_by_two(tmp_path, "ws")
    (brain / "Work_Brain" / "TODO.md").write_text("# edited, uncommitted\n", encoding="utf-8")
    before = _head(brain)
    assert check_brain(str(brain), "personal") == 2 and _head(brain) == before


def test_a_slot_brain_is_only_counted(tmp_path):
    """Mutation: add ``slot`` to ``FAST_FORWARD_KINDS`` -> the user's repo moves, red."""
    brain = _behind_by_two(tmp_path, "app")
    before = _head(brain)
    assert check_brain(str(brain), "slot") == 2 and _head(brain) == before


def test_no_upstream_or_no_repo_is_null(tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    git("init", "-q", str(lone), cwd=tmp_path)
    assert check_brain(str(lone), "workspace") is None
    assert check_brain(str(tmp_path / "missing"), "workspace") is None


def _listing(entries: dict[str, str]) -> dict:
    """A list whose brains are ``{path: kind}`` (each with a brain folder)."""

    slots = [{"slot": f"s{i}", "path": p, "brain_dir": "Work_Brain"} for i, (p, k) in enumerate(entries.items())
             if k == "slot"]
    own = [p for p, k in entries.items() if k == "workspace"]
    return {"schema_version": 2, "personal": {"path": None, "brain_dir": None},
            "workspaces": {"ws": {"name": "W", "brain": {"path": own[0] if own else None,
                                                         "brain_dir": "Work_Brain" if own else None},
                                  "slots": slots}}}


def test_a_tick_is_bounded_round_robin_and_writes_the_counts(tmp_path, monkeypatch):
    """Mutations: drop the ``per_tick`` slice -> all three checked in one tick, red; drop the cursor advance ->
    the second tick re-checks the first brains, red."""
    paths_ = {str(tmp_path / f"b{i}"): "slot" for i in range(3)}
    monkeypatch.setattr(brain_remote, "read_brain_paths", lambda: _listing(paths_))
    monkeypatch.setattr(brain_remote, "check_brain", lambda path, kind: 7)
    written: list[dict] = []
    monkeypatch.setattr(brain_remote, "write_brain_paths", lambda behind: written.append(dict(behind)) or True)
    monkeypatch.setattr(brain_remote, "held_counts", dict)
    check = RemoteCheck(per_tick=2)
    first = check.tick()["checked"]
    second = check.tick()["checked"]
    assert len(first) == 2 and second[0] not in first and set(first) | set(second) == set(paths_)
    assert written[-1] == {path: 7 for path in paths_}


def test_one_checkout_bound_as_slot_and_own_is_never_fast_forwarded(tmp_path, monkeypatch):
    shared = str(tmp_path / "shared")
    listing = _listing({shared: "workspace"})
    listing["workspaces"]["ws"]["slots"] = [{"slot": "s", "path": shared, "brain_dir": "X_Brain"}]
    monkeypatch.setattr(brain_remote, "read_brain_paths", lambda: listing)
    assert RemoteCheck().due() == [(shared, "slot")]


def test_a_brain_already_in_flight_is_skipped(tmp_path, monkeypatch):
    path = str(tmp_path / "b")
    monkeypatch.setattr(brain_remote, "read_brain_paths", lambda: _listing({path: "slot"}))
    monkeypatch.setattr(brain_remote, "write_brain_paths", lambda behind: False)
    monkeypatch.setattr(brain_remote, "held_counts", dict)
    check = RemoteCheck()
    check._inflight.add(path)
    assert check.tick()["checked"] == []


def test_the_measured_count_reaches_the_written_list(tmp_path):
    """End to end on the isolated home: a workspace slot behind its upstream lists ``behind: 2``."""
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.workspaces import bind
    from agent_runtime.workspace_admin.workspace_slot_declare import declare

    brain = _behind_by_two(tmp_path, "app")
    WorkspaceStore().create(name="R", workspace_id="ws-r")
    declare("ws-r", [{"name": "app", "repo": {"clone_url": "https://example.com/a.git"}}],
            issued_at="2026-11-02T22:00:00+00:00", machine="m")
    bind("ws-r", "app", str(brain), issued_at="2026-11-02T22:00:00+00:00")
    RemoteCheck().tick()
    listed = json.loads(brain_paths.brain_paths_path().read_text(encoding="utf-8"))
    assert listed["workspaces"]["ws-r"]["slots"][0]["behind"] == 2


def test_a_phone_never_asks_the_git_program_for_a_project_brain(tmp_path, monkeypatch):
    """RT-FU-A-PHONE-NEVER-ASKS-THE-GIT-PROGRAM-TO-CHECK-A-PROJECT-BRAINS-REMOTE: under the phone's installed
    profile (``agent_runtime.vocabulary.git_cmd`` switched off, though shipped pinned), a bound project holding a brain
    is checked by no git process and the tick fails nothing. Killing mutation: drop the
    ``installed_switched_off`` check from ``RemoteCheck.due`` -> a ``run_git`` call per brain, red."""
    import sys

    from agent_runtime.vocabulary import git_cmd
    from agent_runtime.install_roots import installed_profile
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.workspaces import bind
    from agent_runtime.workspace_admin.workspace_slot_declare import declare

    brain = _behind_by_two(tmp_path, "app")
    WorkspaceStore().create(name="R", workspace_id="ws-r")
    declare("ws-r", [{"name": "app", "repo": {"clone_url": "https://example.com/a.git"}}],
            issued_at="2026-11-02T22:00:00+00:00", machine="m")
    bind("ws-r", "app", str(brain), issued_at="2026-11-02T22:00:00+00:00")
    assert RemoteCheck().due() == [(str(brain), "slot")]  # positive control: a desktop checks it
    calls: list = []
    monkeypatch.setattr(git_cmd, "run_git", lambda args, **_: calls.append(args))
    monkeypatch.setattr(installed_profile, "PHONE_PLATFORMS", frozenset({*installed_profile.PHONE_PLATFORMS, sys.platform}))
    assert RemoteCheck().tick() == {"checked": [], "written": False}
    assert calls == []


def test_the_ticker_ticks_until_stopped(monkeypatch):
    ticks: list[int] = []
    stop = threading.Event()

    class _Check:
        def tick(self):
            ticks.append(1)
            if len(ticks) >= 2:
                stop.set()

    from agent_runtime.serve_process.queued_turns import start_brain_remote_ticker

    thread = start_brain_remote_ticker(stop_event=stop, interval_s=0.01, check=_Check())
    thread.join(timeout=5)
    assert not thread.is_alive() and len(ticks) >= 2


# ── runtime.work.pull's git half (RT-WORK-PULL-PROJECT-CHECKOUT) ──────────────────


def test_pull_fast_forwards_a_clean_project_checkout_and_writes_its_count(tmp_path, monkeypatch):
    """Mutation: drop the ``merge --ff-only`` in ``pull_checkout`` -> pulled 0 / behind 2, red."""
    brain = _behind_by_two(tmp_path, "app")
    written: list[dict] = []
    monkeypatch.setattr(brain_remote, "write_brain_paths", lambda behind: written.append(dict(behind)) or True)
    monkeypatch.setattr(brain_remote, "held_counts", dict)
    answer = pull_checkout(brain)
    assert answer["pulled"] == 2 and answer["behind"] == 0 and answer["head"] == _head(brain)
    assert (brain / "Work_Brain" / "n3.md").is_file() and written == [{str(brain): 0}]
    assert pull_checkout(brain)["pulled"] == 0


def test_pull_refuses_dirty_diverged_and_upstreamless_checkouts(tmp_path, monkeypatch):
    """Mutations: drop the ``collide`` refusal -> git's own refusal words come back, not ``would overwrite:
    Work_Brain/n2.md``, red; drop the ``_ahead`` gate -> the diverged ff fails as worktree_dirty, red."""
    monkeypatch.setattr(brain_remote, "write_brain_paths", lambda behind: True)
    dirty = _behind_by_two(tmp_path, "dirty")
    (dirty / "Work_Brain" / "n2.md").write_text("mine\n", encoding="utf-8")  # the pull brings its own n2.md
    diverged = _behind_by_two(tmp_path, "div")
    (diverged / "local.md").write_text("mine\n", encoding="utf-8")
    git("add", "-A", cwd=diverged)
    git("commit", "-q", "-m", "mine", cwd=diverged)
    lone = tmp_path / "lone"
    lone.mkdir()
    git("init", "-q", str(lone), cwd=tmp_path)
    for path, reason in ((dirty, Reason.WORKTREE_DIRTY), (diverged, Reason.REMOTE_DIVERGED),
                         (lone, Reason.REMOTE_MISSING), (tmp_path / "plain", Reason.NOT_A_REPO)):
        before = _head(path) if (path / ".git").exists() and path is not lone else None
        with pytest.raises(WorkRefused) as refused:
            pull_checkout(path)
        assert refused.value.reason is reason, path
        assert before is None or _head(path) == before
        if path is dirty:
            assert refused.value.detail == "would overwrite: Work_Brain/n2.md"
            assert (dirty / "Work_Brain" / "n2.md").read_text(encoding="utf-8") == "mine\n"


def test_pull_moves_past_an_edit_to_a_file_the_pull_does_not_touch(tmp_path, monkeypatch):
    """RT-WORK-PULL-PAST-UNRELATED-EDITS: a tool's stray rewrite elsewhere never blocks the board.
    Mutation: put back a blanket ``_clean`` refusal before the merge -> worktree_dirty, red."""
    monkeypatch.setattr(brain_remote, "write_brain_paths", lambda behind: True)
    brain = _behind_by_two(tmp_path, "app")
    (brain / "Work_Brain" / "TODO.md").write_text("# edited\n", encoding="utf-8")
    (brain / "scratch.txt").write_text("untracked\n", encoding="utf-8")
    assert pull_checkout(brain)["pulled"] == 2
    assert (brain / "Work_Brain" / "n3.md").is_file()
    assert (brain / "Work_Brain" / "TODO.md").read_text(encoding="utf-8") == "# edited\n"
    assert (brain / "scratch.txt").is_file()


def test_pull_drops_a_local_copy_that_already_equals_the_incoming_file(tmp_path, monkeypatch):
    """The upstream made the same rewrite the local tool did (2026-11-13: a pub-get re-quoted pubspec.lock and
    the fix landed upstream): nothing is lost, so the pull goes through. Mutation: count every in-the-way path
    as a collision (drop the ``_matches_upstream`` split) -> worktree_dirty, red."""
    monkeypatch.setattr(brain_remote, "write_brain_paths", lambda behind: True)
    brain = _behind_by_two(tmp_path, "app")
    seed = tmp_path / "app-seed"
    (seed / "Work_Brain" / "TODO.md").write_text("# TODO\nquoted\n", encoding="utf-8")
    git("commit", "-q", "-am", "requote", cwd=seed)
    git("push", "-q", "origin", "main", cwd=seed)
    (brain / "Work_Brain" / "TODO.md").write_text("# TODO\nquoted\n", encoding="utf-8")  # tracked, same bytes
    (brain / "Work_Brain" / "n3.md").write_text("3\n", encoding="utf-8")  # untracked, same bytes
    assert pull_checkout(brain)["pulled"] == 3
    assert _head(brain) == git("rev-parse", "origin/main", cwd=brain).strip()
    assert git("status", "--porcelain", cwd=brain) == ""


# ── RT-SLOT-BRAIN-MAKE-REMOTE: a remote-less Project checkout gets a private repository on the person's ask ──


class _FakeGitHub:
    """``connected_github`` / ``create_private_repo`` faked; a local bare repository plays the created one
    (``url.<dir>.insteadOf``). Nothing reaches ``gh``, a network or a real account."""

    HOST = "https://github.example/octo/"

    def __init__(self, root: Path, monkeypatch) -> None:
        from agent_runtime.work.boards.work_store import git_host_account

        self.root, self.created, self.refuse = root, [], None
        root.mkdir()
        monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
        monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{root.as_posix()}/.insteadOf")
        monkeypatch.setenv("GIT_CONFIG_VALUE_0", self.HOST)
        monkeypatch.setattr(git_host_account, "connected_github",
                            lambda *a, **k: git_host_account.GitHubAccount("octo", "test"))
        monkeypatch.setattr(git_host_account, "create_private_repo", self.create)

    def create(self, account, name):
        from agent_runtime.work.boards.work_store.git_host_account import GitHostRefused

        if self.refuse is not None:
            raise GitHostRefused(self.refuse, name)
        git("init", "-q", "--bare", "-b", "main", str(self.root / f"{name}.git"), cwd=self.root)
        self.created.append(name)
        return f"{self.HOST}{name}.git"


def _project(tmp_path: Path, name: str = "My App") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    git("init", "-q", "-b", "main", str(repo), cwd=tmp_path)
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "main work", cwd=repo)
    git("checkout", "-q", "-b", "feature", cwd=repo)
    (repo / "b.md").write_text("b\n", encoding="utf-8")
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "feature work", cwd=repo)
    return repo


def test_a_remote_less_checkout_gets_a_private_repo_with_only_its_current_branch(tmp_path, monkeypatch):
    """RULED 2026-11-12: push the CURRENT branch only. Mutation: ``push --all`` in place of the current branch
    (``adopt_remote`` with ``branch=current``) -> ``main`` reaches the host, red."""
    from agent_runtime.work import make_checkout_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    repo = _project(tmp_path)
    made = make_checkout_remote(repo)
    bare = hub.root / "my-app.git"
    assert hub.created == ["my-app"] and made == {"url": f"{hub.HOST}my-app.git", "repo_name": "my-app",
                                                    "branch": "feature", "git_account": "octo"}
    assert git("for-each-ref", "--format=%(refname)", "refs/heads", cwd=bare).split() == ["refs/heads/feature"]
    assert git("rev-parse", "feature", cwd=bare) == git("rev-parse", "HEAD", cwd=repo)
    assert git("rev-parse", "--abbrev-ref", "@{u}", cwd=repo).strip() == "origin/feature"


@pytest.mark.parametrize("case, reason", [
    ("remote", Reason.REMOTE_EXISTS), ("dirty", Reason.WORKTREE_DIRTY), ("detached", Reason.INVALID),
    ("refused", Reason.REMOTE_EXISTS), ("missing", Reason.NOT_A_REPO),
])
def test_making_a_remote_is_refused_and_leaves_the_checkout_as_it_was(tmp_path, monkeypatch, case, reason):
    """A refused creation adds no ``origin``. Mutation: add ``origin`` (``git remote add``) before
    ``create_private_repo`` in ``make_checkout_remote`` -> the ``refused`` case leaves a remote, red."""
    from agent_runtime.work import make_checkout_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    repo = _project(tmp_path) if case != "missing" else tmp_path / "missing"
    if case == "remote":
        git("remote", "add", "upstream", "https://example.invalid/x.git", cwd=repo)
    elif case == "dirty":
        (repo / "a.md").write_text("edited\n", encoding="utf-8")
    elif case == "detached":
        git("checkout", "-q", "--detach", cwd=repo)
    elif case == "refused":
        hub.refuse = Reason.REMOTE_EXISTS
    before = git("remote", cwd=repo) if case != "missing" else ""
    with pytest.raises(WorkRefused) as refused:
        make_checkout_remote(repo)
    assert refused.value.reason is reason
    assert hub.created == []
    assert not repo.exists() if case == "missing" else git("remote", cwd=repo) == before


def test_create_brain_promote_on_a_slot_is_the_door(tmp_path, monkeypatch):
    """``runtime.work.create_brain {slot, promote: true}`` reaches ``make_checkout_remote`` for the bound slot's
    checkout. Mutation: drop the ``promote`` arm in ``store.create_brain`` -> no repository is made, red."""
    from types import SimpleNamespace

    from agent_runtime.work import store

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    repo = _project(tmp_path)
    board = SimpleNamespace(slot="app", bound_here=True, checkout=repo)
    monkeypatch.setattr(store.boards_store, "workspace_boards", lambda ws: [board])
    monkeypatch.setattr(store.boards_store, "pick", lambda boards, slot: boards[0] if slot == "app" else None)
    scope = SimpleNamespace(workspace_id="ws_app")
    answer = store.create_brain(scope, {"slot": "app", "promote": True, "request_id": "r1"}, "operator")
    assert answer["slot"] == "app" and answer["remote"]["branch"] == "feature" and hub.created == ["my-app"]


# ── RT-SLOT-BRAIN-OFFER-NAMES-REPO-AND-BRANCH: the offer says what the press would make, before it is pressed ──


@pytest.mark.parametrize("case, expected", [
    ("offered", {"state": "present", "reason": "remote_offered", "git_account": "octo", "repo_name": "my-app",
                 "branch": "feature"}),
    ("no_account", {"state": "present", "reason": "needs_git_account", "repo_name": "my-app", "branch": "feature"}),
    ("remote", {"state": "remote", "clone_url": "https://example.invalid/mine.git"}),
    ("dirty", {"state": "present", "reason": "worktree_dirty"}),
    ("detached", {"state": "present", "reason": "invalid_request"}),
    ("plain", {"state": "present", "reason": "remote_offered", "git_account": "octo", "repo_name": "plain",
               "branch": "main"}),
    ("missing", {"state": "present", "reason": "not_a_repo"}),
])
def test_a_project_checkouts_offer_names_repo_branch_and_account_before_any_press(tmp_path, monkeypatch, case,
                                                                                   expected):
    """Each state the press would meet, read without pressing: nothing is created. Mutations (2026-11-12): drop
    ``branch`` from the offer -> ``offered`` / ``no_account`` red; answer every ``remote_exists`` as ``present``
    -> ``remote`` red."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import checkout_remote_state

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    repo = _project(tmp_path) if case not in ("plain", "missing") else tmp_path / case
    if case == "plain":
        repo.mkdir()
        (repo / "notes.md").write_text("n\n", encoding="utf-8")
    elif case == "no_account":
        monkeypatch.setattr(git_host_account, "connected_github", lambda *a, **k: None)
    elif case == "remote":
        git("remote", "add", "origin", "https://example.invalid/mine.git", cwd=repo)
    elif case == "dirty":
        (repo / "a.md").write_text("edited\n", encoding="utf-8")
    elif case == "detached":
        git("checkout", "-q", "--detach", cwd=repo)
    assert checkout_remote_state(repo) == expected
    assert hub.created == []
    assert case != "plain" or not (repo / ".git").exists()  # the offer reads; only the press sets git up
    assert case in ("plain", "missing", "remote") or git("remote", cwd=repo) == ""


def test_capabilities_carry_each_bound_project_checkouts_offer(tmp_path, monkeypatch):
    """``capabilities.slot_brains.<ws>.<slot>``: the bound Project checkouts only — not the workspace's own
    default brain, not a slot bound on another machine. Mutation: drop the ``slot_brains`` key from
    ``_work_capabilities`` -> red."""
    from types import SimpleNamespace

    from agent_runtime.work import service
    from agent_runtime.work import board as boards_store

    _FakeGitHub(tmp_path / "host", monkeypatch)
    repo = _project(tmp_path)
    found = [SimpleNamespace(slot="app", is_default=False, bound_here=True, checkout=repo),
             SimpleNamespace(slot="elsewhere", is_default=False, bound_here=False, checkout=None),
             SimpleNamespace(slot="boards", is_default=True, bound_here=True, checkout=tmp_path)]
    monkeypatch.setattr(boards_store, "workspace_boards", lambda ws: found if ws == "ws_app" else [])
    monkeypatch.setattr(service, "workspace_ids", lambda: ["ws_app"])
    monkeypatch.setattr(service, "_brain_state", lambda ws, *, observe: {"state": "present"})
    monkeypatch.setattr(service, "scopes", lambda install: [])
    caps = service._work_capabilities("inst-1")
    assert caps["slot_brains"] == {"ws_app": {"app": {
        "state": "present", "reason": "remote_offered", "git_account": "octo", "repo_name": "my-app",
        "branch": "feature"}}}


# ── MC-PROJECT-BRAIN-PRESS-LEAVES-AN-EMPTY-REPOSITORY: a push that does not land leaves the folder offered ──


class _ExistingAwareHub(_FakeGitHub):
    """Refuses ``remote_exists`` for a name made before, as GitHub does; ``private_repo_url`` answers the bare
    repository's URL when it exists (every fake repository is private)."""

    def __init__(self, root: Path, monkeypatch) -> None:
        from agent_runtime.work.boards.work_store import git_host_account

        super().__init__(root, monkeypatch)
        monkeypatch.setattr(git_host_account, "private_repo_url", self.private_url)

    def create(self, account, name):
        from agent_runtime.work.boards.work_store.git_host_account import GitHostRefused

        if (self.root / f"{name}.git").exists():
            raise GitHostRefused(Reason.REMOTE_EXISTS, f"{self.HOST}{name}.git")
        return super().create(account, name)

    def private_url(self, account, name):
        return f"{self.HOST}{name}.git" if (self.root / f"{name}.git").exists() else None

    def reject_pushes(self, name: str, on: bool) -> None:
        hook = self.root / f"{name}.git" / "hooks" / "pre-receive"
        if on:
            hook.write_text("#!/bin/sh\necho refused by the test host >&2\nexit 1\n", encoding="utf-8")
            hook.chmod(0o755)
        else:
            hook.unlink()


def _reject_on_create(hub: _ExistingAwareHub) -> None:
    made = hub.create

    def create(account, name):
        url = made(account, name)
        hub.reject_pushes(name, True)
        return url

    hub.create = create


def test_a_failed_push_leaves_the_folder_offered(tmp_path, monkeypatch):
    """Seen live 2026-11-14: ``origin`` was added before the push, so a push that died left a remote and the
    offer never came back. Mutation: ``git remote add origin`` before ``_push_first`` in
    ``make_checkout_remote`` -> the checkout keeps a remote and reads ``remote``, red."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import checkout_remote_state, make_checkout_remote

    hub = _ExistingAwareHub(tmp_path / "host", monkeypatch)
    _reject_on_create(hub)
    monkeypatch.setattr(git_host_account, "create_private_repo", hub.create)
    repo = _project(tmp_path)
    with pytest.raises(WorkRefused) as refused:
        make_checkout_remote(repo)
    assert refused.value.reason is Reason.PUSH_REFUSED
    assert "made octo/my-app but could not push feature" in refused.value.detail
    assert git("remote", cwd=repo) == ""
    assert checkout_remote_state(repo)["reason"] == "remote_offered"


def test_a_second_press_pushes_into_the_empty_private_repo_the_first_made(tmp_path, monkeypatch):
    """The retry: the repository the failed press made is still there and empty. Mutation: drop the
    ``_reusable_repo`` arm (re-raise ``remote_exists``) -> the second press is refused, red."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import make_checkout_remote

    hub = _ExistingAwareHub(tmp_path / "host", monkeypatch)
    _reject_on_create(hub)
    monkeypatch.setattr(git_host_account, "create_private_repo", hub.create)
    repo = _project(tmp_path)
    with pytest.raises(WorkRefused):
        make_checkout_remote(repo)
    hub.reject_pushes("my-app", False)
    made = make_checkout_remote(repo)
    bare = hub.root / "my-app.git"
    assert made["url"] == f"{hub.HOST}my-app.git" and hub.created == ["my-app"]
    assert git("rev-parse", "feature", cwd=bare) == git("rev-parse", "HEAD", cwd=repo)
    assert git("rev-parse", "--abbrev-ref", "@{u}", cwd=repo).strip() == "origin/feature"


def test_a_retry_that_cannot_push_says_it_reused_the_repository(tmp_path, monkeypatch, caplog):
    """Seen live 2026-11-14: a retry that pushed into the empty repository an earlier press made refused with
    "made ... but could not push" — it made nothing. Mutation: drop the ``reused`` arm in ``_push_first``
    (always "made") -> red."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import make_checkout_remote

    hub = _ExistingAwareHub(tmp_path / "host", monkeypatch)
    _reject_on_create(hub)
    monkeypatch.setattr(git_host_account, "create_private_repo", hub.create)
    repo = _project(tmp_path)
    with pytest.raises(WorkRefused):
        make_checkout_remote(repo)
    with caplog.at_level("WARNING", logger=brain_remote.logger.name), pytest.raises(WorkRefused) as refused:
        make_checkout_remote(repo)
    assert refused.value.reason is Reason.PUSH_REFUSED and hub.created == ["my-app"]
    assert refused.value.detail.startswith("could not push feature into the existing octo/my-app: ")
    logged = [r.getMessage() for r in caplog.records if "brain remote" in r.getMessage()]
    assert logged and logged[-1].startswith("brain remote: could not push feature into the existing octo/my-app: ")
    assert git("remote", cwd=repo) == ""


def test_an_existing_repository_that_holds_commits_is_never_reused(tmp_path, monkeypatch):
    """Only an EMPTY repository is pushed into. Mutation: drop the ``str(listed.stdout).strip()`` test in
    ``_reusable_repo`` -> the press pushes into someone's repository, red."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import make_checkout_remote

    hub = _ExistingAwareHub(tmp_path / "host", monkeypatch)
    monkeypatch.setattr(git_host_account, "create_private_repo", hub.create)
    other = _project(tmp_path, "Other")
    bare = hub.root / "my-app.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=hub.root)
    git("push", "-q", str(bare), "main", cwd=other)
    repo = _project(tmp_path)
    with pytest.raises(WorkRefused) as refused:
        make_checkout_remote(repo)
    assert refused.value.reason is Reason.REMOTE_EXISTS
    assert git("remote", cwd=repo) == ""
    assert "refs/heads/feature" not in git("for-each-ref", "--format=%(refname)", cwd=bare)


def test_the_first_push_gets_the_long_budget(tmp_path, monkeypatch):
    """A ~1 GiB checkout's push ran past 300 s. Mutation: drop ``timeout=PUSH_TIMEOUT_S`` in ``_push_first``
    (the 30 s fetch budget) -> red; and a push that does not finish says so."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import PUSH_TIMEOUT_S, make_checkout_remote

    hub = _ExistingAwareHub(tmp_path / "host", monkeypatch)
    monkeypatch.setattr(git_host_account, "create_private_repo", hub.create)
    seen = []
    real = brain_remote._remote_git

    def spy(args, repo, *, timeout=brain_remote.FETCH_TIMEOUT_S):
        if args[0] == "push":
            seen.append(timeout)
            return None
        return real(args, repo, timeout=timeout)

    monkeypatch.setattr(brain_remote, "_remote_git", spy)
    repo = _project(tmp_path)
    with pytest.raises(WorkRefused) as refused:
        make_checkout_remote(repo)
    assert seen == [PUSH_TIMEOUT_S] and PUSH_TIMEOUT_S >= 3600
    assert f"did not finish within {PUSH_TIMEOUT_S} s" in refused.value.detail


# ── RT-SLOT-PRESS-SETS-UP-GIT: a slot folder with no git is set up by the press itself (owner 2026-11-18) ──


def _no_git_folder(tmp_path: Path, files: dict[str, str], name: str = "Plain App") -> Path:
    folder = tmp_path / name
    folder.mkdir()
    for rel, text in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text, encoding="utf-8")
    return folder


def _isolated_identity(tmp_path: Path, monkeypatch, *, name: str | None) -> None:
    """This machine's git identity, controlled: a global config holding ``name`` (or none at all)."""
    config = tmp_path / "global.gitconfig"
    config.write_text(f"[user]\n\tname = {name}\n\temail = {name}@example.invalid\n" if name else "",
                      encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(var, raising=False)


def _host_files(bare: Path) -> list[str]:
    return git("ls-tree", "-r", "--name-only", "main", cwd=bare).split()


def test_a_folder_with_no_git_is_set_up_committed_and_pushed(tmp_path, monkeypatch):
    """``git init -b main``, one first commit of the folder (its ``.gitignore`` honoured), pushed, ``origin/main``
    its upstream. Mutation: drop the ``_has_no_git`` arm in ``_pressable_branch`` -> ``not_a_repo``, red."""
    from agent_runtime.work import make_checkout_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    _isolated_identity(tmp_path, monkeypatch, name="Pat")
    folder = _no_git_folder(tmp_path, {"a.md": "a\n", "src/b.py": "b = 1\n", ".gitignore": "build/\n",
                                       "build/out.bin": "x\n"})
    made = make_checkout_remote(folder)
    bare = hub.root / "plain-app.git"
    assert made == {"url": f"{hub.HOST}plain-app.git", "repo_name": "plain-app", "branch": "main",
                    "git_account": "octo"}
    assert _host_files(bare) == [".gitignore", "a.md", "src/b.py"]
    assert git("rev-list", "--count", "main", cwd=bare).strip() == "1"
    assert git("log", "-1", "--format=%an <%ae>", "main", cwd=bare).strip() == "Pat <Pat@example.invalid>"
    assert git("rev-parse", "--abbrev-ref", "@{u}", cwd=folder).strip() == "origin/main"
    assert git("status", "--porcelain", cwd=folder) == ""


def test_a_folder_with_no_git_never_commits_an_env_file(tmp_path, monkeypatch):
    """``.env*`` stays out of the first commit at any depth; with no ``.gitignore`` one ignoring ``.env*`` is
    written and committed, and the secret stays on disk. Mutation: skip the ``.gitignore`` write in
    ``_set_up_git`` -> no ``.gitignore`` reaches the host, red."""
    from agent_runtime.work import make_checkout_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    _isolated_identity(tmp_path, monkeypatch, name="Pat")
    folder = _no_git_folder(tmp_path, {"app.py": "x = 1\n", ".env": "TOKEN=secret\n",
                                       "config/.env.local": "KEY=secret\n"})
    make_checkout_remote(folder)
    assert _host_files(hub.root / "plain-app.git") == [".gitignore", "app.py"]
    assert ".env*" in (folder / ".gitignore").read_text(encoding="utf-8")
    assert (folder / ".env").read_text(encoding="utf-8") == "TOKEN=secret\n"


def test_an_existing_gitignore_that_misses_env_is_kept_and_env_still_skipped(tmp_path, monkeypatch):
    """The folder's own ``.gitignore`` is never rewritten; ``.env`` files are skipped by the pathspec alone.
    Mutation: drop ``SECRET_PATHSPEC`` from ``_set_up_git``'s ``git add`` -> ``.env`` reaches the host, red."""
    from agent_runtime.work import make_checkout_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    _isolated_identity(tmp_path, monkeypatch, name="Pat")
    folder = _no_git_folder(tmp_path, {"app.py": "x = 1\n", ".env": "TOKEN=secret\n",
                                       "config/.env.prod": "KEY=secret\n", ".gitignore": "*.log\n"})
    make_checkout_remote(folder)
    assert _host_files(hub.root / "plain-app.git") == [".gitignore", "app.py"]
    assert (folder / ".gitignore").read_text(encoding="utf-8") == "*.log\n"


def test_an_empty_folder_gets_an_empty_first_commit(tmp_path, monkeypatch):
    """Decision: an empty folder is set up with an EMPTY first commit (no file written), so the repository has a
    ``main`` to push and to clone. Mutation: drop ``--allow-empty`` from ``_set_up_git``'s commit ->
    ``commit_failed``, red."""
    from agent_runtime.work import make_checkout_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    _isolated_identity(tmp_path, monkeypatch, name="Pat")
    folder = _no_git_folder(tmp_path, {})
    made = make_checkout_remote(folder)
    bare = hub.root / "plain-app.git"
    assert made["branch"] == "main" and _host_files(bare) == []
    assert git("rev-list", "--count", "main", cwd=bare).strip() == "1"
    assert sorted(p.name for p in folder.iterdir()) == [".git"]


def test_with_no_git_identity_the_first_commit_carries_hermes_own(tmp_path, monkeypatch):
    """No ``user.name``/``user.email`` on the machine: the commit carries ``IDENTITY_PAIRS(this_machine())``, the
    default brain's identity. Mutation: return ``()`` always from ``_commit_identity`` -> the commit carries
    git's guessed identity or is refused, red."""
    from agent_runtime.work import make_checkout_remote
    from agent_runtime.work.boards.work_store import brain_skeleton

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    _isolated_identity(tmp_path, monkeypatch, name=None)
    monkeypatch.setattr(brain_skeleton, "this_machine", lambda: "box1")
    folder = _no_git_folder(tmp_path, {"a.md": "a\n"})
    make_checkout_remote(folder)
    author = git("log", "-1", "--format=%an <%ae>", "main", cwd=hub.root / "plain-app.git").strip()
    assert author == "Eternia Harness <harness+box1@eternia.local>"


@pytest.mark.parametrize("case", ["no_account", "commit_fails"])
def test_a_refused_set_up_leaves_the_folder_with_no_git(tmp_path, monkeypatch, case):
    """``needs_git_account`` is refused before git is set up; a set-up that fails is undone (``.git`` and the
    written ``.gitignore`` removed) and refuses ``commit_failed``, nothing made on the host. Mutations: drop the
    cleanup in ``_set_up_git``'s ``except`` -> ``commit_fails`` leaves ``.git``, red; move ``_set_up_git`` above
    the account check -> ``no_account`` leaves ``.git``, red."""
    from agent_runtime.work.boards.work_store import git_host_account
    from agent_runtime.work import checkout_remote as brain_remote

    hub = _FakeGitHub(tmp_path / "host", monkeypatch)
    _isolated_identity(tmp_path, monkeypatch, name="Pat")
    folder = _no_git_folder(tmp_path, {"a.md": "a\n", ".env": "S=1\n"})
    if case == "no_account":
        monkeypatch.setattr(git_host_account, "connected_github", lambda *a, **k: None)
    else:
        monkeypatch.setattr(brain_remote, "_commit_identity", lambda repo: ("commit.gpgsign=true",
                                                                            "gpg.program=no-such-gpg-program"))
    with pytest.raises(WorkRefused) as refused:
        brain_remote.make_checkout_remote(folder)
    assert refused.value.reason is (Reason.NEEDS_GIT_ACCOUNT if case == "no_account" else Reason.COMMIT_FAILED)
    assert sorted(p.name for p in folder.iterdir()) == [".env", "a.md"] and hub.created == []

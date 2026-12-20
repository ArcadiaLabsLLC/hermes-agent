"""The brains' remote check: a fetch every few seconds, its upstream count in the brain-path list.

RT-BRAIN-PATHS-PLAIN-LIST slice 4 (owner sitting 2026-11-02, launcher plan
``EterniaLauncher/docs/archive/mission_control/THREE_BRAINS_ONE_READER_2026-11-02.md`` § Rulings, "Freshness"):

* every :data:`REMOTE_TICK_S` the serve's ticker (``agent_runtime/serve_process/queued_turns.py::
  start_brain_remote_ticker``) checks up to :data:`BRAINS_PER_TICK` brains of
  ``brain_paths.json`` (round robin, one checkout once however many slots bind it), one git process at a time;
* a brain whose branch has an upstream is fetched (bounded by :data:`FETCH_TIMEOUT_S`, never a prompt) and its
  ``HEAD..@{u}`` count measured;
* a WORKSPACE or PERSONAL brain (hermes's own repositories) that is behind and clean is fast-forwarded
  (``merge --ff-only``) and re-measured; a SLOT brain (a bound folder) is the user's working repo — only its count is kept,
  and it is never moved;
* the counts land in the list as each brain's ``behind`` (null: no upstream, not a repo, or unmeasured), so
  Eternia reads "N new upstream" without a call.

A SLOT brain moves only when the user asks: :func:`pull_checkout` is ``runtime.work.pull``'s git half
(RT-WORK-PULL-PROJECT-CHECKOUT) — fetch, then ``merge --ff-only`` past any local edit it does not collide with,
refusing with a typed :class:`~agent_runtime.work.boards.work_store.reasons.Reason` otherwise, and the new count written to the list.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_runtime.work.boards.work_store.brain_paths import brains, held_counts, read_brain_paths, write_brain_paths

__layer__ = "stores"
__all__ = ["BRAINS_PER_TICK", "FETCH_TIMEOUT_S", "REMOTE_TICK_S", "RemoteCheck", "check_brain", "checkout_remote_state",
           "checkout_repo_name", "make_checkout_remote", "pull_checkout"]

logger = logging.getLogger(__name__)

REMOTE_TICK_S = 5.0
#: A tick's bound: at most this many checkouts are fetched per tick; the rest wait for the next.
BRAINS_PER_TICK = 4
FETCH_TIMEOUT_S = 30
#: A Project brain's first push (MC-PROJECT-BRAIN-PRESS-LEAVES-AN-EMPTY-REPOSITORY): a whole checkout's history,
#: so a large folder is given an hour, not ``git_remote_adopt``'s 300 s; the press is the person's, and waits.
PUSH_TIMEOUT_S = 3600
#: The brains hermes owns and may fast-forward; a ``slot`` brain is the user's repo and only counted.
FAST_FORWARD_KINDS = frozenset({"personal", "workspace"})
_CONFIG = ("core.longpaths=true", "credential.interactive=never")
_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}


def _remote_git(args: list[str], repo: Path, *, timeout: float = FETCH_TIMEOUT_S) -> subprocess.CompletedProcess[str] | None:
    from agent_runtime.vocabulary import run_git

    try:
        return run_git(args, repo=repo, config=_CONFIG, timeout=timeout, env={**os.environ, **_ENV})
    except (OSError, subprocess.TimeoutExpired):
        return None


def _count(repo: Path) -> int | None:
    done = _remote_git(["rev-list", "--count", "HEAD..@{u}"], repo)
    if done is None or done.returncode != 0:
        return None
    try:
        return int(str(done.stdout).strip())
    except ValueError:
        return None


def _clean(repo: Path) -> bool:
    done = _remote_git(["status", "--porcelain", "--untracked-files=no"], repo)
    return done is not None and done.returncode == 0 and not str(done.stdout).strip()


def check_brain(path: str, kind: str) -> int | None:
    """Fetch one brain's upstream and answer how far behind it is (after a fast-forward, for hermes's own)."""

    repo = Path(path)
    if not (repo / ".git").exists():
        return None
    upstream = _remote_git(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], repo)
    if upstream is None or upstream.returncode != 0:
        return None
    _remote_git(["fetch", "-q", "--no-tags"], repo)  # a failed fetch still counts against what is known
    behind = _count(repo)
    if kind in FAST_FORWARD_KINDS and behind and _clean(repo):
        merged = _remote_git(["merge", "--ff-only", "-q", "@{u}"], repo)
        if merged is not None and merged.returncode == 0:
            behind = _count(repo)
    return behind


def _ahead(repo: Path) -> int | None:
    done = _remote_git(["rev-list", "--count", "@{u}..HEAD"], repo)
    if done is None or done.returncode != 0:
        return None
    try:
        return int(str(done.stdout).strip())
    except ValueError:
        return None


def checkout_evidence(repo: Path) -> dict[str, Any]:
    def read(*args):
        result = _remote_git(["--no-optional-locks", *args], repo)
        return str(result.stdout).strip() if result is not None and result.returncode == 0 else None

    status = read("status", "--porcelain")
    counts = (read("rev-list", "--left-right", "--count", "HEAD...@{u}") or "").split()
    return {"checkout_head": read("rev-parse", "--verify", "HEAD"),
            "upstream_head": read("rev-parse", "--verify", "@{u}"),
            "dirty": None if status is None else bool(status),
            "ahead": int(counts[0]) if len(counts) == 2 else None,
            "behind": int(counts[1]) if len(counts) == 2 else None}


def pull_checkout(path: Path, *, reviewed=None) -> dict[str, Any]:
    """Fast-forward one checkout to its upstream when clean; answer ``{pulled, behind, head}``.

    Refusals, in the order they are checked: ``not_a_repo`` (no ``.git``), ``remote_missing`` (no upstream:
    a detached HEAD or an untracked branch), ``fetch_failed``, ``remote_diverged`` (local commits the upstream
    lacks), ``worktree_dirty`` (a local edit the pull would overwrite; detail ``would overwrite: <paths>``). A
    checkout already at its upstream answers ``pulled: 0`` and moves nothing.

    Local edits never block on their own (RT-WORK-PULL-PAST-UNRELATED-EDITS, owner 2026-11-13): an edit to a file
    the pull does not touch stays as it is — git's own ``--ff-only`` keeps it — and an edit whose bytes already
    equal the incoming file (a tool's rewrite the upstream also made) is dropped, losing nothing. Only a real
    collision refuses, naming its files, before anything moves.
    """

    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    repo = Path(path)
    if not (repo / ".git").exists():
        raise WorkRefused(Reason.NOT_A_REPO, str(repo))
    upstream = _remote_git(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], repo)
    if upstream is None or upstream.returncode != 0:
        raise WorkRefused(Reason.REMOTE_MISSING, "the checkout's branch has no upstream")
    fetched = _remote_git(["fetch", "-q", "--no-tags"], repo)
    if fetched is None or fetched.returncode != 0:
        raise WorkRefused(Reason.FETCH_FAILED, str(upstream.stdout).strip())
    if reviewed is not None:
        from agent_runtime.work.boards.work_store.models import fingerprint

        principal, slot, expected = reviewed
        state = checkout_evidence(repo)
        if expected != fingerprint([principal, slot, str(path), state]):
            raise WorkRefused(Reason.SYNC_CHANGED)
        if state["dirty"] is not False:
            raise WorkRefused(Reason.WORKTREE_DIRTY)
    behind = _count(repo)
    if behind is None:
        raise WorkRefused(Reason.REMOTE_MISSING, str(upstream.stdout).strip())
    if behind:
        if _ahead(repo):
            raise WorkRefused(Reason.REMOTE_DIVERGED, "the checkout has commits its upstream lacks")
        _fast_forward_past_local_edits(repo)
    after = _count(repo) or 0
    head = _remote_git(["rev-parse", "HEAD"], repo)
    write_brain_paths(behind={**held_counts(), str(repo): after})
    return {"pulled": behind - after, "behind": after, "head": str(head.stdout).strip() if head else None}



def _z_paths(args: list[str], repo: Path) -> set[str]:
    done = _remote_git([args[0], "-z", *args[1:]], repo)  # before any ``--`` pathspec
    if done is None or done.returncode != 0:
        return set()
    return {name for name in str(done.stdout).split("\0") if name}


def _matches_upstream(repo: Path, name: str) -> bool:
    """The local file's bytes already equal the upstream's (both absent counts as equal)."""

    incoming = _remote_git(["rev-parse", "-q", "--verify", f"@{{u}}:{name}"], repo)
    theirs = str(incoming.stdout).strip() if incoming is not None and incoming.returncode == 0 else None
    if not (repo / name).is_file():
        return theirs is None and not (repo / name).exists()
    mine = _remote_git(["hash-object", "--", name], repo)
    return mine is not None and mine.returncode == 0 and str(mine.stdout).strip() == theirs


def _drop_local_copy(repo: Path, name: str, tracked: set[str]) -> None:
    """Put one path back to HEAD (or remove it when HEAD lacks it); its bytes are the upstream's already."""

    if name in tracked:
        _remote_git(["checkout", "-q", "HEAD", "--", name], repo)
        return
    _remote_git(["rm", "-q", "--cached", "--ignore-unmatch", "--", name], repo)
    (repo / name).unlink(missing_ok=True)


def _fast_forward_past_local_edits(repo: Path) -> None:
    """``merge --ff-only`` to the upstream past local edits it does not collide with; refuse a real collision."""

    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    incoming = _z_paths(["diff", "--name-only", "HEAD", "@{u}"], repo)
    edited = _z_paths(["diff", "--name-only", "HEAD"], repo) | _z_paths(["diff", "--name-only", "--cached"], repo)
    untracked = _z_paths(["ls-files", "--others", "--exclude-standard"], repo)
    in_the_way = sorted(incoming & (edited | untracked))
    same = [name for name in in_the_way if _matches_upstream(repo, name)]
    collide = [name for name in in_the_way if name not in same]
    if collide:
        raise WorkRefused(Reason.WORKTREE_DIRTY, "would overwrite: " + ", ".join(collide))
    tracked = _z_paths(["ls-tree", "-r", "--name-only", "HEAD", "--", *same], repo) if same else set()
    for name in same:
        _drop_local_copy(repo, name, tracked)
    merged = _remote_git(["merge", "--ff-only", "-q", "@{u}"], repo)
    if merged is None or merged.returncode != 0:
        detail = str(merged.stderr).strip().splitlines()[:1] if merged is not None else []
        raise WorkRefused(Reason.WORKTREE_DIRTY, detail[0] if detail else "git refused the fast-forward")

def checkout_repo_name(path: Path) -> str:
    """The private repository a remote-less checkout would get: its folder's name, lower-case ``[a-z0-9._-]``."""

    import re

    token = re.sub(r"[^a-z0-9._-]+", "-", Path(path).name.lower()).strip("-.")
    return (token or "project")[:100]


#: The branch a folder with no git is given when the press sets it up (RT-SLOT-PRESS-SETS-UP-GIT).
INIT_BRANCH = "main"
#: Never staged by the press's first commit, whatever the folder's ``.gitignore`` says: ``.env``, ``.env.local``,
#: ``.env.production`` … at any depth (secrets by convention).
SECRET_PATHSPEC = ":(exclude,glob)**/.env*"
#: The ``.gitignore`` the press writes when the folder has none and holds a ``.env*`` file.
SECRET_GITIGNORE = "# Written by Eternia when it set up this repository: never commit secrets.\n.env*\n"


def _has_no_git(repo: Path) -> bool:
    """An existing folder with no ``.git`` of its own: the press sets git up there (RT-SLOT-PRESS-SETS-UP-GIT)."""

    return repo.is_dir() and not (repo / ".git").exists()


def _pressable_branch(repo: Path) -> str:
    """The branch a press would push, or the press's local refusal in its order: ``not_a_repo`` (no such folder,
    or git cannot read it), ``remote_exists``, ``worktree_dirty``, ``invalid`` (a detached HEAD). A folder with no
    git answers :data:`INIT_BRANCH`, the branch the press makes (:func:`_set_up_git`). Local git only, no network."""

    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    # MUTATION: drop this arm and test_a_folder_with_no_git_is_set_up_committed_and_pushed reddens (not_a_repo).
    if _has_no_git(repo):
        return INIT_BRANCH
    remotes = _remote_git(["remote"], repo) if (repo / ".git").exists() else None
    if remotes is None or remotes.returncode != 0:
        raise WorkRefused(Reason.NOT_A_REPO, str(repo.name))
    if str(remotes.stdout).strip():
        raise WorkRefused(Reason.REMOTE_EXISTS, "the checkout already has a remote")
    if not _clean(repo):
        raise WorkRefused(Reason.WORKTREE_DIRTY, "the checkout has uncommitted changes")
    branch = _remote_git(["symbolic-ref", "--short", "-q", "HEAD"], repo)
    if branch is None or branch.returncode != 0 or not str(branch.stdout).strip():
        raise WorkRefused(Reason.INVALID, "the checkout is on no branch")
    return str(branch.stdout).strip()


def _commit_identity(repo: Path) -> tuple[str, ...]:
    """``-c`` pairs for the first commit: none when this machine's git has an identity (the person's own, from
    their config or ``GIT_AUTHOR_*``), else hermes's own commit identity on this machine
    (``work_store.brain_skeleton.IDENTITY_PAIRS``, the one the default brain's commits carry)."""

    from agent_runtime.work.boards.work_store.brain_skeleton import IDENTITY_PAIRS, this_machine
    from agent_runtime.work.boards.work_store.reasons import WorkRefused

    named = _remote_git(["config", "user.name"], repo)
    mailed = _remote_git(["config", "user.email"], repo)
    if all(done is not None and done.returncode == 0 and str(done.stdout).strip() for done in (named, mailed)):
        return ()
    try:
        machine = this_machine()
    except WorkRefused:
        machine = "local"
    return IDENTITY_PAIRS(machine)


def _unignored_secrets(repo: Path) -> bool:
    from agent_runtime.vocabulary import UNTRACKED_PATHS_Z

    listed = _remote_git(list(UNTRACKED_PATHS_Z), repo, timeout=PUSH_TIMEOUT_S)
    names = str(listed.stdout).split("\0") if listed is not None and listed.returncode == 0 else []
    return any(Path(name).name.startswith(".env") for name in names if name)


def _why(done: subprocess.CompletedProcess[str] | None, step: str) -> str:
    if done is None:
        return f"{step} did not finish"
    return (str(done.stderr or "").strip().splitlines() or [f"{step} failed"])[-1][:300]


def _set_up_git(repo: Path) -> None:
    """``git init -b main`` and a first commit of what the folder holds (RT-SLOT-PRESS-SETS-UP-GIT, owner
    2026-11-18: the press on a slot with no git sets the repository up itself).

    The folder's own ``.gitignore`` is honoured; ``.env*`` files are never staged (:data:`SECRET_PATHSPEC`), and
    when the folder has no ``.gitignore`` but holds such a file, one ignoring ``.env*`` is written and committed so
    the person's next ``git add -A`` does not take it either. An EMPTY folder gets an empty first commit: the
    repository then has a branch to push and to clone. A step that fails removes what the press made here (``.git``
    and the ``.gitignore`` it wrote) and refuses ``commit_failed``: the folder is offered again as it was.
    """

    from utils import rmtree_readonly

    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    wrote_ignore = False
    try:
        done = _remote_git(["init", "-q", "-b", INIT_BRANCH], repo)
        if done is None or done.returncode != 0:
            raise WorkRefused(Reason.COMMIT_FAILED, _why(done, "git init"))
        ignore = repo / ".gitignore"
        if not ignore.exists() and _unignored_secrets(repo):
            ignore.write_text(SECRET_GITIGNORE, encoding="utf-8", newline="\n")
            wrote_ignore = True
        # MUTATION: drop SECRET_PATHSPEC here and test_a_folder_with_no_git_never_commits_an_env_file reddens.
        added = _remote_git(["add", "-A", "--", ".", SECRET_PATHSPEC], repo, timeout=PUSH_TIMEOUT_S)
        if added is None or added.returncode != 0:
            raise WorkRefused(Reason.COMMIT_FAILED, _why(added, "git add"))
        identity = [arg for pair in _commit_identity(repo) for arg in ("-c", pair)]
        # MUTATION: drop ``--allow-empty`` and test_an_empty_folder_gets_an_empty_first_commit reddens.
        committed = _remote_git([*identity, "commit", "-q", "--allow-empty", "--no-verify", "-m", "Initial commit"],
                                repo, timeout=PUSH_TIMEOUT_S)
        if committed is None or committed.returncode != 0:
            raise WorkRefused(Reason.COMMIT_FAILED, _why(committed, "git commit"))
    except BaseException:
        # MUTATION: ``shutil.rmtree(..., ignore_errors=True)`` here and the ``commit_fails`` case reddens on Windows.
        rmtree_readonly(repo / ".git")
        if wrote_ignore:
            (repo / ".gitignore").unlink(missing_ok=True)
        raise


def _remote_url(repo: Path) -> str | None:
    """``origin``'s URL, else the first remote's (``git remote`` lists them sorted)."""

    listed = _remote_git(["remote"], repo)
    names = str(listed.stdout).split() if listed is not None and listed.returncode == 0 else []
    for name in (["origin"] if "origin" in names else []) + names[:1]:
        url = _remote_git(["remote", "get-url", name], repo)
        if url is not None and url.returncode == 0 and str(url.stdout).strip():
            return str(url.stdout).strip()
    return None


def checkout_remote_state(path: Path) -> dict[str, Any]:
    """What "Make this brain remote" would do for one Project checkout, read before any press
    (RT-SLOT-BRAIN-OFFER-NAMES-REPO-AND-BRANCH): ``capabilities.slot_brains.<ws>.<slot>``.

    ``remote`` (+ ``clone_url``) when the checkout already has one; else ``present`` with the press's own
    refusal as ``reason`` (``not_a_repo`` for a missing folder — a folder with no git is offered, its ``branch``
    the ``main`` the press would make /``worktree_dirty`` / ``invalid_request`` for a detached HEAD),
    or, the checks passed, ``needs_git_account`` / ``remote_offered`` + ``git_account``, with ``repo_name`` and
    ``branch``: the private repository the press would create and the one branch it would push. The same
    checks as :func:`make_checkout_remote`, in its order (one helper); no network beyond ``connected_github``.
    """

    from agent_runtime.work.boards.work_store.git_host_account import connected_github
    from agent_runtime.work.boards.work_store.brain_remote import REMOTE_OFFERED
    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    repo = Path(path)
    try:
        branch = _pressable_branch(repo)
    except WorkRefused as refused:
        if refused.reason is Reason.REMOTE_EXISTS:
            return {"state": "remote", "clone_url": _remote_url(repo)}
        return {"state": "present", "reason": refused.reason.value}
    offer = {"repo_name": checkout_repo_name(repo), "branch": branch}
    account = connected_github()
    if account is None:
        return {"state": "present", "reason": Reason.NEEDS_GIT_ACCOUNT.value, **offer}
    return {"state": "present", "reason": REMOTE_OFFERED, "git_account": account.login, **offer}


def make_checkout_remote(path: Path) -> dict[str, Any]:
    """Give a remote-less checkout a PRIVATE GitHub repository and push its CURRENT branch (RT-SLOT-BRAIN-MAKE-REMOTE).

    ``runtime.work.create_brain {slot, promote: true}``'s git half, on the person's ask only. Refused, before
    anything is created: ``not_a_repo`` (no such folder); ``remote_exists`` (any remote already);
    ``worktree_dirty`` (an existing repository's tracked changes); ``invalid`` (a detached HEAD: no branch to
    name); ``needs_git_account``. A folder with no git is then set up (:func:`_set_up_git`: ``git init -b main``
    and a first commit, ``.env*`` never in it; ``commit_failed``, undone, when that does not finish). Only the current branch
    is pushed (RULED 2026-11-12: the person's other branches may be private work in progress; the offer names
    the one it pushes).

    The branch is pushed to the new repository's URL BEFORE ``origin`` is added
    (MC-PROJECT-BRAIN-PRESS-LEAVES-AN-EMPTY-REPOSITORY, seen live 2026-11-14: ``origin`` was added first, the
    push of a ~1 GiB checkout ran out its 300 s, and the folder — now with a remote — was never offered again):
    a push that fails or runs past :data:`PUSH_TIMEOUT_S` leaves the checkout exactly as it was, so the offer
    stays, and refuses ``push_refused`` naming the repository it made. The next press finds that repository
    already there (``remote_exists``) and pushes into it when it is still PRIVATE and EMPTY
    (:func:`_reusable_repo`); any other existing repository of that name stays a ``remote_exists`` refusal.
    ``adopt_remote`` then adds ``origin`` and sets the upstream (the remote already holds the branch).
    """

    from agent_runtime.work.boards.work_store.git_host_account import (
        GitHostRefused,
        connected_github,
        create_private_repo,
    )
    from agent_runtime.workspaces import AdoptRefused, adopt_remote
    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    repo = Path(path)
    set_up = _has_no_git(repo)
    current = _pressable_branch(repo)
    account = connected_github()
    if account is None:
        raise WorkRefused(Reason.NEEDS_GIT_ACCOUNT, "no GitHub credential on this machine answers")
    if set_up:  # after every local refusal, before anything is made on the host
        _set_up_git(repo)
    name = checkout_repo_name(repo)
    reused = False
    try:
        url = create_private_repo(account, name)
    except GitHostRefused as refused:
        url = _reusable_repo(account, name, repo) if refused.reason is Reason.REMOTE_EXISTS else None
        if url is None:
            raise WorkRefused(refused.reason, refused.detail) from None
        reused = True
    # MUTATION: add ``origin`` here, before the push, and test_a_failed_push_leaves_the_folder_offered reddens.
    _push_first(repo, url, current, target=f"{account.login}/{name}", reused=reused)
    try:
        adopt_remote(repo, url, branch=current)
    except AdoptRefused as refused:
        raise WorkRefused(Reason.PUSH_REFUSED, refused.detail or refused.reason) from None
    return {"url": url, "repo_name": name, "branch": current, "git_account": account.login}


def _push_first(repo: Path, url: str, branch: str, *, target: str, reused: bool) -> None:
    """Push ``branch`` to ``url`` with no remote configured; refuse ``push_refused`` (logged) when it does not land.

    The refusal names what the press did to ``target``: ``made`` it, or, on a retry that found the empty private
    repository an earlier press made (``reused``), pushed into that existing one — it made nothing
    (RT-SLOT-PRESS-RETRY-SAYS-MADE-A-REPOSITORY-IT-REUSED, seen live 2026-11-14)."""

    from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

    pushed = _remote_git(["push", "-q", url, f"HEAD:refs/heads/{branch}"], repo, timeout=PUSH_TIMEOUT_S)
    if pushed is not None and pushed.returncode == 0:
        return
    why = (f"git did not finish within {PUSH_TIMEOUT_S} s" if pushed is None
           else (str(pushed.stderr or "").strip().splitlines() or ["git refused the push"])[-1][:300])
    # MUTATION: drop the ``reused`` arm (always "made") and test_a_retry_that_cannot_push_says_it_reused reddens.
    did = (f"could not push {branch} into the existing {target}" if reused
           else f"made {target} but could not push {branch}")
    logger.warning("brain remote: %s: %s", did, why)
    raise WorkRefused(Reason.PUSH_REFUSED, f"{did}: {why}")


def _reusable_repo(account: Any, name: str, repo: Path) -> str | None:
    """The clone URL of ``account``'s repository ``name`` when it is PRIVATE and holds no ref — the one an earlier
    press made and could not push into — else None."""

    from agent_runtime.work.boards.work_store.git_host_account import private_repo_url

    url = private_repo_url(account, name)
    if url is None:
        return None
    listed = _remote_git(["ls-remote", url], repo)
    if listed is None or listed.returncode != 0 or str(listed.stdout).strip():
        return None
    return url


@dataclass
class RemoteCheck:
    """The ticker's state: a round-robin cursor and the counts measured so far, keyed by checkout path."""

    per_tick: int = BRAINS_PER_TICK
    cursor: int = 0
    counts: dict[str, int | None] = field(default_factory=dict)
    _inflight: set[str] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def due(self) -> list[tuple[str, str]]:
        """``(path, kind)`` of every checkout holding a brain, once each (the most-owned kind wins); none where
        the installed profile switches the git program's runner off.

        The phone ships ``agent_runtime.vocabulary.git_cmd`` (pinned: kept code imports it) but switches it off and has
        no git program: its projects clone through dulwich (``realm_sync.git_backend``), so every check would
        fail (RT-FU-A-PHONE-NEVER-ASKS-THE-GIT-PROGRAM-TO-CHECK-A-PROJECT-BRAINS-REMOTE). The Work tick asks
        the same profile (``boards/serve_hooks.py::engine_hooks``)."""

        from agent_runtime.install_roots import runs_here

        # MUTATION: drop this check and test_brain_remote's phone case reddens (a git process per brain).
        if not runs_here("agent_runtime.vocabulary.git_cmd"):
            return []
        seen: dict[str, str] = {}
        for kind, entry in brains(read_brain_paths()):
            path = entry.get("path")
            if isinstance(path, str) and path and entry.get("brain_dir"):
                # One checkout bound as a workspace slot and hermes's own: never fast-forwarded (the user's wins).
                seen[path] = "slot" if "slot" in (kind, seen.get(path)) else kind
        return sorted(seen.items())

    def tick(self) -> dict[str, Any]:
        due = self.due()
        if not due:
            return {"checked": [], "written": False}
        start = self.cursor % len(due)
        batch = (due[start:] + due[:start])[: self.per_tick]
        self.cursor = start + len(batch)
        checked = []
        for path, kind in batch:
            with self._lock:
                if path in self._inflight:
                    continue
                self._inflight.add(path)
            try:
                self.counts[path] = check_brain(path, kind)
                checked.append(path)
            finally:
                with self._lock:
                    self._inflight.discard(path)
        here = dict(due)
        measured = {path: count for path, count in self.counts.items() if path in here}
        return {"checked": checked, "written": write_brain_paths(behind={**held_counts(), **measured})}


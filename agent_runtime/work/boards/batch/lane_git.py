"""Where a batch's lanes work and land, in git: worktrees beside the clone, merges, the push.

A lane of batch (task) ``T`` is its row ``R``'s branch ``q/<T>/<R>`` in ``<clone's parent>/.worktrees/<clone
name>-<T>-<R>``, cut from the tip of the slot's default branch when the row's turn starts. The landing works in
``…-<T>-land`` on ``land/<T>``, one per slot, and merges every lane branch ``--no-ff``. Every place is derived
from the task and row ids alone, so a serve that restarted finds the same worktree; a worktree is reused, never
removed. ``push_ff`` is the only write to a default branch: fast-forward from the landing worktree's HEAD, after
``check_ff`` proved the tip is its ancestor.

Every git call goes through ``git_cmd.run_git``; a failure is a ``WorkRefused`` with a typed reason.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.vocabulary import ORIGIN_PUSH_URL
from agent_runtime.work.boards.work_store.checked_out import advance
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = [
    "WORKTREES_DIR",
    "Clone",
    "LaneGit",
    "Site",
    "board_clone",
    "landing_branch",
    "landing_site",
    "lane_branch",
    "lane_site",
    "worktree_beside",
]

#: The parent beside every clone that holds lane worktrees (``Dispatching a lane.md`` § 3).
WORKTREES_DIR = ".worktrees"
_TAIL = 400


@dataclass(frozen=True)
class Clone:
    """A slot's checkout on this machine and the branch a landing pushes."""

    path: Path
    default_branch: str = "main"
    #: No remote: the tip is the local branch and the push is an ``update-ref``.
    local: bool = False

    @property
    def tip(self) -> str:
        return self.default_branch if self.local else f"origin/{self.default_branch}"


@dataclass(frozen=True)
class Site:
    """One lane's place: the worktree it works in, its branch, and the ref it was cut from."""

    slot: str
    clone: Clone
    worktree: Path
    branch: str
    base: str

    @property
    def scratch(self) -> Path:
        return self.worktree.with_name(self.worktree.name + "-scratch")


def lane_branch(batch_id: str, lane_id: str) -> str:
    return f"q/{batch_id}/{lane_id}"


def landing_branch(batch_id: str) -> str:
    return f"land/{batch_id}"


def worktree_beside(clone: Path, batch_id: str, lane_id: str) -> Path:
    """``<clone's parent>/.worktrees/<clone name>-<batch>-<lane>``: beside the clone, never inside it."""

    root = clone.resolve()
    return root.parent / WORKTREES_DIR / f"{root.name}-{batch_id}-{lane_id}".lower()


def board_clone(workspace_id: str, slot: str) -> Clone:
    """The slot's checkout on this machine, from the workspace's boards; ``slot_unbound`` when it has none."""

    from agent_runtime.work.boards.work_store import board as boards_store
    from agent_runtime.work.boards.work_store.left_board import let_go_if_left

    if slot == boards_store.DEFAULT_BRAIN_SLOT:
        let_go_if_left(workspace_id)
    found = next((b for b in boards_store.workspace_boards(workspace_id) if b.slot == slot), None)
    if found is None or found.checkout is None or not (found.checkout / ".git").exists():
        raise WorkRefused(Reason.SLOT_UNBOUND, slot)
    return Clone(found.checkout, found.default_branch, found.local)


def landing_site(clone: Clone, slot: str, batch_id: str) -> Site:
    return Site(slot, clone, worktree_beside(clone.path, batch_id, "land"), landing_branch(batch_id), clone.tip)


class LaneGit:
    """The git a lane's place needs, over one ``run`` (``git_cmd.run_git`` in production)."""

    def __init__(self, run: Callable[..., subprocess.CompletedProcess[str]] | None = None) -> None:
        if run is None:
            from agent_runtime.vocabulary import run_git as run
        self._run = run

    def _git(self, args: Sequence[str], repo: Path) -> subprocess.CompletedProcess[str]:
        return self._run(list(args), repo=repo, timeout=300)

    def _advance_git(self, args: Sequence[str], *, repo: Path,
                     config: Sequence[str] = ()) -> subprocess.CompletedProcess[str]:
        """``checked_out.advance``'s git: keyword ``repo`` and ``config`` pairs."""
        return self._run(list(args), repo=repo, config=list(config),
                         timeout=300)

    def _must(self, args: Sequence[str], reason: Reason, repo: Path) -> str:
        done = self._git(args, repo)
        if done.returncode != 0:
            raise WorkRefused(reason, f"git {args[0]}: {str(done.stderr or '').strip()[-_TAIL:]}")
        return str(done.stdout or "")

    def has_ref(self, repo: Path, ref: str) -> bool:
        return self._git(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], repo).returncode == 0

    def fetch(self, clone: Clone) -> None:
        if not clone.local:
            self._must(["fetch", "-q", "origin", clone.default_branch], Reason.FETCH_FAILED, clone.path)

    def ensure(self, site: Site) -> bool:
        """The site's worktree on its branch; True when this call cut it, False when it already stood."""

        self._git(["worktree", "prune"], site.clone.path)
        if (site.worktree / ".git").exists():
            return False
        if site.worktree.exists() and any(site.worktree.iterdir()):
            raise WorkRefused(Reason.WORKTREE_FAILED, f"{site.worktree} exists and is not a worktree")
        site.worktree.parent.mkdir(parents=True, exist_ok=True)
        if self.has_ref(site.clone.path, f"refs/heads/{site.branch}"):
            args = ["worktree", "add", "-q", str(site.worktree), site.branch]
        else:
            args = ["worktree", "add", "-q", "-b", site.branch, str(site.worktree), site.base]
        self._must(args, Reason.WORKTREE_FAILED, site.clone.path)
        site.scratch.mkdir(parents=True, exist_ok=True)
        return True

    def dirty(self, worktree: Path) -> bool:
        return bool(self._must(["status", "--porcelain"], Reason.WORKTREE_DIRTY, worktree).strip())

    def head(self, worktree: Path) -> str:
        return self._must(["rev-parse", "HEAD"], Reason.BRANCH_MISSING, worktree).strip()

    def merge(self, worktree: Path, branch: str) -> bool:
        """``merge --no-ff`` of ``branch``; a conflict is aborted and answered False (the lane resolves it)."""

        if self._git(["merge", "--no-ff", "--no-edit", "-q", branch], worktree).returncode == 0:
            return True
        self._git(["merge", "--abort"], worktree)
        return False

    def check_ff(self, site: Site) -> str:
        """The landing HEAD, once the tree is clean and the fetched tip is its ancestor; else a refusal."""

        self.fetch(site.clone)
        if self.dirty(site.worktree):
            raise WorkRefused(Reason.WORKTREE_DIRTY, str(site.worktree))
        head = self.head(site.worktree)
        if not self.is_ancestor(site.worktree, site.clone.tip, head):
            raise WorkRefused(Reason.PUSH_CONTENDED, f"{site.clone.tip} moved since {site.branch} merged; land again")
        return head

    def is_ancestor(self, repo: Path, ref: str, of: str) -> bool:
        return self._git(["merge-base", "--is-ancestor", ref, of], repo).returncode == 0

    def tip_of(self, repo: Path, ref: str) -> str | None:
        done = self._git(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], repo)
        return str(done.stdout or "").strip() or None if done.returncode == 0 else None

    def _refs(self, repo: Path, prefix: str, strip: int) -> list[str]:
        done = self._git(["for-each-ref", f"--format=%(refname:strip={strip})", f"refs/heads/{prefix}"], repo)
        return [line.strip() for line in str(done.stdout or "").splitlines() if line.strip()] if done.returncode == 0 else []

    def lanes(self, repo: Path, task_id: str) -> tuple[str, ...]:
        """The row ids with a lane branch ``q/<task>/<row>`` in ``repo``."""
        return tuple(self._refs(repo, f"q/{task_id}/", 4))

    def tasks(self, repo: Path) -> set[str]:
        """Every task with a lane branch in ``repo``: the batches it holds."""
        return {ref.split("/", 1)[0] for ref in self._refs(repo, "q/", 3)}

    def push_ff(self, site: Site, head: str) -> None:
        """``head`` onto the default branch, fast-forward only (never ``--force``); a QA namespace pushes to a
        local origin only (``namespace.qa_blocked_push_url``, RT-BATCH-QA-NAMESPACE-PUSH-FENCE)."""

        from agent_runtime.install_roots import qa_blocked_push_url

        target = f"refs/heads/{site.clone.default_branch}"
        if site.clone.local:
            # Through the worktree that has the branch checked out (the default brain's own checkout), never an
            # ``update-ref`` under it: that left its index and files at the old tip, and the next Work write
            # refused ``worktree_dirty`` (RT-WORK-DEFAULT-BRAIN-CHECKOUT-STALE-INDEX).
            old = self._must(["rev-parse", target], Reason.BRANCH_MISSING, site.clone.path).strip()
            if not advance(self._advance_git, site.clone.path, site.clone.default_branch, head, old):
                raise WorkRefused(Reason.PUSH_REFUSED, f"{target} moved during the landing; land again")
            return
        url = qa_blocked_push_url(
            lambda: str(self._git(list(ORIGIN_PUSH_URL), site.worktree).stdout or ""))
        if url is not None:  # no URL in the detail: a push URL can carry a credential
            raise WorkRefused(Reason.PUSH_REFUSED, "a QA namespace pushes to a local origin only")
        self._must(["push", "-q", "origin", f"{head}:{target}"], Reason.PUSH_REFUSED, site.worktree)


def lane_site(workspace_id: str, slot: str, branch: str) -> Path:
    """The lane worktree of ``branch`` (``q/<task>/<row>``) beside the slot's clone, cut from its tip when missing."""

    clone = board_clone(workspace_id, slot)
    _, task_id, row_id = branch.split("/", 2)
    site = Site(slot, clone, worktree_beside(clone.path, task_id, row_id), branch, clone.tip)
    LaneGit().ensure(site)
    return site.worktree

"""A local board's branch moves through the worktree that has it checked out, never under it.

``RT-CREATE-BRAIN-MOVES-CHECKED-OUT-BRANCH`` (found live 2026-11-06): a local slot's write committed in
hermes's worktree and then ran ``update-ref refs/heads/main`` while the user's own checkout had ``main``
checked out. The ref moved; that checkout's index and files did not, so its ``git status`` showed the new
brain as staged deletions. git's porcelain never moves a branch another worktree holds (``branch -f``
refuses "used by worktree"); ``update-ref`` is plumbing and does.

:func:`advance` is the one door a local write uses to move its branch:

- held by NO worktree (a bare-like default) → the compare-and-swap ``update-ref`` as before;
- checked out in a worktree → ``merge --ff-only`` IN that worktree, so its HEAD, index and files move
  together; git's two-way merge keeps every unrelated local change (staged, unstaged, untracked) and
  refuses when one is in the way, which is refused ``worktree_dirty`` naming the checkout;
- being rebased in a worktree (HEAD detached, the branch named by ``rebase-*/head-name``) → refused
  ``worktree_dirty``: moving it would break the user's rebase.

A checkout that already DRIFTED — its HEAD moved by an older ``update-ref`` while its index and files stayed
at an earlier tip of the branch (RT-WORK-DEFAULT-BRAIN-HEAL-STALE-CHECKOUT; the source was batch
``LaneGit.push_ff`` before RT-WORK-DEFAULT-BRAIN-CHECKOUT-STALE-INDEX) — is healed first by :func:`heal_drift`
when the drift is provably git's and not the user's: the index tree is the tree of an ancestor of HEAD and the
files match the index; the two-tree ``read-tree -m -u`` from that ancestor to HEAD then moves both, refusing
(nothing moved) when an untracked file is in the way. Anything else is left for the ``--ff-only`` to judge.

The compare-and-swap holds on the checkout arm too: the holder's HEAD must still be ``expected`` (else
``False`` and the writer replays), and ``--ff-only`` can never drop a commit.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from agent_runtime.vocabulary import VERIFY_HEAD
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = ["advance", "branch_kept_here", "heal_drift", "holder_of"]

Git = Callable[..., subprocess.CompletedProcess[str]]
_REBASE_HEADS = ("rebase-merge/head-name", "rebase-apply/head-name")
#: How far back an index may lag HEAD and still be healed as drift.
DRIFT_DEPTH = 500
#: The fast-forward runs no hook of the user's repository (``post-merge`` would fire on it).
_NO_HOOKS = (f"core.hooksPath={os.devnull}",)


def _tail(text: str | None) -> str:
    return " ".join(str(text or "").split())[-200:]


def holder_of(git: Git, repo: Path, ref: str) -> tuple[Path, bool] | None:
    """``(worktree, rebasing)`` of the worktree of ``repo``'s clone holding ``ref``, or None.

    ``rebasing`` is True when that worktree is mid-rebase of ``ref`` (its HEAD is detached then).
    """

    from agent_runtime.workspaces import porcelain_blocks

    done = git(["worktree", "list", "--porcelain"], repo=repo)
    if done.returncode != 0:
        raise WorkRefused(Reason.WORKTREE_FAILED, f"git worktree list: {_tail(done.stderr)}")
    for fields in porcelain_blocks(str(done.stdout or "")):
        if "bare" in fields:
            continue
        where = Path(fields["worktree"])
        if fields.get("branch") == ref:
            return where, False
        if "detached" in fields and _rebasing(git, where) == ref:
            return where, True
    return None


def _rebasing(git: Git, worktree: Path) -> str | None:
    for name in _REBASE_HEADS:
        done = git(["rev-parse", "--path-format=absolute", "--git-path", name], repo=worktree)
        path = Path(str(done.stdout or "").strip()) if done.returncode == 0 else None
        if path is not None and path.is_file():
            return path.read_text(encoding="utf-8", errors="replace").strip()
    return None


def _out(git: Git, args: list[str], checkout: Path) -> str | None:
    done = git(args, repo=checkout)
    return str(done.stdout or "").strip() if done.returncode == 0 else None


def heal_drift(git: Git, checkout: Path) -> bool:
    """Move ``checkout``'s index and files to its HEAD when they sit at an earlier tip of it and hold no change
    of the user's; True when it healed. A staged change of the user's makes an index tree no ancestor has, an
    unstaged one fails ``diff --quiet``: either leaves the checkout untouched (False)."""

    index, head = _out(git, ["write-tree"], checkout), _out(git, ["rev-parse", "HEAD^{tree}"], checkout)
    if index is None or head is None or index == head:
        return False
    if git(["diff", "--quiet"], repo=checkout).returncode != 0:
        return False
    listed = _out(git, ["log", f"-n{DRIFT_DEPTH}", "--format=%H %T", "HEAD"], checkout) or ""
    base = next((commit for commit, tree in (line.split() for line in listed.splitlines() if " " in line)
                 if tree == index), None)
    if base is None:
        return False
    moved = git(["read-tree", "-m", "-u", base, "HEAD"], repo=checkout)
    if moved.returncode != 0:
        raise WorkRefused(Reason.WORKTREE_DIRTY,
                          f"{checkout} drifted from HEAD and cannot be healed: {_tail(moved.stderr)}")
    return True


def advance(git: Git, repo: Path, branch: str, commit: str, expected: str) -> bool:
    """Move ``refs/heads/<branch>`` of ``repo``'s clone from ``expected`` to ``commit`` (a child of it).

    True when ``commit`` is the branch's tip now; False when the branch moved meanwhile (the caller
    replays); :class:`WorkRefused` ``worktree_dirty`` when the checkout holding it cannot fast-forward.
    """

    ref = f"refs/heads/{branch}"
    held = holder_of(git, repo, ref)
    if held is None:
        return git(["update-ref", ref, commit, expected], repo=repo).returncode == 0
    checkout, rebasing = held
    if rebasing:
        raise WorkRefused(Reason.WORKTREE_DIRTY, f"{branch} is being rebased in {checkout}")
    head = git(list(VERIFY_HEAD), repo=checkout)
    if head.returncode != 0 or str(head.stdout).strip() != expected:
        return False
    heal_drift(git, checkout)
    merged = git(["merge", "--ff-only", "-q", commit], repo=checkout, config=_NO_HOOKS)
    if merged.returncode == 0:
        return True
    now = git(list(VERIFY_HEAD), repo=checkout)
    if now.returncode == 0 and str(now.stdout).strip() != expected:
        return False
    raise WorkRefused(Reason.WORKTREE_DIRTY,
                      f"{checkout} has {branch} checked out and cannot fast-forward: {_tail(merged.stderr)}")


def branch_kept_here(git: Git, repo: Path, branch: str) -> tuple[str, bool]:
    """The local branch a board goes on with once its remote is taken away: ``branch``, moved to the last tip of
    ``origin`` this clone has seen, since a connected board's writes go there and never move it. A checkout that
    cannot follow (unsent commits on it, a change in the way) stays as it is, and the board gets a branch beside it.
    False beside the name when that tip cannot be read or kept: the board may then list less than it did."""

    seen, here = (_out(git, ["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], repo)
                  for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"))
    if seen is None:
        return branch, False
    if here and git(["merge-base", "--is-ancestor", seen, here], repo=repo).returncode == 0:
        return branch, True
    if here and git(["merge-base", "--is-ancestor", here, seen], repo=repo).returncode == 0:
        try:
            if advance(git, repo, branch, seen, here):
                return branch, True
        except WorkRefused:
            pass
    # MUTATION: answer ``branch`` here and test_a_let_go_board_lists_what_it_listed's unsent one loses the shared.
    beside = f"board-{seen[:12]}"
    if git(["update-ref", f"refs/heads/{beside}", seen], repo=repo).returncode:
        return branch, False
    return beside, True

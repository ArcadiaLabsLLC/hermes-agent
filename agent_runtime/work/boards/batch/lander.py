"""``GitLander`` — ``runtime.batch.approve``'s push (dispatcher plan §3.2 ``LANDED``, §3.3).

The landing lane merged the batch into ``land/<batch>`` per slot and its gate came back green; the
operator approves; this pushes each landing worktree's HEAD onto its repo's default branch,
FAST-FORWARD only. Every slot is checked first (clean tree, the fetched tip an ancestor of HEAD), so a
refusal pushes nothing; a tip that moved since the merge refuses ``push_contended`` (land again) unless every
commit it gained is the dispatcher's own batch bookkeeping, which is merged onto the gated HEAD and pushed with
it (RT-WORK-APPROVE-REFUSED-BY-OWN-BOOKKEEPING), and a HEAD
no green gate receipt names refuses ``gate_not_green`` (RT-BATCH-GATE-RECEIPT: a commit after the gate). The
caller (``BatchDispatcher.approve``) holds ``locks.batch_landing_lock`` around it (``one_landing``): one landing per
machine. ``Lander`` is the push a dispatcher is built with; ``UnbuiltLander`` refuses ``not_built``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Protocol

from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.batch.gate import require_green
from agent_runtime.work.boards.batch.lane_git import Clone, LaneGit, board_clone, landing_site, slots_of
from agent_runtime.work.boards.batch.machine import Batch

__layer__ = "lanes"
__all__ = ["GitLander", "Lander", "UnbuiltLander", "one_landing"]


class Lander(Protocol):
    def push(self, batch: Batch) -> str:
        """Push the landing lane's branch to ``main`` fast-forward; the landing SHA."""


class UnbuiltLander:
    """A dispatcher built without a lander cannot push: ``approve`` refuses ``not_built`` (the serve's has one)."""

    def push(self, batch: Batch) -> str:
        raise WorkRefused(Reason.NOT_BUILT, "this dispatcher has no lander bound")


@contextmanager
def one_landing(batch_id: str) -> Iterator[None]:
    """``locks.batch_landing_lock`` as a typed refusal: another landing holds this machine."""

    from agent_runtime.vocabulary import HarnessLockUnavailable
    from agent_runtime.store import batch_landing_lock

    try:
        with batch_landing_lock():
            yield
    except HarnessLockUnavailable as busy:
        raise WorkRefused(Reason.LANDING_IN_PROGRESS, f"{batch_id}: another landing holds this machine") from busy


class GitLander:
    def __init__(self, *, clone_of: Callable[[str, str], Clone] = board_clone, git: LaneGit | None = None) -> None:
        self._clone_of = clone_of
        self._git = git or LaneGit()

    def push(self, batch: Batch) -> str:
        """Push every slot's landing HEAD fast-forward; the landing SHA (``slot=sha`` pairs for several slots)."""

        sites = [landing_site(self._clone_of(batch.workspace_id, slot), slot, batch.id) for slot in slots_of(batch)]
        missing = [site.slot for site in sites if not (site.worktree / ".git").exists()]
        if not sites or missing:
            raise WorkRefused(Reason.WORKTREE_FAILED, f"{batch.id}: no landing worktree for {missing or 'any slot'}")
        heads = [(site, self._git.check_ff(site)) for site in sites]
        require_green(batch.gate_receipts, [site.slot for site in sites], {site.slot: head for site, head in heads})
        pushes = [(site, self._git.catch_up(site, head)) for site, head in heads]
        for site, head in pushes:
            self._git.push_ff(site, head)
        return pushes[0][1] if len(pushes) == 1 else " ".join(f"{site.slot}={head}" for site, head in pushes)

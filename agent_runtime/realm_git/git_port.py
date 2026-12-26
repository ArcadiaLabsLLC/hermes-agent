"""The named git steps realm sync asks for: one contract, answered by a backend per call.

Realm sync used to build git argv and parse git's text at every call site. Every
call site now asks this port for a named step and gets a typed answer, so a second
git (the pure-Python one a phone carries,
``docs/agent-runtime-harness/01-system-architecture.md`` § Which git runs a sync) can
answer the same steps without re-rendering git's porcelain, log or stderr text.

This module owns the verb CONTRACT and nothing else: which backend answers is
``git_plumbing.sync_git_backend()`` alone, and each backend is its own module
(``git_binary`` runs today's git program). A verb that fails raises the
``RealmSyncError`` the sync verbs already carry (``sync_remote_unreachable``,
``sync_auth_failed``) with ``safe_details`` free of any credential.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import time

from collections.abc import Mapping, Sequence
from pathlib import Path
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential
    from agent_runtime.realm_git.path_diff import PathDiff

__layer__ = "stores"
__all__ = [
    "ChangedPath",
    "FetchOutcome",
    "LogEntry",
    "MergeOutcome",
    "PushOutcome",
    "PushReport",
    "RepoState",
    "SyncGit",
]


@dataclass(frozen=True, slots=True)
class RepoState:
    """Where the clone stands against its upstream (or, with none, against every remote)."""

    ahead: int
    behind: int
    conflicts: tuple[str, ...]
    dirty: bool

    def as_dict(self) -> dict[str, Any]:
        """The shape the sync envelopes and the sidecar have always carried."""

        return {"ahead": self.ahead, "behind": self.behind, "conflicts": list(self.conflicts), "dirty": self.dirty}


@dataclass(frozen=True, slots=True)
class ChangedPath:
    """One path the working tree or index holds differently from ``HEAD``."""

    path: str
    untracked: bool


class PushOutcome(Enum):
    PUSHED = "pushed"
    #: The remote moved past us (another member published first): pull, then publish again.
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class PushReport:
    outcome: PushOutcome
    #: For ``REJECTED``: what the refusal may show (scrubbed), as a failed step's ``safe_details``.
    safe_details: Mapping[str, Any] = field(default_factory=dict)


class FetchOutcome(Enum):
    FETCHED = "fetched"
    #: The remote has no such branch yet (an empty repository).
    EMPTY_REMOTE = "empty_remote"


@dataclass(frozen=True, slots=True)
class MergeOutcome:
    """A merge that ran: empty ``conflicts`` means it committed.

    ``dropped``: the repository paths where one side deleted a file the other edited and the favoured
    side's tree won (TASK-REALM-DELETE-MEETS-AN-EDIT) — for a pull, each a local change the team's copy
    replaced. Sorted."""

    conflicts: tuple[str, ...] = ()
    dropped: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LogEntry:
    sha: str
    at: str  # ISO 8601, the author date
    author: str
    paths: tuple[str, ...]  # repository-relative paths the commit changed


class SyncGit(Protocol):
    """The steps realm sync takes on ONE repository (``repo``), whichever git answers them."""

    # -- the repository and its remotes ------------------------------------------------------
    def init(self) -> None: ...
    def is_repo(self) -> bool: ...
    def clone(self, url: str, auth: RealmSyncCredential | None) -> None:
        """Make ``repo`` a clone of ``url`` (``repo`` does not exist yet)."""
    def remote_url(self, name: str) -> str | None: ...
    def remotes(self) -> tuple[str, ...]: ...
    def remote_add(self, name: str, url: str) -> None: ...
    def remote_remove(self, name: str, *, missing_ok: bool = False) -> None:
        """Drop the remote AND its tracking refs (a stale one would read as the next remote's tip)."""
    def has_remote_refs(self) -> bool: ...

    # -- branches and refs -------------------------------------------------------------------
    def current_branch(self) -> str | None: ...
    def rename_branch(self, branch: str) -> None:
        """Name the checked-out branch ``branch`` (moving it, or only HEAD while it has no commit)."""
    def resolve(self, ref: str) -> str | None:
        """The commit ``ref`` names, or ``None`` when it names none."""
    def upstream(self) -> str | None:
        """The branch's upstream as ``<remote>/<branch>``, or ``None``."""
    def set_upstream(self, branch: str) -> None:
        """Track ``origin/<branch>``; never carries a credential into the config."""
    def is_ancestor(self, ancestor: str, descendant: str) -> bool: ...
    def merge_base(self, a: str, b: str) -> str | None: ...
    def tree_paths(self, ref: str) -> frozenset[str]:
        """Every file path ``ref``'s tree holds (empty when ``ref`` names none)."""
    def read_tree_at(self, sha: str, rel: str, dest: Path) -> Path | None:
        """Write commit ``sha``'s ``rel`` subtree under ``dest`` and return where it is; ``None`` when ``sha``
        carries no ``rel``. No ref moves."""
    def changed_between(self, old: str, new: str, subtree: str) -> tuple[str, ...]:
        """The file paths under ``subtree`` that commit ``new``'s tree holds differently from ``old``'s: added,
        changed and deleted, renames as a delete and an add. Sorted; empty when either names no commit."""

    def unsent(self) -> tuple[str, ...]:
        """The commits the next push would send: ``HEAD``'s that the upstream (with none, any remote ref) lacks. Empty
        when there is no remote."""

    # -- the working tree and the index ------------------------------------------------------
    def is_tracked(self, path: str) -> bool: ...
    def state(self) -> RepoState: ...
    def changed(self, paths: Sequence[str] = (), *, untracked_all: bool = False) -> tuple[ChangedPath, ...]: ...
    def diff(self, paths: Sequence[str]) -> tuple[PathDiff, ...]:
        """Each of ``paths`` (repository-relative files) as its ``HEAD`` blob against the working tree's file.

        PATH-SCOPED: only the named paths are read, never the whole tree (``path_diff``). A path neither
        ``HEAD`` nor the working tree holds as a file is left out. Both backends render through
        ``path_diff.path_diff``, so they answer byte for byte the same."""
    def add(self, paths: Sequence[str], *, all_under: bool = False) -> None:
        """Stage ``paths``; ``all_under`` also stages the deletions under them (git's ``add -A``)."""
    def move(self, old: str, new: str) -> None: ...
    def commit(self, message: str, trailers: Sequence[str] = (), *, paths: Sequence[str] = ()) -> None:
        """Commit the index (only ``paths``, when given) as ``SYNC_IDENTITY``; each trailer is its own paragraph."""
    def reset_hard(self, ref: str) -> None: ...
    def uncommit(self, ref: str | None) -> None:
        """The branch goes back to ``ref`` (None: to before its first commit); the index and the files stay as they are (``git reset --soft``)."""

    # -- the network -------------------------------------------------------------------------
    def fetch(self, auth: RealmSyncCredential | None, *, branch: str | None = None) -> FetchOutcome:
        """Fetch every remote ref, or only ``origin/<branch>`` (``EMPTY_REMOTE`` when it has none)."""
    def fast_forward(self, tip: str) -> None:
        """Move the branch and its files to ``tip``, which is fetched already; refused where git would write over a file."""
    def merge_theirs(self, tip: str) -> MergeOutcome:
        """Merge ``tip``, which is fetched already; where both sides changed the same lines, or one side deleted a file the
        other edited, the remote wins (``MergeOutcome.dropped`` names the latter)."""
    def merge_unrelated_ours(self, tip: str) -> None:
        """Merge an unrelated history (adopt only merges path-disjoint trees); ours wins an overlap."""
    def push(self, auth: RealmSyncCredential | None, *, set_upstream: bool, branch: str | None = None) -> PushReport:
        """Push the branch (``set_upstream``: to ``origin`` and track it; ``branch``: as ``origin/<branch>``, tracked)."""

    # -- history -----------------------------------------------------------------------------
    def log(self, refs: Sequence[str], subtree: str, limit: int) -> list[LogEntry]:
        """Commits reachable from ``refs`` that touch ``subtree``, at most ``limit``, in git's default walk order.

        The one order both backends answer (review w1118a.81, RT-PHONE-GIT-HISTORY-OPENS-WITHOUT-READING-THE-WHOLE-HISTORY):
        one queue fed by ``refs`` (less each ref another of them reaches, ``git merge-base --independent``, so
        a ref's own ancestor never jumps the queue when the two were made in one second), the newest commit time
        listed next, a commit's parents queued when it is
        listed; a tie keeps queue order. So it is newest first while clocks agree, and it is lazy: nothing behind
        the ``limit``-th entry is read. Under clock skew a parent can come before a child; ``--date-order``'s promise that it never does needs the whole history first, which a
        phone cannot afford. A commit a shallow clone's ``.git/shallow`` names is a root."""
    def newest(self, ref: str, subtree: str) -> str | None: ...


_history_deadline = ContextVar("realm_history_deadline", default=None)


@contextmanager
def history_budget():
    token = _history_deadline.set(time.monotonic() + 15)
    try:
        yield
    finally:
        _history_deadline.reset(token)


def remaining_history_time():
    deadline = _history_deadline.get()
    if deadline is None:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("History read deadline")
    return remaining

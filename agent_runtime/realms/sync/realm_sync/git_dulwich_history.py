"""The phone git's history: git's default ``log`` walk over a subtree, lazily, and the newest version of one."""

from __future__ import annotations

import heapq
import itertools
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta, timezone

from dulwich.diff_tree import tree_changes
from dulwich.graph import can_fast_forward
from dulwich.object_store import tree_lookup_path
from dulwich.objects import Commit
from dulwich.repo import Repo

from agent_runtime.realms.sync.realm_sync.git_dulwich_local import DulwichLocalSteps
from agent_runtime.realms.sync.realm_sync.git_dulwich_words import b, s
from agent_runtime.realms.sync.realm_sync.git_dulwich_worktree import within_paths
from agent_runtime.realms.sync.realm_sync.git_port import LogEntry
from agent_runtime.realms.sync.realm_sync.models import RealmSyncError
from .git_port import remaining_history_time

__layer__ = "stores"
__all__ = ["DulwichHistorySteps"]


class DulwichHistorySteps(DulwichLocalSteps):
    """``git_port.SyncGit``'s history steps over dulwich."""

    def log(self, refs: Sequence[str], subtree: str, limit: int) -> list[LogEntry]:
        """``git log -n<limit> --name-only <refs> -- <subtree>``: git's default walk (``git_port.SyncGit.log``),
        a commit listed when it changed the subtree, a merge only when it differs there from every parent and
        then with no names, as git lists one. Lazy: it reads only the commits it walks past before ``limit``,
        and a commit ``.git/shallow`` names is a root, as git treats one."""

        with self._open() as repo:
            include = list(dict.fromkeys(sha for sha in (self._resolve(repo, ref) for ref in refs) if sha is not None))
            # git_port.SyncGit.log: a start another start reaches is dropped (``merge-base --independent``).
            # MUTATION: keep every start and test_history_lists_local_and_upstream_versions_with_their_items (one
            # second's publish ahead upstream) reddens on this backend.
            include = [sha for sha in include
                       if not any(other != sha and can_fast_forward(repo, sha, other) for other in include)]
            prefix = subtree.rstrip("/")
            entries: list[LogEntry] = []
            for commit, parents in _newest_first(repo, include):
                remaining_history_time()
                if len(parents) > 1:
                    mine = _subtree_id(repo, commit.tree, prefix)
                    if any(_subtree_id(repo, parent.tree, prefix) == mine for parent in parents):
                        continue
                    paths: tuple[str, ...] = ()
                else:
                    before = parents[0].tree if parents else None
                    if prefix and before is not None and _subtree_id(repo, before, prefix) == _subtree_id(
                            repo, commit.tree, prefix):
                        continue  # the subtree is the same object on both sides: nothing under it changed
                    paths = _history_paths(repo, before, commit.tree, prefix)
                    if not paths:
                        continue
                entries.append(LogEntry(sha=s(commit.id), at=_iso(commit.author_time, commit.author_timezone),
                                        author=s(commit.author).split(" <", 1)[0], paths=paths))
                if len(entries) >= limit:
                    break
            return entries

    def newest(self, ref: str, subtree: str) -> str | None:
        found = self.log([ref], subtree, 1)
        return found[0].sha if found else None


def _newest_first(repo: Repo, include: Sequence[bytes]) -> Iterator[tuple[Commit, list[Commit]]]:
    """git's default ``log`` walk, lazily: newest commit time first from one queue fed by ``include`` (each commit
    once), a commit's parents read only when it is listed. A tie keeps the order the walk queued them in, and
    under clock skew a parent may come before a child, as in git. Parents come from ``repo.get_parents``, which
    answers none for a commit ``.git/shallow`` names, so a shallow clone's boundary is a root.

    Yields each commit with its parents."""

    # MUTATION: collect every reachable commit (repo[sha] for each parent) before the first yield again and
    # test_log_reads_no_further_back_than_its_limit and test_a_shallow_clone_lists_its_history redden on this
    # backend (RT-PHONE-GIT-HISTORY-OPENS-WITHOUT-READING-THE-WHOLE-HISTORY).
    queue: list[tuple[int, int, bytes]] = []
    queued: dict[bytes, Commit] = {}
    order = itertools.count()

    def enqueue(sha: bytes) -> Commit:
        if sha not in queued:
            queued[sha] = repo[sha]
            heapq.heappush(queue, (-queued[sha].commit_time, next(order), sha))
        return queued[sha]

    for sha in include:
        enqueue(sha)
    while queue:
        _when, _index, sha = heapq.heappop(queue)
        commit = queued[sha]
        yield commit, [enqueue(parent) for parent in repo.get_parents(sha, commit)]


def _subtree_id(repo: Repo, tree: bytes, prefix: str) -> bytes | None:
    try:
        return tree_lookup_path(repo.object_store.__getitem__, tree, b(prefix))[1]
    except KeyError:
        return None


def _iso(stamp: int, offset: int) -> str:
    return datetime.fromtimestamp(stamp, timezone(timedelta(seconds=offset))).isoformat()


def _history_paths(repo, before, after, prefix):
    names = set()
    for change in tree_changes(repo.object_store, before, after):
        remaining_history_time()
        for side in (change.new, change.old):
            if side is not None and side.path and within_paths(s(side.path), [prefix]):
                names.add(s(side.path))
                if len(names) > 50000:
                    raise RealmSyncError("history_unavailable", "Too many paths in a version.")
    return tuple(sorted(names))

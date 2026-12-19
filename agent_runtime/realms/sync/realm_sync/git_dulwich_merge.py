"""The phone git's merges and checkouts: a three-way merge favouring one side, and moving the working tree to a commit."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from dulwich.diff_tree import tree_changes
from dulwich.errors import WorkingTreeModifiedError
from dulwich.graph import find_merge_base
from dulwich.index import ConflictedIndexEntry, IndexEntry, update_working_tree
from dulwich.repo import Repo

from agent_runtime.realms.sync.realm_sync.git_dulwich_local import DulwichLocalSteps
from agent_runtime.realms.sync.realm_sync.git_dulwich_words import failure, s
from agent_runtime.realms.sync.realm_sync.git_port import MergeOutcome
from agent_runtime.realms.sync.realm_sync.merge_theirs import Favour, FavouringMerger

__layer__ = "stores"
__all__ = ["DulwichMergeSteps"]


class DulwichMergeSteps(DulwichLocalSteps):
    """``git_port.SyncGit``'s merge steps over dulwich, and the checkout a pull or merge moves with."""

    def _update_checkout(self, repo: Repo, old_tree: bytes | None, new_tree: bytes, step: Sequence[str]) -> None:
        """Compare files as Git stages them, including the realm's text=auto eol=lf pin."""
        _refuse_untracked_overwrite(repo, self.repo, old_tree, new_tree, step)
        try:
            # The existing checkout determines whether local changes would be lost.
            update_working_tree(repo, old_tree, new_tree,
                                change_iterator=tree_changes(repo.object_store, old_tree, new_tree),
                                blob_normalizer=repo.get_blob_normalizer(tree=old_tree),
                                allow_overwrite_modified=False)
        except (OSError, ValueError, WorkingTreeModifiedError) as exc:
            raise failure(step, f"error: Your local changes would be overwritten: {exc}") from exc

    def _move_to(self, repo: Repo, head: bytes | None, theirs: bytes, branch: bytes | None, step: Sequence[str]) -> None:
        """Check ``theirs`` out over ``head`` (never over a modified file) and move the branch to it."""

        old_tree = repo[head].tree if head is not None else None
        new_tree = repo[theirs].tree
        self._update_checkout(repo, old_tree, new_tree, step)
        if branch is None:
            repo.refs[b"HEAD"] = theirs
        elif not repo.refs.set_if_equals(branch, head, theirs):
            raise failure(step, "fatal: cannot lock ref: the branch moved during the pull")

    def merge_unrelated_ours(self, tip: str) -> None:
        step = ["merge", "-q", "--allow-unrelated-histories", "--no-edit", "-X", "ours", tip]
        with self._open() as repo:
            head, theirs, branch = self._resolve(repo, "HEAD"), self._resolve(repo, tip), self._head_ref(repo)
            if head is None or theirs is None:
                raise failure(step, f"merge: {tip} - not something we can merge")
            outcome = self._merge(repo, head, theirs, branch, Favour.OURS, f"Merge remote-tracking branch '{tip}'\n", step)
            if outcome.conflicts:
                raise failure(step, "Automatic merge failed; fix conflicts and then commit the result.")

    def _merge(self, repo: Repo, head: bytes, theirs: bytes, branch: bytes | None, favour: Favour, message: str,
               step: Sequence[str]) -> MergeOutcome:
        """Three-way merge ``theirs`` into ``head`` (``merge_theirs``): commit it, or leave its conflicts staged."""

        bases = find_merge_base(repo, [head, theirs])
        base_tree = repo[repo[bases[0]].tree] if bases else None
        merger = FavouringMerger(repo.object_store, favour)
        merged, conflicts = merger.merge_trees(base_tree, repo[repo[head].tree], repo[repo[theirs].tree])
        repo.object_store.add_object(merged)
        head_tree = repo[head].tree
        self._update_checkout(repo, head_tree, merged.id, step)
        dropped = tuple(sorted(s(path) for path in merger.dropped))
        if conflicts:
            index = repo.open_index()
            for path, info in merger.conflict_info.items():
                index[path] = ConflictedIndexEntry(ancestor=_stage(*info.ancestor), this=_stage(*info.ours),
                                                   other=_stage(*info.theirs))
            index.write()
            return MergeOutcome(conflicts=tuple(sorted(s(path) for path in conflicts)), dropped=dropped)
        self._write_commit(repo, merged.id, [head, theirs], message)
        return MergeOutcome(dropped=dropped)


def _stage(mode: int | None, sha: bytes | None) -> IndexEntry | None:
    """One side of a conflicted path, as an index stage entry."""

    if mode is None or sha is None:
        return None
    return IndexEntry(ctime=(0, 0), mtime=(0, 0), dev=0, ino=0, mode=mode, uid=0, gid=0, size=0, sha=sha)


def _refuse_untracked_overwrite(repo: Repo, root: Path, old_tree: bytes | None, new_tree: bytes,
                               step: Sequence[str]) -> None:
    """git never writes an incoming file over one the member has and never added; neither does this."""

    index = repo.open_index()
    clobbered = sorted(s(change.new.path) for change in tree_changes(repo.object_store, old_tree, new_tree)
                       if change.new is not None and change.new.path is not None and (change.old is None or change.old.path is None)
                       and change.new.path not in index and (root / s(change.new.path)).exists())
    if clobbered:
        raise failure(step, "error: The following untracked working tree files would be overwritten by merge:\n\t"
                       + "\n\t".join(clobbered) + "\nPlease move or remove them before you merge.\nAborting")

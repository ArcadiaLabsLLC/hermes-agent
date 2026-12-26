"""The phone git's local steps: the repository, its remotes, branches and refs, the working tree, the index and the commit."""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from pathlib import Path

from dulwich import porcelain
from dulwich.diff_tree import tree_changes
from dulwich.errors import NotGitRepository
from dulwich.graph import can_fast_forward, find_merge_base
from dulwich.index import ConflictedIndexEntry, commit_tree
from dulwich.object_store import tree_lookup_path
from dulwich.objects import Commit, Tree
from dulwich.objectspec import parse_commit
from dulwich.repo import Repo

from agent_runtime.realm_git.git_dulwich_words import HEADS, REMOTES, b, failure, get, identity, s
from agent_runtime.realm_git.git_dulwich_worktree import (
    a_link_git_wrote_as_it_is,
    fold_untracked_folders,
    reset_worktree,
    status_path,
    within_paths,
)
from agent_runtime.realm_git.git_port import ChangedPath, RepoState
from agent_runtime.realm_git.path_diff import PathDiff, path_diff, working_bytes

__layer__ = "stores"
__all__ = ["DulwichLocalSteps"]


class DulwichLocalSteps:
    """``git_port.SyncGit``'s local steps over dulwich, for the clone at ``repo``."""

    def __init__(self, repo: Path) -> None:
        self.repo = Path(repo)

    def _open(self) -> Repo:
        try:
            return Repo(str(self.repo))
        except (NotGitRepository, FileNotFoundError, NotADirectoryError) as exc:
            raise failure(["rev-parse", "--git-dir"], f"not a git repository: {self.repo.name}") from exc

    # -- the repository and its remotes ------------------------------------------------------
    def init(self) -> None:
        self.repo.mkdir(parents=True, exist_ok=True)
        Repo.init(str(self.repo)).close()

    def is_repo(self) -> bool:
        try:
            Repo(str(self.repo)).close()
        except (NotGitRepository, FileNotFoundError, NotADirectoryError):
            return False
        return True

    def remote_url(self, name: str) -> str | None:
        with self._open() as repo:
            try:
                return s(repo.get_config().get((b"remote", b(name)), b"url"))
            except KeyError:
                return None

    def remotes(self) -> tuple[str, ...]:
        with self._open() as repo:
            return tuple(s(section[1]) for section in repo.get_config().sections()
                         if len(section) == 2 and section[0] == b"remote")

    def remote_add(self, name: str, url: str) -> None:
        with self._open() as repo:
            config = repo.get_config()
            if config.has_section((b"remote", b(name))):
                raise failure(["remote", "add", name, url], f"error: remote {name} already exists.")
            config.set((b"remote", b(name)), b"url", b(url))
            config.set((b"remote", b(name)), b"fetch", b(f"+refs/heads/*:refs/remotes/{name}/*"))
            config.write_to_path()

    def remote_remove(self, name: str, *, missing_ok: bool = False) -> None:
        with self._open() as repo:
            config = repo.get_config()
            section = (b"remote", b(name))
            if not config.has_section(section):
                if missing_ok:
                    return
                raise failure(["remote", "remove", name], f"error: No such remote: '{name}'")
            del config[section]
            # git also forgets every branch's upstream on that remote.
            for key in list(config.sections()):
                if len(key) == 2 and key[0] == b"branch" and get(config, key, b"remote") == b(name):
                    del config[key]
            config.write_to_path()
            # git drops the remote's tracking refs with it; dulwich does not.
            prefix = REMOTES + b(name) + b"/"
            for ref in [ref for ref in repo.refs.allkeys() if ref.startswith(prefix)]:
                repo.refs.remove_if_equals(ref, None)

    def has_remote_refs(self) -> bool:
        with self._open() as repo:
            return any(ref.startswith(REMOTES) for ref in repo.refs.allkeys())

    # -- branches and refs -------------------------------------------------------------------
    def _head_ref(self, repo: Repo) -> bytes | None:
        names, _sha = repo.refs.follow(b"HEAD")
        target = names[-1] if names else None
        return target if target and target.startswith(HEADS) else None

    def current_branch(self) -> str | None:
        with self._open() as repo:
            target = self._head_ref(repo)
            return s(target[len(HEADS):]) if target else None

    def rename_branch(self, branch: str) -> None:
        with self._open() as repo:
            new = HEADS + b(branch)
            old = self._head_ref(repo)
            sha = repo.refs[old] if old and old in repo.refs else None
            if sha is not None:
                repo.refs[new] = sha
            repo.refs.set_symbolic_ref(b"HEAD", new)
            if sha is not None and old is not None and old != new:
                repo.refs.remove_if_equals(old, None)

    def _resolve(self, repo: Repo, ref: str) -> bytes | None:
        try:
            return parse_commit(repo, b(ref)).id
        except Exception:  # KeyError, ValueError, dulwich's AmbiguousShortId: "names no commit", as git says
            return None

    def resolve(self, ref: str) -> str | None:
        with self._open() as repo:
            sha = self._resolve(repo, ref)
            return s(sha) if sha else None

    def _upstream(self, repo: Repo) -> tuple[bytes, str] | None:
        head = self._head_ref(repo)
        if head is None:
            return None
        config = repo.get_config()
        section = (b"branch", head[len(HEADS):])
        try:
            remote, merge = config.get(section, b"remote"), config.get(section, b"merge")
        except KeyError:
            return None
        if not merge.startswith(HEADS):
            return None
        ref = REMOTES + remote + b"/" + merge[len(HEADS):]
        if ref not in repo.refs:
            return None
        return ref, s(remote + b"/" + merge[len(HEADS):])

    def upstream(self) -> str | None:
        with self._open() as repo:
            found = self._upstream(repo)
            return found[1] if found else None

    def set_upstream(self, branch: str) -> None:
        with self._open() as repo:
            head = self._head_ref(repo)
            if head is None or REMOTES + b"origin/" + b(branch) not in repo.refs:
                raise failure(["branch", f"--set-upstream-to=origin/{branch}"],
                               f"error: the requested upstream branch 'origin/{branch}' does not exist")
            config = repo.get_config()
            section = (b"branch", head[len(HEADS):])
            config.set(section, b"remote", b"origin")
            config.set(section, b"merge", HEADS + b(branch))
            config.write_to_path()

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        with self._open() as repo:
            a, d = self._resolve(repo, ancestor), self._resolve(repo, descendant)
            return bool(a and d) and (a == d or can_fast_forward(repo, a, d))

    def merge_base(self, a: str, b: str) -> str | None:
        with self._open() as repo:
            left, right = self._resolve(repo, a), self._resolve(repo, b)
            if not (left and right):
                return None
            bases = find_merge_base(repo, [left, right])
            return s(bases[0]) if bases else None

    def tree_paths(self, ref: str) -> frozenset[str]:
        with self._open() as repo:
            sha = self._resolve(repo, ref)
            if sha is None:
                return frozenset()
            tree = repo[sha].tree
            return frozenset(s(entry.path) for entry in repo.object_store.iter_tree_contents(tree))

    def changed_between(self, old: str, new: str, subtree: str) -> tuple[str, ...]:
        with self._open() as repo:
            before, after = self._resolve(repo, old), self._resolve(repo, new)
            if not (before and after):
                return ()
            prefix = subtree.rstrip("/")
            return tuple(sorted({s(side.path) for change in tree_changes(repo.object_store, repo[before].tree,
                                                                           repo[after].tree)
                                 for side in (change.old, change.new)
                                 if side is not None and side.path is not None and within_paths(s(side.path), [prefix])}))

    def read_tree_at(self, sha: str, rel: str, dest: Path) -> Path | None:
        with self._open() as repo:
            commit = self._resolve(repo, sha)
            if commit is None:
                raise failure(["archive", sha, rel], f"fatal: not a valid object name: {sha}")
            try:
                _mode, sub = tree_lookup_path(repo.object_store.__getitem__, repo[commit].tree, b(rel))
            except KeyError:
                return None
            root = dest / "tree"
            target = root.joinpath(*rel.split("/"))
            if not isinstance(repo[sub], Tree):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(repo[sub].as_raw_string())
                return target
            for entry in repo.object_store.iter_tree_contents(sub):
                out = target.joinpath(*s(entry.path).split("/"))
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(repo[entry.sha].as_raw_string())
            target.mkdir(parents=True, exist_ok=True)
            return target

    def unsent(self) -> tuple[str, ...]:
        with self._open() as repo:
            head, tips, upstream = self._resolve(repo, "HEAD"), self._remote_tips(repo), self._upstream(repo)
            if head is None or tips is None:
                return ()
            theirs = [repo.refs[upstream[0]]] if upstream else tips
            return tuple(s(entry.commit.id) for entry in repo.get_walker(include=[head], exclude=theirs))

    # -- the working tree and the index ------------------------------------------------------
    def is_tracked(self, path: str) -> bool:
        with self._open() as repo:
            return b(path) in repo.open_index()

    def _conflicts(self, repo: Repo) -> tuple[str, ...]:
        index = repo.open_index()
        return tuple(sorted(s(path) for path, entry in index.items() if isinstance(entry, ConflictedIndexEntry)))

    def state(self) -> RepoState:
        with self._open() as repo:
            conflicts = self._conflicts(repo)
            head = self._resolve(repo, "HEAD")
            ahead = behind = 0
            upstream = self._upstream(repo)
            if upstream is not None:
                theirs = repo.refs[upstream[0]]
                ahead = sum(1 for _ in repo.get_walker(include=[head], exclude=[theirs])) if head is not None else 0
                behind = sum(1 for _ in repo.get_walker(include=[theirs], exclude=[head] if head is not None else []))
            elif head is not None and self._remote_tips(repo) is not None:
                tips = self._remote_tips(repo) or []
                ahead = sum(1 for _ in repo.get_walker(include=[head], exclude=tips))
        return RepoState(ahead=ahead, behind=behind, conflicts=conflicts, dirty=bool(self.changed(untracked_all=True)))

    def _remote_tips(self, repo: Repo) -> list[bytes] | None:
        """Every remote-tracking tip, or ``None`` when the repository names no remote at all."""

        if not any(len(s) == 2 and s[0] == b"remote" for s in repo.get_config().sections()):
            return None
        return [repo.refs[ref] for ref in repo.refs.allkeys() if ref.startswith(REMOTES) and not ref.endswith(b"/HEAD")]

    def changed(self, paths: Sequence[str] = (), *, untracked_all: bool = False) -> tuple[ChangedPath, ...]:
        # Always dulwich's "all" listing, folded here into git's normal mode: dulwich's own "normal" is 2-4 times
        # slower and walks into a tracked symlink to a folder, listing it as a new folder (seen live 2026-11-21,
        # RT-PHONE-GIT-STATUS-SHOWS-ONLY-REAL-CHANGES-AND-COMES-BACK-IN-SECONDS).
        # MUTATION: ask porcelain.status for "normal" again and
        # test_a_tracked_symlink_to_a_folder_is_no_new_folder reddens on this backend.
        with self._open() as repo:
            status = porcelain.status(repo, untracked_files="all")
            tracked = {status_path(p) for group in status.staged.values() for p in group}
            unstaged = {status_path(p) for p in status.unstaged}
            if os.sep != "/" and unstaged:
                index = repo.open_index()
                unstaged = {p for p in unstaged if not a_link_git_wrote_as_it_is(repo, index, p)}
            tracked |= unstaged
            tracked |= set(self._conflicts(repo))
            untracked = {status_path(p) for p in status.untracked}
            if not untracked_all and untracked:
                untracked = fold_untracked_folders(untracked, repo.open_index())
        rows = [ChangedPath(path=p, untracked=False) for p in tracked if within_paths(p, paths)]
        rows += [ChangedPath(path=p, untracked=True) for p in untracked - tracked if within_paths(p, paths)]
        return tuple(sorted(rows, key=lambda row: row.path))

    def diff(self, paths: Sequence[str]) -> tuple[PathDiff, ...]:
        # Built from objects: the HEAD tree's blob, looked up by path, against the file. Never dulwich's
        # whole-tree diff (twenty seconds on a 32k-file clone) and never a process.
        # MUTATION: answer the working file for both sides and
        # test_diff_shows_an_edit_and_a_new_file_the_same_on_both_backends reddens on this backend.
        rows: list[PathDiff] = []
        with self._open() as repo:
            head = self._resolve(repo, "HEAD")
            tree = repo[head].tree if head is not None else None
            for path in paths:
                old = None
                if tree is not None:
                    try:
                        _mode, sha = tree_lookup_path(repo.object_store.__getitem__, tree, b(path))
                    except KeyError:
                        sha = None
                    if sha is not None and not isinstance(repo[sha], Tree):
                        old = repo[sha].as_raw_string()
                new = working_bytes(self.repo, path)
                if old is not None or new is not None:
                    rows.append(path_diff(path, old, new))
        return tuple(rows)

    def add(self, paths: Sequence[str], *, all_under: bool = False) -> None:
        # ``all_under`` is git's ``add -A``; since git 2.0 ``add <path>`` stages the deletions under it too,
        # so both stage them here.
        with self._open() as repo:
            present = [str(self.repo / p) for p in paths if (self.repo / p).exists()]
            missing = [p for p in paths if not (self.repo / p).exists()]
            index = repo.open_index()
            if missing and not any(within_paths(s(key), missing) for key in index):
                raise failure(["add", "--", *paths], f"fatal: pathspec '{missing[0]}' did not match any files")
            if present:
                porcelain.add(repo, present)
            index = repo.open_index()
            gone = [key for key in index if within_paths(s(key), paths) and not (self.repo / s(key)).exists()]
            for key in gone:
                del index[key]
            if gone:
                index.write()

    def move(self, old: str, new: str) -> None:
        with self._open() as repo:
            source, target = self.repo / old, self.repo / new
            if not source.exists() or target.exists():
                raise failure(["mv", old, new], f"fatal: bad source, source={old}, destination={new}")
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
            index = repo.open_index()
            prefix = old.rstrip("/")
            for key in [key for key in index if within_paths(s(key), [prefix])]:
                entry = index[key]
                del index[key]
                index[b(new.rstrip("/") + s(key)[len(prefix):])] = entry
            index.write()

    def commit(self, message: str, trailers: Sequence[str] = (), *, paths: Sequence[str] = ()) -> None:
        with self._open() as repo:
            index = repo.open_index()
            if index.has_conflicts():
                raise failure(["commit"], "error: Committing is not possible because you have unmerged files.")
            head = self._resolve(repo, "HEAD")
            staged = {key: (entry.sha, entry.mode) for key, entry in index.items()}
            if paths and head is not None:
                kept = {entry.path: (entry.sha, entry.mode)
                        for entry in repo.object_store.iter_tree_contents(repo[head].tree)
                        if not within_paths(s(entry.path), paths)}
                staged = {**kept, **{key: value for key, value in staged.items() if within_paths(s(key), paths)}}
            tree = commit_tree(repo.object_store, [(key, sha, mode) for key, (sha, mode) in staged.items()])
            if head is not None and repo[head].tree == tree:
                raise failure(["commit", "-m", message], "nothing to commit, working tree clean")
            self._write_commit(repo, tree, [head] if head is not None else [],
                               "\n\n".join([message, *trailers]) + "\n")

    def _write_commit(self, repo: Repo, tree: bytes, parents: list[bytes], message: str) -> bytes:
        commit = Commit()
        commit.tree = tree
        commit.parents = parents
        name, email = identity()
        commit.author = commit.committer = b(f"{name} <{email}>")
        now = int(time.time())
        offset = -(time.altzone if time.daylight and time.localtime(now).tm_isdst > 0 else time.timezone)
        commit.author_time = commit.commit_time = now
        commit.author_timezone = commit.commit_timezone = offset
        commit.encoding = b"UTF-8"
        commit.message = b(message)
        repo.object_store.add_object(commit)
        target = self._head_ref(repo)
        if target is None:  # a detached HEAD moves itself
            repo.refs[b"HEAD"] = commit.id
        elif not repo.refs.set_if_equals(target, parents[0] if parents else None, commit.id):
            raise failure(["commit"], "fatal: cannot lock ref: the branch moved during the commit")
        return commit.id

    def reset_hard(self, ref: str) -> None:
        with self._open() as repo:
            reset_worktree(repo, self._move_head(repo, ref, "--hard"))

    def uncommit(self, ref: str | None) -> None:
        with self._open() as repo:
            if ref:
                self._move_head(repo, ref, "--soft")
            else:
                del repo.refs[self._head_ref(repo) or b"HEAD"]

    def _move_head(self, repo: Repo, ref: str, how: str) -> bytes:
        sha = self._resolve(repo, ref)
        if sha is None:
            raise failure(["reset", "-q", how, ref], f"fatal: ambiguous argument '{ref}'")
        target = self._head_ref(repo)
        repo.refs[target if target is not None else b"HEAD"] = sha
        return sha


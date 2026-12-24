"""The git program's answers to the realm-sync port (``git_port.SyncGit``): today's argv, behind the verbs.

Each verb runs exactly the argv its call site ran before the port and parses git's text
HERE, so no caller reads git's output again. A failing step raises the ``RealmSyncError``
``git_program._sync_git_stdout`` always raised (``git_program._git_failure``: the same ``git_args`` and scrubbed
``stderr``).

``BinarySyncGit(repo)`` is realm sync's: every step through ``git_program.run_sync_git`` with
``git_program._REPO_CONFIG`` (the ``SYNC_IDENTITY`` pair, ``core.longpaths``, the identity variables
dropped, prompts off), the credential per network step. ``git_remote_adopt.adopt_remote``'s
``run=`` / ``config=`` build the same class over the caller's runner and config pairs (the
default brain's adoption keeps ``git_cmd.run_git``), so the adopter has ONE door, the port.
"""

from __future__ import annotations

import subprocess
import tarfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import git_program as _sync
from agent_runtime.realm_git.git_program import (
    MERGE_REMOTE_THEIRS_STEP,
    _credential_git_config,
    _git_clone,
    _git_failure,
    _push_was_rejected,
    push_step,
)
from agent_runtime.realm_git.git_redaction import _redact_text, scrub_config_values
from agent_runtime.realm_git.git_port import (
    ChangedPath,
    FetchOutcome,
    LogEntry,
    MergeOutcome,
    PushOutcome,
    PushReport,
    RepoState,
)
from agent_runtime.realm_git.path_diff import PathDiff, path_diff, working_bytes

if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential

__layer__ = "stores"
__all__ = ["BinarySyncGit"]

#: What ``git fetch origin <branch>`` says when the remote has no such branch (an empty repository).
_EMPTY_REMOTE = "couldn't find remote ref"


class BinarySyncGit:
    """``git_port.SyncGit`` over the host's git program, for the clone at ``repo``.

    ``run`` / ``config`` / ``run_kwargs`` default to realm sync's door; ``config`` given by a
    caller is also what every refusal scrubs (it may carry a credential header)."""

    def __init__(self, repo: Path, *, run: Callable[..., subprocess.CompletedProcess[str]] | None = None,
                 config: Sequence[str] | None = None, run_kwargs: Mapping[str, Any] | None = None) -> None:
        self.repo = Path(repo)
        self._run = run
        self._config = tuple(str(pair) for pair in config) if config is not None else None
        self._run_kwargs = dict(run_kwargs or {})

    # -- the one runner ----------------------------------------------------------------------
    def _proc(self, args: Sequence[str], extra: Sequence[str] | None = None) -> subprocess.CompletedProcess[str]:
        run = self._run or _sync.run_sync_git
        config = self._config if self._config is not None else _sync._REPO_CONFIG
        from agent_runtime.realm_git.git_port import remaining_history_time

        kwargs = self._run_kwargs
        if (seconds := remaining_history_time()) is not None:
            kwargs = dict(kwargs, timeout=seconds, capture_limit=8 * 1024 * 1024)
        return run(list(args), repo=self.repo, config=(*config, *(extra or ())), **kwargs)

    def _secret(self, extra: Sequence[str] | None) -> tuple[str, ...]:
        return (*(self._config or ()), *(extra or ()))

    def _step(self, *args: str, check: bool = True, extra: Sequence[str] | None = None) -> str:
        proc = self._proc(args, extra)
        if check and proc.returncode != 0:
            raise _git_failure(list(args), proc, self._secret(extra))
        return str(proc.stdout or "")

    def _out(self, *args: str) -> str:
        return self._step(*args, check=False).strip()

    def _ok(self, *args: str) -> bool:
        return self._proc(args).returncode == 0

    # -- the repository and its remotes ------------------------------------------------------
    def init(self) -> None:
        self._step("init")

    def is_repo(self) -> bool:
        return self._ok("rev-parse", "--git-dir")

    def clone(self, url: str, auth: RealmSyncCredential | None) -> None:
        _git_clone(url, self.repo, extra_config=_credential_git_config(auth))

    def remote_url(self, name: str) -> str | None:
        # raw: ``remote get-url`` would apply ``insteadOf``.
        return self._out("config", "--get", f"remote.{name}.url") or None

    def remotes(self) -> tuple[str, ...]:
        return tuple(self._step("remote", check=False).split())

    def remote_add(self, name: str, url: str) -> None:
        self._step("remote", "add", name, url)

    def remote_remove(self, name: str, *, missing_ok: bool = False) -> None:
        # git drops the remote's tracking refs with it.
        self._step("remote", "remove", name, check=not missing_ok)

    def has_remote_refs(self) -> bool:
        return bool(self._out("for-each-ref", "--count=1", "refs/remotes"))

    # -- branches and refs -------------------------------------------------------------------
    def current_branch(self) -> str | None:
        return self._out("symbolic-ref", "--short", "-q", "HEAD") or None

    def rename_branch(self, branch: str) -> None:
        if self.resolve("HEAD"):
            self._step("branch", "-M", branch)
        else:
            self._step("symbolic-ref", "HEAD", f"refs/heads/{branch}")

    def resolve(self, ref: str) -> str | None:
        return self._out("rev-parse", "-q", "--verify", f"{ref}^{{commit}}") or None

    def upstream(self) -> str | None:
        name = self._out("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        return None if name in ("", "@{u}") else name  # git echoes it while the branch it tracks was never fetched

    def set_upstream(self, branch: str) -> None:
        self._step("branch", f"--set-upstream-to=origin/{branch}")

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return self._ok("merge-base", "--is-ancestor", ancestor, descendant)

    def merge_base(self, a: str, b: str) -> str | None:
        return self._out("merge-base", a, b) or None

    def tree_paths(self, ref: str) -> frozenset[str]:
        return frozenset(path for path in self._step("ls-tree", "-r", "--name-only", "-z", ref, check=False).split("\0") if path)

    def changed_between(self, old: str, new: str, subtree: str) -> tuple[str, ...]:
        if not (self.resolve(old) and self.resolve(new)):
            return ()
        text = self._step("diff", "--name-only", "--no-renames", "-z", old, new, "--", subtree)
        return tuple(sorted(path for path in text.split("\0") if path))

    def read_tree_at(self, sha: str, rel: str, dest: Path) -> Path | None:
        if not self._ok("cat-file", "-e", f"{sha}:{rel}"):
            return None
        archive = dest / "version.tar"
        self._step("archive", "--format=tar", "-o", str(archive), sha, rel)
        tree = dest / "tree"
        with tarfile.open(archive) as tar:
            tar.extractall(tree, filter="data")
        return tree.joinpath(*rel.split("/"))

    # -- the working tree and the index ------------------------------------------------------
    def is_tracked(self, path: str) -> bool:
        return bool(self._out("ls-files", "--", path))

    def state(self) -> RepoState:
        conflicts = tuple(path for path in self._step("diff", "--name-only", "--diff-filter=U", "-z", check=False).split("\0") if path)
        ahead = behind = 0
        # MUTATION: answer 0 for a clone with no commit and test_a_team_that_published_first_is_seen_and_pulled reddens.
        if (upstream := self.upstream()) and not self.resolve("HEAD"):
            behind = int(self._step("rev-list", "--count", upstream))
        elif upstream:
            counts = self._step("rev-list", "--left-right", "--count", "HEAD...@{u}", check=False).split()
            if len(counts) == 2:
                ahead, behind = int(counts[0]), int(counts[1])
        elif self.remotes():
            # No upstream yet but a remote: commits no remote holds are waiting to be published.
            count = self._out("rev-list", "--count", "HEAD", "--not", "--remotes")
            ahead = int(count) if count.isdigit() else 0
        dirty = bool(self._out("status", "--porcelain"))
        return RepoState(ahead=ahead, behind=behind, conflicts=conflicts, dirty=dirty)

    def changed(self, paths: Sequence[str] = (), *, untracked_all: bool = False) -> tuple[ChangedPath, ...]:
        # -z: without it git quotes a name with a space or another letter and writes the letter as numbers.
        # MUTATION: drop -z and test_names_with_other_letters_and_spaces_are_answered_as_they_are reddens.
        args = ["status", "--porcelain", "-z"]
        if untracked_all:
            args.append("--untracked-files=all")
        if paths:
            args.extend(["--", *paths])
        records = iter(self._step(*args).split("\0"))
        rows = []
        for record in records:
            if not record:
                continue
            rows.append(ChangedPath(path=record[3:], untracked=record.startswith("??")))
            if "R" in record[:2]:  # a rename's old name follows, and is gone; a copy's is still there
                rows.append(ChangedPath(path=next(records), untracked=False))
            elif "C" in record[:2]:
                next(records)
        return tuple(rows)

    def _head_blob(self, path: str) -> bytes | None:
        """``HEAD``'s blob at ``path`` as bytes, or None (no commit, no such path, or a folder there)."""

        run = self._run or _sync.run_sync_git
        config = self._config if self._config is not None else _sync._REPO_CONFIG
        proc = run(["cat-file", "blob", f"HEAD:{path}"], repo=self.repo, config=config,
                   **{**self._run_kwargs, "text": False})
        return bytes(proc.stdout) if proc.returncode == 0 else None

    def diff(self, paths: Sequence[str]) -> tuple[PathDiff, ...]:
        rows = []
        for path in paths:
            old, new = self._head_blob(path), working_bytes(self.repo, path)
            if old is not None or new is not None:
                rows.append(path_diff(path, old, new))
        return tuple(rows)

    def add(self, paths: Sequence[str], *, all_under: bool = False) -> None:
        self._step("add", *(("-A",) if all_under else ()), "--", *paths)

    def move(self, old: str, new: str) -> None:
        self._step("mv", old, new)

    def commit(self, message: str, trailers: Sequence[str] = (), *, paths: Sequence[str] = ()) -> None:
        extra = [part for trailer in trailers for part in ("-m", trailer)]
        self._step("commit", "-m", message, *extra, *(("--", *paths) if paths else ()))

    def reset_hard(self, ref: str) -> None:
        self._step("reset", "-q", "--hard", ref)

    def uncommit(self, ref: str | None) -> None:
        self._step(*(("reset", "-q", "--soft", ref) if ref else ("update-ref", "-d", "HEAD")))

    # -- the network -------------------------------------------------------------------------
    def fetch(self, auth: RealmSyncCredential | None, *, branch: str | None = None) -> FetchOutcome:
        extra = _credential_git_config(auth)
        if branch is None:
            self._step("fetch", extra=extra)
            return FetchOutcome.FETCHED
        args = ("fetch", "-q", "origin", branch)
        proc = self._proc(args, extra)
        if proc.returncode == 0:
            return FetchOutcome.FETCHED
        if _EMPTY_REMOTE in str(proc.stderr or ""):
            return FetchOutcome.EMPTY_REMOTE
        raise _git_failure(list(args), proc, self._secret(extra))

    def pull_fast_forward(self, auth: RealmSyncCredential | None) -> None:
        self._step("fetch", extra=_credential_git_config(auth))
        from agent_runtime.realm_git.review_pin import verify_fetch
        verify_fetch(self, fetch_head=True)
        self.fast_forward("FETCH_HEAD")

    def fast_forward(self, tip: str) -> None:
        self._step("merge", "--ff-only", tip)  # its filters and hooks never see the credential

    def merge_remote_theirs(self, auth: RealmSyncCredential | None) -> MergeOutcome:
        extra = _credential_git_config(auth)
        proc = self._proc(("fetch",), extra)
        if proc.returncode == 0:
            from agent_runtime.realm_git.review_pin import verify_fetch
            verify_fetch(self, fetch_head=True)
            proc = self._proc(("merge", "--no-edit", "-X", "theirs", "FETCH_HEAD"))
            if proc.returncode == 0:
                return MergeOutcome()
        if not self._unmerged_stages():
            raise _git_failure(list(MERGE_REMOTE_THEIRS_STEP), proc, self._secret(extra))
        dropped = self._settle_modify_delete()
        conflicts = tuple(sorted(self._unmerged_stages()))
        if conflicts:
            return MergeOutcome(conflicts=conflicts, dropped=dropped)
        self._step("commit", "-q", "--no-edit")
        return MergeOutcome(dropped=dropped)

    def _unmerged_stages(self) -> dict[str, frozenset[int]]:
        """Each conflicted path and the index stages it holds (1 base, 2 ours, 3 theirs)."""

        stages: dict[str, set[int]] = {}
        for record in self._step("ls-files", "-u", "-z", check=False).split("\0"):
            meta, _, path = record.partition("\t")
            fields = meta.split()
            if path and len(fields) == 3 and fields[2].isdigit():
                stages.setdefault(path, set()).add(int(fields[2]))
        return {path: frozenset(held) for path, held in stages.items()}

    def _settle_modify_delete(self) -> tuple[str, ...]:
        """A file one side deleted while the other edited it takes the remote side, as ``-X theirs`` does for
        lines (``merge_theirs``'s rule, TASK-REALM-DELETE-MEETS-AN-EDIT): base + ours alone is their delete,
        base + theirs alone their edit. Every other stage set (a file/directory clash) is left for git.
        MUTATION: return ``()`` at once and the parity test's modify/delete scenario reds at a conflict."""

        dropped: list[str] = []
        for path, held in sorted(self._unmerged_stages().items()):
            if held == frozenset({1, 2}):
                self._step("rm", "-q", "--cached", "--", path)
                target = self.repo / path
                if target.is_file() or target.is_symlink():
                    target.unlink()
            elif held == frozenset({1, 3}):
                self._step("checkout", "--theirs", "--", path)
                self._step("add", "--", path)
            else:
                continue
            dropped.append(path)
        return tuple(dropped)

    def merge_unrelated_ours(self, tip: str) -> None:
        self._step("merge", "-q", "--allow-unrelated-histories", "--no-edit", "-X", "ours", tip)

    def push(self, auth: RealmSyncCredential | None, *, set_upstream: bool, branch: str | None = None) -> PushReport:
        args = push_step(set_upstream=set_upstream, branch=branch)
        extra = _credential_git_config(auth)
        proc = self._proc(args, extra)
        if proc.returncode == 0:
            return PushReport(PushOutcome.PUSHED)
        if _push_was_rejected(str(proc.stderr or "")):
            return PushReport(PushOutcome.REJECTED, {
                "git_args": list(args),
                "stderr": _redact_text(scrub_config_values(str(proc.stderr or ""), self._secret(extra)))})
        raise _git_failure(list(args), proc, self._secret(extra))

    # -- history -----------------------------------------------------------------------------
    def log(self, refs: Sequence[str], subtree: str, limit: int) -> list[LogEntry]:
        # git's default walk, the port's one order (``git_port.SyncGit.log``): no --date-order, which must read
        # every reachable commit before it lists the first (RT-PHONE-GIT-HISTORY-OPENS-WITHOUT-READING-THE-WHOLE-HISTORY).
        # MUTATION: pass --date-order again and test_log_order_is_the_default_walks_under_clock_skew reddens here.
        # A NUL cannot occur in a path. Avoid git's quoted display paths and author delimiters.
        text = self._step("log", f"-n{limit}", "--format=%x00%H%x00%aI%x00%an", "-z",
                          "--name-only", *self._independent(refs), "--", subtree)
        entries: list[LogEntry] = []
        for record in text.split("\0\0"):
            fields = record.lstrip("\0").split("\0")
            if not fields[0]:
                continue
            sha, at, author, *paths = fields
            entries.append(LogEntry(sha=sha, at=at, author=author,
                                    paths=tuple(p.removeprefix("\n") for p in paths if p)))
        return entries

    def _independent(self, refs: Sequence[str]) -> list[str]:
        """``refs`` less each one another of them reaches (``merge-base --independent``), in their order: a walk
        fed a ref's own ancestor as a second start lists that ancestor first when the two share a second.
        MUTATION: hand ``log`` the refs as given and test_history_lists_local_and_upstream_versions_with_their_items
        reddens here."""

        shas = [self.resolve(ref) for ref in refs]
        if len(refs) < 2 or None in shas or len(set(shas)) < 2:
            return list(refs)
        kept = set(self._step("merge-base", "--independent", *shas).split())
        independent: dict[str, str] = {}
        for ref, sha in zip(refs, shas):
            if sha in kept and sha not in independent:
                independent[sha] = ref
        return list(independent.values())

    def newest(self, ref: str, subtree: str) -> str | None:
        return self._step("log", "-1", "--format=%H", ref, "--", subtree).strip() or None

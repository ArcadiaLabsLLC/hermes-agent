"""Hermes's own worktree of a Work board's checkout: found, cut, fetched, reset to the tip and admitted one writer at a time.

The worktree lives under
``work_worktree_dir(ws, slot, checkout_token(clone))`` on its own branch ``work/<machine_id>.<workspace>.<worktree name>``, cut ``--no-checkout`` with a
non-cone sparse checkout of the brain folder, so the operator's checkout (its index and its tree)
is never touched.

``sync`` and ``apply`` run under ONE admission per hermes worktree
(:meth:`Writer.admitted`, RT-WORK-BATCH-WRITER-CONTENTION): a cross-process lock keyed by the worktree,
reentrant within a thread, waited for a bounded time and refused ``index_locked`` ("writer busy") past it.
Two Writer instances of one worktree (the batch manifest's and a Work request's) used to run ``reset
--hard`` at once, and the second met the first's live ``index.lock``.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path, PurePosixPath

from agent_runtime.install_roots import roots
from agent_runtime.work.locations import work_worktrees_dir, work_worktree_dir
from agent_runtime.observability import receipts
from agent_runtime.vocabulary import ORIGIN_PUSH_URL, register_process_state
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = ["STALE_LOCK_SECONDS", "GitRun", "WorktreeKeeper", "checkout_token", "drop_worktrees", "git_shipped", "remove_worktree", "work_worktree_for"]

_CREDENTIAL = re.compile(r"://[^/@\s]+@")

#: git's words for an unreadable index (a zeroed ``.git/worktrees/<name>/index``, RT-WORK-INDEX-SELF-HEAL).
_INDEX_CORRUPT = "index file corrupt"

#: Carried on every Writer git call (``realm_kit/git_plumbing.py::_REPO_CONFIG``; RT-WORK-WRITER-LONGPATHS).
_REPO_CONFIG = ("core.longpaths=true",)

#: git's words for a held ``index.lock`` (RT-WORK-LIST-ONE-BOARD-REFUSAL): "Unable to create '….lock': File exists".
_INDEX_LOCKED = re.compile(r"Unable to create '([^']*index\.lock)': File exists")

#: A lock older than this is stale: every git call the writer makes times out at 120 s, so none of ours holds it.
STALE_LOCK_SECONDS = 300

#: The longest a board's remote is waited for: asked where its branch is, and sent or asked for commits.
ASK_REMOTE_SECONDS = 10
REMOTE_SECONDS = 60
#: A call to a remote never asks the person: it fails, and the board says why.
NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}

#: The worktrees this thread already holds the writer admission of (reentrancy across Writer instances).
_ADMITTED = threading.local()

#: ``worktree -> the commit this process last left it at``: past it, a sync brought something.
_LEFT_AT: dict[str, str] = {}
register_process_state(__name__, _LEFT_AT.clear, holds=("_LEFT_AT",))

#: What git answered about commits named by their shas, which never changes. Opening a repository's history is the slow
#: part of a read (0.6 s in one of 4,000 packs), and between two reads the commits are mostly the same.
_HISTORY: dict[tuple[str, ...], str] = {}
register_process_state(__name__ + ".history", _HISTORY.clear, holds=("_HISTORY",))


def history(git: Callable[[list[str]], subprocess.CompletedProcess[str] | None], *args: str) -> str | None:
    """``git``'s answer to ``args``, which name every commit by its sha; asked once. None when it fails."""

    if args not in _HISTORY:
        done = git(list(args))
        if done is None or done.returncode != 0:
            return None
        if len(_HISTORY) >= 500:
            _HISTORY.clear()
        _HISTORY[args] = str(done.stdout)
    return _HISTORY[args]


def apart(git: Callable[[list[str]], subprocess.CompletedProcess[str] | None], one: str, other: str) -> tuple[int, int] | None:
    """How many commits ``one`` has that ``other`` lacks, and the reverse."""

    if one == other:
        return 0, 0
    counts = (history(git, "rev-list", "--left-right", "--count", f"{one}...{other}") or "").split()
    return (int(counts[0]), int(counts[1])) if len(counts) == 2 else None


def _tail(text: str | None) -> str:
    return _CREDENTIAL.sub("://***@", str(text or "").strip())[-200:]


GitRun = Callable[..., subprocess.CompletedProcess[str]]


def _common_dir(repo: Path, run: GitRun) -> str:
    """The repository's git common dir, realpath'd and normcase'd (``?<repo>`` when git cannot say)."""

    done = run(["rev-parse", "--path-format=absolute", "--git-common-dir"], repo=repo, timeout=120)
    text = str(done.stdout or "").strip() if done.returncode == 0 else ""
    return os.path.normcase(os.path.realpath(text)) if text else f"?{repo}"


def checkout_token(clone: Path, *, run: GitRun | None = None) -> str:
    """The first 12 hex of sha256 of the checkout's common dir: the key of Hermes's worktree of it."""

    if run is None:
        from agent_runtime.vocabulary import run_git as run
    return _token(_common_dir(clone, run))


def _token(common_dir: str) -> str:
    return hashlib.sha256(common_dir.encode("utf-8")).hexdigest()[:12]


def remove_worktree(worktree: Path, *, repo: Path | None) -> None:
    """Remove Hermes's worktree directory, then ``worktree prune`` on ``repo`` so git forgets it too."""

    from agent_runtime.vocabulary import run_git

    if worktree.exists():
        shutil.rmtree(worktree, ignore_errors=True)
    if repo is not None and (repo / ".git").exists():
        run_git(["worktree", "prune"], repo=repo, timeout=60)


def work_worktree_for(workspace_id: str, slot: str, token: str) -> Path:
    """Hermes's worktree of a workspace slot's checkout (``<slot>-<checkout token>``)."""

    return work_worktree_dir(workspace_id, slot, token)


def drop_worktrees(workspace_id: str, slot: str) -> list[Path]:
    """Every worktree of a tombstoned ``slot`` (``<slot>-<token>``, any checkout); pruned on the bound clone."""

    from agent_runtime.workspaces import bound_path

    parent = work_worktrees_dir(workspace_id)
    pattern = re.compile(re.escape(roots.safe_path_token(slot)) + r"-[0-9a-f]{12}")
    found = sorted(p for p in parent.iterdir() if pattern.fullmatch(p.name)) if parent.is_dir() else []
    clone = bound_path(slot, workspace_id=workspace_id)
    for worktree in found:
        remove_worktree(worktree, repo=clone)
    return found


class WorktreeKeeper:
    """The worktree half of the Work writer: Hermes's own worktree of a slot's checkout, kept at the tip (steps 1-3 of plan section 5) and admitted one writer at a time."""

    @property
    def worktree(self) -> Path:
        """Hermes's worktree of this board's checkout, keyed by that checkout (known once the clone is)."""

        if self._worktree is None:
            self._clone()
        assert self._worktree is not None
        return self._worktree

    @property
    def branch(self) -> str:
        """This worktree's own local branch: ``work/<machine>.<workspace>.<slot>-<token>``.

        ONE branch per worktree (RT-WORK-LIST-WORKTREE-REUSE): it used to be ``work/<machine>`` for every
        worktree of a clone, so a second worktree of the same checkout — another workspace binding it,
        or a worktree left at the pre-epoch ``worktrees/<slot>`` path — refused ``worktree add -B`` with
        "already checked out" and ``runtime.work.list`` answered ``worktree_failed``. Local only: a push
        sends ``HEAD``, so a worktree cut on an older name keeps working.
        """

        name = f"work/{self.machine_id}.{roots.safe_path_token(self.board.workspace_id)}.{self.worktree.name}"
        return re.sub(r"\.{2,}", ".", name)  # a ref name never holds ".."

    @property
    def tip(self) -> str:
        return self.board.default_branch if self.board.local else f"origin/{self.board.default_branch}"

    @property
    def brain_root(self) -> str:
        brain = PurePosixPath(self.board.brain_dir or "")
        return (brain.parent if str(brain.parent) != "." else brain).as_posix()

    def _git(self, args: list[str], *, repo: Path, config: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
        # ``core.longpaths`` on every call (as ``realm_kit/git_plumbing.py::_REPO_CONFIG``): a brain under hermes's
        # worktree path passes Windows' 260-character limit and ``reset --hard`` fails "Filename too long".
        return self._run(args, repo=repo, config=(*_REPO_CONFIG, *config),
                         timeout=120)

    def _remote_git(self, args: list[str], *, repo: Path, timeout: float) -> subprocess.CompletedProcess[str]:
        """A git call that talks to the remote, given up after ``timeout`` as one that failed.

        On its own thread: on Windows a stopped git leaves its transfer helper holding the output, and reading that
        waits as long as the remote does."""

        answer: list[subprocess.CompletedProcess[str]] = []

        def ask() -> None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                answer.append(self._run(args, repo=repo, timeout=timeout, env={**os.environ, **NO_PROMPT},
                                        config=(*_REPO_CONFIG, "credential.interactive=never")))

        thread = threading.Thread(target=ask, name="work-remote", daemon=True)
        thread.start()
        thread.join(timeout + 1)
        # MUTATION: call ``self._run`` here and test_a_remote_that_never_answers never returns.
        return answer[0] if answer else subprocess.CompletedProcess(
            args, 124, "", f"the remote did not answer in {timeout:g} s")

    def _must(self, args: list[str], reason: Reason, *, repo: Path, config: tuple[str, ...] = ()) -> str:
        """Run git; a failure refuses ``reason`` — or ``index_corrupt`` when git says the index is unreadable,
        ``index_locked`` when its ``index.lock`` is held."""

        done = self._git(args, repo=repo, config=config)
        if done.returncode != 0:
            locked = _INDEX_LOCKED.search(str(done.stderr))
            if locked is not None:
                # git's lock advice runs past the 200-character tail; the detail names the held file instead.
                raise WorkRefused(Reason.INDEX_LOCKED, f"git {args[0]}: {locked.group(1)} is held")
            said = Reason.INDEX_CORRUPT if _INDEX_CORRUPT in str(done.stderr) else reason
            raise WorkRefused(said, f"git {args[0]}: {_tail(done.stderr)}")
        return str(done.stdout or "")

    def _heal_index(self) -> bool:
        """Move hermes's worktree index aside (it holds no state: every operation hard-resets first).

        True when an index file was moved; the move is ``<index>.corrupt-<utc stamp>`` beside it, never a
        delete, and the ``work.index_healed`` receipt names both paths.
        """

        index = self._git_path("index")
        if index is None or not index.is_file():
            return False
        aside = index.with_name(f"{index.name}.corrupt-{self._now().strftime('%Y%m%dT%H%M%S%f')}")
        os.replace(index, aside)
        receipts.emit("work.index_healed", slot=self.board.slot, workspace_id=self.board.workspace_id,
                      index=str(index), moved_to=str(aside))
        return True

    def _git_path(self, name: str) -> Path | None:
        done = self._git(["rev-parse", "--path-format=absolute", "--git-path", name], repo=self.worktree)
        return Path(str(done.stdout or "").strip()) if done.returncode == 0 else None

    def _heal_lock(self) -> bool:
        """Move a STALE ``index.lock`` of hermes's worktree aside (RT-WORK-LIST-ONE-BOARD-REFUSAL).

        Stale is older than :data:`STALE_LOCK_SECONDS`: no writer git call lives that long, so the lock is
        a crashed process's leftover. A younger lock may be live and is never touched (``index_locked``).
        The move is ``index.lock.stale-<utc stamp>`` beside it, logged ``work.index_lock_healed``.
        """

        lock = self._git_path("index.lock")
        if lock is None or not lock.is_file():
            return False
        if self._now().timestamp() - lock.stat().st_mtime < STALE_LOCK_SECONDS:
            return False
        aside = lock.with_name(f"{lock.name}.stale-{self._now().strftime('%Y%m%dT%H%M%S%f')}")
        os.replace(lock, aside)
        receipts.emit("work.index_lock_healed", slot=self.board.slot, workspace_id=self.board.workspace_id,
                      lock=str(lock), moved_to=str(aside))
        return True

    def _clone(self) -> Path:
        from agent_runtime.workspaces import bound_path

        if self.board.brain_dir is None:
            raise WorkRefused(Reason.NO_BRAIN, self.board.slot)
        clone = self.board.checkout or bound_path(self.board.slot, workspace_id=self.board.workspace_id)
        if clone is None or not (clone / ".git").exists():
            raise WorkRefused(Reason.SLOT_UNBOUND, self.board.slot)
        if self._worktree is None:
            self._clone_common = _common_dir(clone, self._run)
            self._worktree = work_worktree_for(self.board.workspace_id, self.board.slot, _token(self._clone_common))
        return clone

    @property
    def checkout_key(self) -> str:
        """The clone's checkout token: two boards with one key share a git repository (and its fetch)."""

        return self.worktree.name.rsplit("-", 1)[-1]

    def _common_dir(self, repo: Path) -> str:
        return _common_dir(repo, self._run)

    def _ensure_worktree(self, clone: Path) -> None:
        # A worktree already of this checkout is used as it is: ``worktree prune`` only matters when one is
        # (re)added, so a list no longer pays it per board (RT-WORK-LIST-SYNC-SERIAL-BOARDS).
        clone_common = self._clone_common or self._common_dir(clone)
        if (self.worktree / ".git").exists() and self._common_dir(self.worktree) == clone_common:
            return
        self._git(["worktree", "prune"], repo=clone)
        if self.worktree.exists():
            # Keyed by its checkout, the directory can only be stale: git no longer reads it as a worktree
            # of this checkout (the checkout was deleted or re-cloned in place).
            receipts.emit("work.worktree_stale", slot=self.board.slot, path=str(self.worktree),
                          workspace_id=self.board.workspace_id)
            shutil.rmtree(self.worktree)
            self._git(["worktree", "prune"], repo=clone)
        self.worktree.parent.mkdir(parents=True, exist_ok=True)
        # A worktree cut again goes on from its own branch while that holds commits not sent yet.
        kept = self.branch if self.ahead(repo=clone) else self.tip
        start = kept if self._git(["rev-parse", "-q", "--verify", kept], repo=clone).returncode == 0 else "HEAD"
        self._must(["worktree", "add", "-q", "--no-checkout", str(self.worktree), "-B", self.branch, start],
                   Reason.WORKTREE_FAILED, repo=clone)
        self._must(["sparse-checkout", "set", "--no-cone", f"/{self.brain_root}/"], Reason.WORKTREE_FAILED,
                   repo=self.worktree)
        if self.board.local and self.board.is_default:
            from agent_runtime.store import announce_store_change
            from agent_runtime.work.boards.work_store.models import LOCAL_BRAIN_CREATED

            announce_store_change(LOCAL_BRAIN_CREATED)

    @property
    def _remote_branch(self) -> str:
        return f"refs/heads/{self.board.default_branch}"

    def _tracks(self, clone: Path, advertised: str | None) -> bool:
        """True when origin's branch tip (``ls-remote`` output) is the tip this clone already tracks.

        Then a fetch would bring nothing, yet a no-op ``fetch`` of a real-size repository still pays
        upload-pack, a connectivity walk over every local ref and auto-maintenance: 1.6–2.9 s on Windows
        (5,498 refs) against 0.6–0.7 s for asking the one tip (RT-WORK-SYNC-FETCH-UNMOVED-TIP). The branch
        absent there or here is not "tracked": the fetch runs and owns that refusal."""

        remote = next((sha for sha, _, ref in (line.partition("\t") for line in str(advertised or "").splitlines())
                       if ref == self._remote_branch), None)
        here = self._git(["rev-parse", "-q", "--verify", f"refs/remotes/{self.tip}"], repo=clone)
        return remote is not None and here.returncode == 0 and here.stdout.strip() == remote

    def _fetch(self, clone: Path, *, stale_ok: bool) -> None:
        """The clone's tracking ref at origin's branch tip, fetched only when that tip moved."""

        self.stale = False
        if self.board.local:
            return
        if self._git(["remote", "get-url", "origin"], repo=clone).returncode != 0:
            raise WorkRefused(Reason.REMOTE_MISSING, self.board.slot)
        done = asked = self._remote_git(["ls-remote", "origin", self._remote_branch], repo=clone, timeout=ASK_REMOTE_SECONDS)
        if done.returncode == 0:
            if self._tracks(clone, done.stdout):
                return
            done = self._remote_git(["fetch", "-q", "origin", self.board.default_branch], repo=clone,
                                    timeout=REMOTE_SECONDS)
            # A push of this process that lands meanwhile moves the same ref, and git refuses the second to move it.
            if done.returncode == 0 or self._tracks(clone, asked.stdout):
                return
        if "couldn't find remote ref" in str(done.stderr):
            raise WorkRefused(Reason.BRANCH_MISSING, self.board.default_branch)
        self.stale = True
        if not stale_ok:
            raise WorkRefused(Reason.FETCH_FAILED, _tail(done.stderr))

    def _qa_fence(self, clone: Path) -> None:
        """A QA namespace's write never pushes to a network remote (RT-WORK-QA-NAMESPACE-PUSH-FENCE).

        Checked before any commit, against the push URL git would use (``pushurl`` included); the
        Launcher binds a QA namespace to a scratch clone whose ``origin`` is a local path.
        """
        from agent_runtime.install_roots import qa_blocked_push_url

        if self.board.local:
            return
        url = qa_blocked_push_url(lambda: self._push_url(clone))
        if url is not None:
            raise WorkRefused(Reason.PUSH_REFUSED, f"a QA namespace pushes to a local origin only, not {_tail(url) or 'none'}")

    def _push_url(self, clone: Path) -> str:
        done = self._git(list(ORIGIN_PUSH_URL), repo=clone)
        return str(done.stdout or "").strip() if done.returncode == 0 else ""

    def _dirty(self) -> bool:
        return bool(self._must(["status", "--porcelain"], Reason.WORKTREE_DIRTY, repo=self.worktree).strip())

    @property
    def _unsent_ref(self) -> str:
        """Here only while commits wait to be sent: the commit they stand on. Without it what is ahead of the tip is no
        edit of ours (the remote's history was rewritten) and the reset drops it."""

        return f"refs/hermes/unsent/{self.branch.removeprefix('work/')}"

    def ahead(self, *, repo: Path | None = None) -> list[tuple[str, str, str]] | None:
        """The edits committed here and not at the tip: ``(commit, parent, date)``, newest first; None with none waiting.
        Read off the branch: ``HEAD`` leaves it while they are put on a moved tip."""

        where = repo or self.worktree
        refs = self._refs(where)
        branch, unsent, tip = (refs.get(ref) for ref in (f"refs/heads/{self.branch}", self._unsent_ref, self._tip_ref))
        if not (branch and unsent and tip):
            return None
        if branch in (unsent, tip):
            return []
        # MUTATION: leave ``^unsent`` out and test_rewritten_tip_discards_cached_times_and_rows sends the old history back.
        said = history(partial(self._git, repo=where), "log", "--format=%H %P %aI", branch, f"^{unsent}", f"^{tip}")
        return None if said is None else [tuple(line.split()) for line in said.splitlines()]

    @property
    def _tip_ref(self) -> str:
        return f"refs/{'heads' if self.board.local else 'remotes'}/{self.tip}"

    def _refs(self, repo: Path) -> dict[str, str]:
        """Where this board's refs and ``HEAD`` are now, in one git call that opens no commit."""

        done = self._git(["for-each-ref", "--format=%(HEAD) %(objectname) %(refname)", f"refs/heads/{self.branch}",
                          self._tip_ref, self._unsent_ref], repo=repo)
        refs = {}
        for line in str(done.stdout).splitlines():
            sha, ref = line[2:].split(" ", 1)
            refs[ref] = sha
            if line[0] == "*":
                refs["HEAD"] = sha
        return refs

    def _reset_to(self, tip: str) -> None:
        """``reset --hard`` to ``tip``; a failure is ``branch_missing`` only when the tip does not resolve —
        a tip that resolves and still will not check out is ``worktree_failed`` with git's own words."""

        try:
            self._must(["reset", "-q", "--hard", tip], Reason.BRANCH_MISSING, repo=self.worktree)
        except WorkRefused as refused:
            if refused.reason is not Reason.BRANCH_MISSING:
                raise
            if self._git(["rev-parse", "-q", "--verify", tip], repo=self.worktree).returncode == 0:
                raise WorkRefused(Reason.WORKTREE_FAILED, refused.detail) from refused
            raise

    def _reset(self) -> None:
        """The worktree clean at the tip, with the edits not sent yet on top of it."""

        # ``HEAD`` is off the branch after a process died in ``_put_on``; the branch still holds every edit.
        self._must(["symbolic-ref", "HEAD", f"refs/heads/{self.branch}"], Reason.WORKTREE_FAILED, repo=self.worktree)
        ahead = self.ahead()
        to = self.branch if ahead else self.tip
        try:
            self._reset_to(to)
        except WorkRefused as refused:
            # A corrupt index or a stale lock: moved aside and the reset retried ONCE; a second failure
            # is the refusal (a held lock stays ``index_locked``, never ``branch_missing``).
            heal = {Reason.INDEX_CORRUPT: self._heal_index, Reason.INDEX_LOCKED: self._heal_lock}.get(refused.reason)
            if heal is None or not heal():
                raise
            self._reset_to(to)
        if self._dirty():
            self._git(["clean", "-fdq"], repo=self.worktree)
            if self._dirty():
                raise WorkRefused(Reason.WORKTREE_DIRTY, self.board.slot)
        tip = self._base_sha = self._must(["rev-parse", self.tip], Reason.BRANCH_MISSING, repo=self.worktree).strip()
        if ahead:
            tip = ahead[0][0] if ahead[-1][1] == tip else self._put_on(tip, ahead)
        elif ahead is not None:  # all of them arrived
            self._git(["update-ref", "-d", self._unsent_ref], repo=self.worktree)
        self._read_tip = self._tip_sha = tip

    def holds_rows(self) -> bool:
        """The worktree is here with its brain: what its last sync left can still be listed."""

        return (self.worktree / ".git").exists() and (self.worktree / str(self.board.brain_dir)).is_dir()

    def at_tip(self) -> bool:
        """Read-only: the existing worktree's HEAD holds all of the local tip (no fetch, no reset)."""

        refs = self._refs(self.worktree)
        self._read_tip = refs.get("HEAD")  # else (off its branch) read when it is asked for
        head, tip = self._head(), refs.get(self._tip_ref)
        counts = apart(partial(self._git, repo=self.worktree), head, tip) if head and tip else None
        return counts is not None and counts[1] == 0

    @contextlib.contextmanager
    def admitted(self) -> Iterator[Path]:
        """Hold this worktree's writer admission (module docstring); yields the worktree.

        Reentrant within a thread whatever Writer instance holds it; another thread or process waits the
        lock budget, then the call refuses ``index_locked`` naming the worktree — never a removed live lock.
        """

        from agent_runtime.vocabulary import HarnessLockUnavailable
        from agent_runtime.store import board_lock

        self._clone()
        key = str(self.worktree)
        held: set[str] = getattr(_ADMITTED, "keys", None) or set()
        _ADMITTED.keys = held
        if key in held:
            yield self.worktree
            return
        name = "work-writer-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(board_lock(name))
            except HarnessLockUnavailable as busy:
                raise WorkRefused(Reason.INDEX_LOCKED, f"writer busy: {self.worktree.name}") from busy
            held.add(key)
            try:
                yield self.worktree
            finally:
                held.discard(key)

    def held_here(self) -> bool:
        """True when this thread already holds this worktree's writer admission (another thread would wait)."""

        return str(self.worktree) in (getattr(_ADMITTED, "keys", None) or set())

    def sync(self, *, stale_ok: bool = False, ask: bool = True) -> Path:
        """The refresh: the worktree at the tip; ``stale`` is set when a tolerated fetch failed. Without ``ask``: at the tip
        this machine last saw, the remote left alone, but for a worktree not made yet."""

        self._read_tip = None
        clone = self._clone()
        here = (self.worktree / ".git").exists()
        # The remote is asked before the admission is taken: an edit never waits for a list's fetch, or the sender's.
        # MUTATION: ask whatever the caller says and test_an_edit_waits_for_no_remote reddens.
        if here and ask:
            self._fetch(clone, stale_ok=stale_ok)
        with self.admitted():
            self._ensure_worktree(clone)
            if not here:
                self._fetch(clone, stale_ok=stale_ok or not ask)
            self.asked = ask or not here
            self._reset()
            if (was := self._left_at(self._tip_sha or "")) and self._git(
                    ["diff", "--quiet", was, "HEAD", "--", self.brain_root], repo=self.worktree).returncode:
                self.tell("rows")
            return self.worktree

    def _left_at(self, commit: str) -> str | None:
        """Note where this process leaves the worktree; the commit it left it at before, when that is another."""

        was, _LEFT_AT[str(self.worktree)] = _LEFT_AT.get(str(self.worktree)), commit
        return was if was != commit else None

    def tell(self, change: str) -> None:
        """``runtime.lists.changed {kind: boards}``: whoever has the board open reads it again. The event log carries it, so
        the serve tells of an edit made in the chats' process too. Only a board has a ``to_write``; a chats folder has none."""

        from agent_runtime.store import EventLog, emit_store_event

        if self._to_write is not None:
            emit_store_event(EventLog(), "work_board.changed",
                             {"workspace_id": self.board.workspace_id, "change": change}, domain="store")


def git_shipped():
    """Whether the git program's runner runs here: the phone ships ``agent_runtime.vocabulary.git_cmd`` pinned but its
    profile switches it off (``module_presence.runs_here``)."""
    from agent_runtime.install_roots import runs_here

    return runs_here("agent_runtime.vocabulary.git_cmd")

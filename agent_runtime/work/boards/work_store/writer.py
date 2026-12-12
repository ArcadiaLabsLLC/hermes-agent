"""The Work writer — one row operation per commit, in hermes's own worktree, pushed fast-forward (plan §5).

Every write is a :class:`RowOp` found by ID and applied as ONE line edit (``grammar.apply``); no
textual merge, ``rebase``, ``pull`` or ``stash`` ever runs. The worktree lives under
``paths.work_worktree_dir(ws, slot, checkout_token(clone))`` on its own branch ``work/<machine_id>.<workspace>.<worktree name>``, cut ``--no-checkout`` with a
non-cone sparse checkout of the brain folder, so the operator's checkout (its index and its tree)
is never touched. Steps, in the §5 table's numbering:

0. preconditions — the slot is bound here with a ``.git`` and the board has a brain (whether git is
   shipped at all is the lanes caller's check: ``agent_runtime/work/boards/service.py``);
1. ``worktree prune`` then, when absent, ``worktree add --no-checkout`` + ``sparse-checkout set``;
2. ``remote get-url origin`` + ``fetch origin <branch>`` (refs only; skipped for a local slot);
3. ``reset --hard <tip>`` (an unreadable index, or an ``index.lock`` older than any writer git call, is
   moved aside and the reset retried once, else ``index_corrupt`` / ``index_locked``) then ``status --porcelain`` must be empty (``clean -fdq`` once);
4. idempotency — a commit at the tip whose body carries ``request_id: <rid>`` replays its receipt;
5. read the note at the tip, check the op's precondition (the ``_PRECONDITIONS`` table);
6. the one-line edit, written temp + ``os.replace``;
7. ``add`` + ``commit`` under hermes's identity as ``-c`` pairs (never ``git config``);
8. ``push origin work/<machine>:<branch>`` (fast-forward only); a local slot moves its branch with a
   compare-and-swap ``update-ref``, or — when a worktree (the user's checkout) has it checked out — a
   ``merge --ff-only`` in THAT worktree (``checked_out.advance``). A non-fast-forward replays from step 2;
9. the replay budget (8) exhausted → ``push_contended``, the tips seen in the detail.

A local slot (the default brain) has no remote: steps 2 and 8 become a local tip and a CAS.

Steps 0–3 (``sync``) and 0–9 (``apply``) run under ONE admission per hermes worktree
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
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, tzinfo
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

from agent_runtime.install_roots import paths
from agent_runtime.work.boards.work_store import receipts
from agent_runtime.work.boards.work_store.board import Board, board_rows, ids_in_brain, notes
from agent_runtime.work.boards.work_store.checked_out import advance
from agent_runtime.work.boards.work_store.close_step import brain_of_folder, brain_siblings, close_and_step
from agent_runtime.work.boards.work_store.default_brain import IDENTITY_PAIRS
from agent_runtime.work.boards.work_store.grammar import Op, Row, RowRef, apply as apply_line, find, is_queue, local_day, parse_note, row_defects
from agent_runtime.work.boards.work_store.models import OPERATOR
from agent_runtime.work.boards.work_store.note_history import batch_note_times
from agent_runtime.work.boards.work_store.queue_notes import is_note_file
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.tasks import BRAIN_QUEUE_DIRS, sibling_rows, write_task_defects
from agent_runtime.work.boards.work_store.wake import OWN_BRAIN

__layer__ = "stores"
__all__ = ["OPERATOR", "REPLAY_BUDGET", "Receipt", "RowOp", "Writer", "checkout_token", "drop_worktrees", "remove_worktree",
           "work_worktree_for"]

REPLAY_BUDGET = 8
REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")
_NON_FAST_FORWARD = ("! [rejected]", "fetch first", "non-fast-forward", "[remote rejected] (cannot lock ref")
_CREDENTIAL = re.compile(r"://[^/@\s]+@")
#: git's words for an unreadable index (a zeroed ``.git/worktrees/<name>/index``, RT-WORK-INDEX-SELF-HEAL).
_INDEX_CORRUPT = "index file corrupt"
#: Carried on every Writer git call (``realm_sync/git.py::_REPO_CONFIG``; RT-WORK-WRITER-LONGPATHS).
_REPO_CONFIG = ("core.longpaths=true",)
#: git's words for a held ``index.lock`` (RT-WORK-LIST-ONE-BOARD-REFUSAL): "Unable to create '….lock': File exists".
_INDEX_LOCKED = re.compile(r"Unable to create '([^']*index\.lock)': File exists")
#: A lock older than this is stale: every git call the writer makes times out at 120 s, so none of ours holds it.
STALE_LOCK_SECONDS = 300
#: The worktrees this thread already holds the writer admission of (reentrancy across Writer instances).
_ADMITTED = threading.local()
#: A note's last commit time at a tip never changes, so it is remembered per worktree: ``worktree -> (tip sha,
#: {note: commit time})``. A list at an unmoved tip asks git one ``rev-parse``; a tip that moved fast-forward by
#: plain commits is advanced from one ``log`` of the new commits (RT-WORK-LIST-SYNC-SERIAL-BOARDS: the per-note
#: ``git log`` was ~half of a 960-row, four-board list).
_COMMITTED_AT: dict[str, tuple[str, dict[str, int | None]]] = {}
_COMMITTED_AT_LOCK = threading.Lock()
#: Past this many new commits the remembered times are dropped and read cold.
ADVANCE_LIMIT = 400


def _literal_history_path(note: str) -> bool:
    """A Git pathspec whose changed filenames can be matched byte-for-byte."""

    return (note == PurePosixPath(note).as_posix() and not note.startswith(":")
            and not any(mark in note for mark in "*?[\\") and not os.environ.get("GIT_ICASE_PATHSPECS"))


@dataclass(frozen=True)
class RowOp:
    ref: RowRef
    op: Op
    who: str
    request_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Receipt:
    ref: RowRef
    op: Op
    who: str
    request_id: str
    commit: str | None
    replays: int
    pushed: bool
    replayed: bool
    kind: str

    def wire(self) -> dict[str, Any]:
        return {"kind": self.kind, "ref": {"slot": self.ref.slot, "note": self.ref.note, "id": self.ref.id},
                "op": self.op.value, "who": self.who, "request_id": self.request_id, "commit": self.commit,
                "replays": self.replays, "pushed": self.pushed, "replayed": self.replayed}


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

    return paths.work_worktree_dir(workspace_id, slot, token)


def drop_worktrees(workspace_id: str, slot: str) -> list[Path]:
    """Every worktree of a tombstoned ``slot`` (``<slot>-<token>``, any checkout); pruned on the bound clone."""

    from agent_runtime.workspaces import bound_path

    parent = paths.work_worktrees_dir(workspace_id)
    pattern = re.compile(re.escape(paths.safe_path_token(slot)) + r"-[0-9a-f]{12}")
    found = sorted(p for p in parent.iterdir() if pattern.fullmatch(p.name)) if parent.is_dir() else []
    clone = bound_path(slot, workspace_id=workspace_id)
    for worktree in found:
        remove_worktree(worktree, repo=clone)
    return found


# ── step 5: the precondition each op needs, as a table ──────────────────────


def _holder_or_operator(op: RowOp, row: Row) -> None:
    if row.taken is not None and op.who not in (row.taken.who, OPERATOR):
        raise WorkRefused(Reason.NOT_CLAIMANT, row.taken.who)


def _claimable(op: RowOp, row: Row | None) -> None:
    if row is None:
        raise WorkRefused(Reason.ROW_GONE, op.ref.id)
    if row.taken is not None:
        raise WorkRefused(Reason.ALREADY_TAKEN, row.taken.who)


def _held(op: RowOp, row: Row | None) -> None:
    if row is None:
        raise WorkRefused(Reason.ROW_GONE, op.ref.id)
    if row.taken is None:
        raise WorkRefused(Reason.NOT_CLAIMANT, "the row is not taken")
    _holder_or_operator(op, row)


def _present(op: RowOp, row: Row | None) -> None:
    """SET_STATUS / DELETE / ASSIGN / SET_SKILLS / SET_GROUP: the row exists; a taken row answers only its holder or the operator."""

    if row is None:
        raise WorkRefused(Reason.ROW_GONE, op.ref.id)
    _holder_or_operator(op, row)
    if "expected_raw" in op.payload:
        if row.raw != op.payload["expected_raw"]:
            raise WorkRefused(Reason.ROW_CHANGED, op.ref.id)
        if row.taken is not None:
            raise WorkRefused(Reason.ALREADY_TAKEN, row.taken.who)


_PRECONDITIONS: dict[Op, Callable[[RowOp, Row | None], None]] = {
    Op.CLAIM: _claimable,
    Op.RELEASE: _held,
    Op.SET_STATUS: _present,
    Op.EDIT: _present,
    Op.DELETE: _present,
    Op.ASSIGN: _present,
    Op.SET_SKILLS: _present,
    Op.SET_GROUP: _present,
    Op.ANSWER: _present,
    Op.CLOSE: _present,
}


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.work-tmp")
    temp.write_bytes(text.encode("utf-8"))
    os.replace(temp, path)


class Writer:
    """The one writer of a board on this machine (one ``harness serve`` per root, doc 09 R-L2)."""

    def __init__(
        self,
        board: Board,
        *,
        machine_id: str,
        run: Callable[..., subprocess.CompletedProcess[str]] | None = None,
        now: Callable[[], datetime] | None = None,
        local_zone: tzinfo | None = None,
        replay_budget: int = REPLAY_BUDGET,
    ) -> None:
        if run is None:
            from agent_runtime.vocabulary import run_git as run
        self.board = board
        self.machine_id = machine_id
        self._worktree: Path | None = None
        self.stale = False
        self._run = run
        self._now = now or (lambda: datetime.now(UTC))
        #: The zone a row's day is stamped in; None is this machine's own (a check pins one portably).
        self._zone = local_zone
        self._budget = replay_budget
        self._tip_sha: str | None = None
        #: The clone's git common dir, read once per Writer (the worktree token and the worktree check share it).
        self._clone_common: str | None = None
        #: The tip's commit as the commit-time reads resolved it; forgotten by ``sync`` and ``_push``.
        self._read_tip: str | None = None

    # ── the git door ─────────────────────────────────────────────────────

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

        name = f"work/{self.machine_id}.{paths.safe_path_token(self.board.workspace_id)}.{self.worktree.name}"
        return re.sub(r"\.{2,}", ".", name)  # a ref name never holds ".."

    @property
    def tip(self) -> str:
        return self.board.default_branch if self.board.local else f"origin/{self.board.default_branch}"

    @property
    def brain_root(self) -> str:
        brain = PurePosixPath(self.board.brain_dir or "")
        return (brain.parent if str(brain.parent) != "." else brain).as_posix()

    def _git(self, args: list[str], *, repo: Path, config: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
        # ``core.longpaths`` on every call (as ``realm_sync/git.py::_REPO_CONFIG``): a brain under hermes's
        # worktree path passes Windows' 260-character limit and ``reset --hard`` fails "Filename too long".
        return self._run(args, repo=repo, config=(*_REPO_CONFIG, *config),
                         timeout=120)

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

    # ── steps 0–3: sync (a read runs these only) ─────────────────────────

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
        start = self.tip if self._git(["rev-parse", "-q", "--verify", self.tip], repo=clone).returncode == 0 else "HEAD"
        self._must(["worktree", "add", "-q", "--no-checkout", str(self.worktree), "-B", self.branch, start],
                   Reason.WORKTREE_FAILED, repo=clone)
        self._must(["sparse-checkout", "set", "--no-cone", f"/{self.brain_root}/"], Reason.WORKTREE_FAILED,
                   repo=self.worktree)
        if self.board.local and self.board.is_default:
            from agent_runtime.install_roots import changed

            changed("local_work_brain_created")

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
        """Step 2: the clone's tracking ref at origin's branch tip, fetched only when that tip moved."""

        self.stale = False
        if self.board.local:
            return
        if self._git(["remote", "get-url", "origin"], repo=clone).returncode != 0:
            raise WorkRefused(Reason.REMOTE_MISSING, self.board.slot)
        done = self._git(["ls-remote", "origin", self._remote_branch], repo=clone)
        if done.returncode == 0:
            if self._tracks(clone, done.stdout):
                return
            done = self._git(["fetch", "-q", "origin", self.board.default_branch], repo=clone)
            if done.returncode == 0:
                return
        if "couldn't find remote ref" in str(done.stderr):
            raise WorkRefused(Reason.BRANCH_MISSING, self.board.default_branch)
        if not stale_ok:
            raise WorkRefused(Reason.FETCH_FAILED, _tail(done.stderr))
        self.stale = True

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
        done = self._git(["remote", "get-url", "--push", "origin"], repo=clone)
        return str(done.stdout or "").strip() if done.returncode == 0 else ""

    def _dirty(self) -> bool:
        return bool(self._must(["status", "--porcelain"], Reason.WORKTREE_DIRTY, repo=self.worktree).strip())

    def _reset_to_tip(self) -> None:
        """``reset --hard`` to the tip; a failure is ``branch_missing`` only when the tip does not resolve —
        a tip that resolves and still will not check out is ``worktree_failed`` with git's own words."""

        try:
            self._must(["reset", "-q", "--hard", self.tip], Reason.BRANCH_MISSING, repo=self.worktree)
        except WorkRefused as refused:
            if refused.reason is not Reason.BRANCH_MISSING:
                raise
            if self._git(["rev-parse", "-q", "--verify", self.tip], repo=self.worktree).returncode == 0:
                raise WorkRefused(Reason.WORKTREE_FAILED, refused.detail) from refused
            raise

    def _reset(self) -> None:
        try:
            self._reset_to_tip()
        except WorkRefused as refused:
            # A corrupt index or a stale lock: moved aside and the reset retried ONCE; a second failure
            # is the refusal (a held lock stays ``index_locked``, never ``branch_missing``).
            heal = {Reason.INDEX_CORRUPT: self._heal_index, Reason.INDEX_LOCKED: self._heal_lock}.get(refused.reason)
            if heal is None or not heal():
                raise
            self._reset_to_tip()
        if self._dirty():
            self._git(["clean", "-fdq"], repo=self.worktree)
            if self._dirty():
                raise WorkRefused(Reason.WORKTREE_DIRTY, self.board.slot)
        self._tip_sha = self._must(["rev-parse", "HEAD"], Reason.BRANCH_MISSING, repo=self.worktree).strip()

    def at_tip(self) -> bool:
        """Read-only: the existing worktree's HEAD is the local tip (no fetch, no reset)."""

        head = self._git(["rev-parse", "-q", "--verify", "HEAD"], repo=self.worktree)
        tip = self._git(["rev-parse", "-q", "--verify", self.tip], repo=self.worktree)
        return head.returncode == 0 and tip.returncode == 0 and head.stdout.strip() == tip.stdout.strip()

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

    def sync(self, *, stale_ok: bool = False) -> Path:
        """Steps 0–3: the worktree at the tip; ``stale`` is set when a tolerated fetch failed."""

        self._read_tip = None
        with self.admitted():
            clone = self._clone()
            self._ensure_worktree(clone)
            self._fetch(clone, stale_ok=stale_ok)
            self._reset()
            return self.worktree

    # ── step 4: idempotency ──────────────────────────────────────────────

    def _replayed(self, request_id: str) -> tuple[str, str] | None:
        pattern = "^request_id: " + request_id.replace(".", "\\.") + "$"
        out = self._git(["log", "-n", "1", "-E", f"--grep={pattern}", "--format=%H%n%s", self.tip],
                        repo=self.worktree)
        lines = str(out.stdout or "").splitlines() if out.returncode == 0 else []
        return (lines[0], lines[1] if len(lines) > 1 else "") if lines else None

    # ── steps 5–6: precondition and the one-line edit ────────────────────

    def _note_rows(self, ref: RowRef) -> tuple[Path, str, list[Row]]:
        path = self.worktree / ref.note
        queue = self.worktree / self.board.brain_dir
        if not is_note_file(queue, path):
            raise WorkRefused(Reason.NOTE_MISSING, ref.note)
        text = path.read_bytes().decode("utf-8")
        if not is_queue(text):
            raise WorkRefused(Reason.NOTE_MISSING, ref.note)
        rows = parse_note(text, slot=ref.slot, note=ref.note)
        bad = next((row for row in rows if row.defects), None)
        if bad is not None:
            raise WorkRefused(Reason.GRAMMAR_INVALID, f"{ref.note}:{bad.line_no}: {bad.defects[0]}")
        return path, text, rows

    def _write_files(self, files: Mapping[str, str]) -> list[str]:
        written = []
        for relative, body in sorted(files.items()):
            target = PurePosixPath(self.brain_root, relative)
            if ".." in target.parts or target.is_absolute():
                raise WorkRefused(Reason.INVALID, f"payload file {relative!r} leaves the brain")
            _write_atomic(self.worktree / target, str(body))
            written.append(target.as_posix())
        return written

    def _append_files(self, appends: Mapping[str, str]) -> list[str]:
        """``payload.appends``: text added to the END of a brain file (created when absent), read at the tip.

        Read after step 3's reset, so a replay after a lost race appends to the newer tip instead of
        overwriting it (the batch manifest's one-line-per-state log, dispatcher plan §3.4).
        """

        written = []
        for relative, body in sorted(appends.items()):
            target = PurePosixPath(self.brain_root, relative)
            if ".." in target.parts or target.is_absolute():
                raise WorkRefused(Reason.INVALID, f"payload append {relative!r} leaves the brain")
            path = self.worktree / target
            text = path.read_bytes().decode("utf-8") if path.is_file() else ""
            _write_atomic(path, text + ("" if text.endswith("\n") or not text else "\n") + str(body))
            written.append(target.as_posix())
        return written

    def _append(self, op: RowOp) -> list[str]:
        """``payload.row`` (one line) or ``payload.rows`` (several, one commit) under the note's end."""

        lines = [str(line) for line in op.payload.get("rows") or [op.payload.get("row") or ""] if line]
        files = op.payload.get("files") or {}
        appends = op.payload.get("appends") or {}
        if not lines:
            return self._write_files(files) + self._append_files(appends)
        defects = [d for line in lines for d in row_defects(line)]
        if defects or not any(f"`{op.ref.id}` — " in line for line in lines):
            raise WorkRefused(Reason.GRAMMAR_INVALID, "; ".join(defects) or "payload rows do not carry ref.id")
        path, text, _rows = self._note_rows(op.ref)
        new_ids = [parse_note(line, slot=op.ref.slot, note=op.ref.note)[0].ref.id for line in lines]
        clash = (set(new_ids) & ids_in_brain(replace(self.board, read_root=self.worktree))) or (
            {i for i in new_ids if new_ids.count(i) > 1})
        if clash:
            raise WorkRefused(Reason.ID_EXISTS, ",".join(sorted(clash)))
        written = self._write_files(files) + self._append_files(appends)
        body = "".join(line + "\n" for line in lines)
        _write_atomic(path, text + ("" if text.endswith("\n") or not text else "\n") + body)
        return [op.ref.note, *written]

    def _bulk_delete(self, op: RowOp) -> list[str]:
        """DELETE with ``payload.ids``: every named row gone from the note in one commit (the move out)."""

        path, text, rows = self._note_rows(op.ref)
        ids = [str(i) for i in op.payload["ids"]]
        for row_id in ids:
            _present(replace(op, ref=replace(op.ref, id=row_id)), find(rows, row_id))
        drop = {row.line_no - 1 for row in rows if row.ref.id in ids}
        kept = [line for i, line in enumerate(text.split("\n")) if i not in drop]
        _write_atomic(path, "\n".join(kept))
        return [op.ref.note] if drop else []

    def _line_edit(self, op: RowOp) -> list[str]:
        path, text, rows = self._note_rows(op.ref)
        row = find(rows, op.ref.id)
        _PRECONDITIONS[op.op](op, row)
        assert row is not None
        lines = text.split("\n")
        carriage = "\r" if lines[row.line_no - 1].endswith("\r") else ""
        date = local_day(self._now(), self._zone)
        edited = apply_line(row.raw, op.op, who=op.who, date=date, payload=dict(op.payload))
        if edited is None:
            del lines[row.line_no - 1]
        else:
            lines[row.line_no - 1] = edited + carriage
        updated = "\n".join(lines)
        if updated == text:
            return []
        written = self._write_files(op.payload.get("files") or {}) if op.op is Op.EDIT else []
        _write_atomic(path, updated)
        return [op.ref.note, *written]

    def _siblings(self) -> tuple[dict[str, list[Row]], bool, str]:
        """The other brains this board's brain reads beside its checkout, whether every brain its tasks may span
        was read, and which of the three brains it is (``hermes`` for one that is none of them).

        Every brain is looked for, hermes's too: a board in the launcher's or the backend's brain needs it, and its
        own copy found beside the checkout is dropped (:func:`brain_siblings`;
        RT-A-BOARD-CLOSE-IN-THE-LAUNCHER-OR-BACKEND-BRAIN-NEVER-ARCHIVES-ITS-TASK)."""

        brain = PurePosixPath(self.board.brain_dir or "").parts[:1]
        folder = brain[0] if brain else ""
        # MUTATION: drop ``dirs=BRAIN_QUEUE_DIRS`` and test_a_launcher_board_close_of_the_last_subtask_archives_its_task
        # reddens.
        found, visible = brain_siblings(folder, sibling_rows(self.board.checkout or self.worktree,
                                                             dirs=BRAIN_QUEUE_DIRS))
        return found, visible, brain_of_folder(folder) or OWN_BRAIN

    def _close(self, op: RowOp) -> list[str]:
        """CLOSE: the archived line appended to its month file (created with the archive head) and the live line
        dropped, both in this one commit (RT-QUEUE-ARCHIVE-GRAMMAR, launcher plan D2–D5) — and, in the same commit,
        every row of the brain BLOCKED on it woken and its task stepped, as a lane's ``scripts/work_row.py close``
        does: both run :func:`agent_runtime.work.boards.work_store.close_step.close_and_step`
        (RT-A-ROW-CLOSED-FROM-THE-BOARD-LEAVES-ITS-TASK-AND-WAITING-ROWS-AS-THEY-WERE, review w1118a.48 D1b). The
        owner's close from the board, an agent's ``runtime.work.done`` and the engine's done all land here."""

        path, text, rows = self._note_rows(op.ref)
        row = find(rows, op.ref.id)
        _present(op, row)
        assert row is not None
        board = replace(self.board, read_root=self.worktree)
        texts = {note: note.read_bytes().decode("utf-8") for note in notes(board)}
        texts[path] = text
        found, visible, own = self._siblings()
        done = close_and_step(self.worktree / board.brain_dir, path, texts, op.ref.id, op.who, dict(op.payload), found,
                              today=local_day(self._now(), self._zone), visible=visible, own=own)
        changed: list[str] = []
        # The archives first: a failed write must never lose a row.
        for archive, archive_text in sorted(done.archives.items()):
            _write_atomic(archive, archive_text)
            changed.append(archive.relative_to(self.worktree).as_posix())
        for note, note_text in sorted(done.texts.items()):
            if note_text != texts[note]:
                _write_atomic(note, note_text)
                changed.append(note.relative_to(self.worktree).as_posix())
        return changed

    # ── steps 7–8: commit and push ───────────────────────────────────────

    def _commit(self, op: RowOp, changed: list[str]) -> str:
        present = [path for path in changed if (self.worktree / path).exists()]  # a ``git rm`` is already staged
        if present:
            self._must(["add", "--", *present], Reason.COMMIT_FAILED, repo=self.worktree)
        note = PurePosixPath(op.ref.note).name
        subject = f"work: {op.op.value} {op.ref.id} {op.who} (ws {self.board.workspace_id}, {op.ref.slot}/{note})"
        body = f"request_id: {op.request_id}"
        if op.op in (Op.DELETE, Op.CLOSE) and op.payload.get("result"):
            body += "\nresult: " + " ".join(str(op.payload["result"]).split())
        self._must(["commit", "-q", "-m", subject, "-m", body], Reason.COMMIT_FAILED, repo=self.worktree,
                   config=IDENTITY_PAIRS(self.machine_id))
        return self._must(["rev-parse", "HEAD"], Reason.COMMIT_FAILED, repo=self.worktree).strip()

    def _push(self, commit: str) -> bool:
        """True when the commit is the tip now; False on a non-fast-forward (the caller replays)."""

        self._read_tip = None
        if self.board.local:
            # Through the worktree that has the branch checked out, never under it (``checked_out``).
            return advance(self._git, self.worktree, self.board.default_branch, commit, self._tip_sha or "")
        done = self._git(["push", "-q", "origin", f"HEAD:{self.board.default_branch}"], repo=self.worktree)
        if done.returncode == 0:
            return True
        if any(marker in str(done.stderr) for marker in _NON_FAST_FORWARD):
            return False
        raise WorkRefused(Reason.PUSH_REFUSED, _tail(done.stderr))

    # ── the whole path ───────────────────────────────────────────────────

    def _receipt(self, op: RowOp, commit: str | None, *, replays: int, pushed: bool, replayed: bool) -> Receipt:
        receipt = Receipt(op.ref, op.op, op.who, op.request_id, commit, replays, pushed, replayed,
                          f"work.row_{op.op.value}")
        receipts.emit(receipt.kind, **{k: v for k, v in receipt.wire().items() if k != "kind"},
                      workspace_id=self.board.workspace_id)
        return receipt

    def _replay_receipt(self, op: RowOp, hit: tuple[str, str], replays: int) -> Receipt:
        words = hit[1].split()
        ref = replace(op.ref, id=words[2]) if len(words) > 2 and words[0] == "work:" else op.ref
        return self._receipt(replace(op, ref=ref), hit[0], replays=replays, pushed=not self.board.local,
                             replayed=True)

    def _chat_turns(self, op: RowOp) -> list[str]:
        """``chat_turns_appended``: ``payload.appends`` / ``payload.files`` under the root, and each of
        ``payload.remove`` (a folder relative to the root) ``git rm``'d — machine-written logs, never rows."""

        written = self._write_files(op.payload.get("files") or {}) + self._append_files(op.payload.get("appends") or {})
        for relative in op.payload.get("remove") or []:
            target = PurePosixPath(self.brain_root, str(relative))
            if ".." in target.parts or target.is_absolute():
                raise WorkRefused(Reason.INVALID, f"payload remove {relative!r} leaves the root")
            if (self.worktree / target).exists():
                self._must(["rm", "-r", "-q", "--", target.as_posix()], Reason.COMMIT_FAILED, repo=self.worktree)
                written.append(target.as_posix())
        return written

    def _edit(self, op: RowOp) -> list[str]:
        if op.op is Op.CHAT_TURNS_APPENDED:
            return self._chat_turns(op)
        if op.op is Op.APPEND:
            return self._append(op)
        if op.op is Op.CLOSE:
            return self._close(op)
        return self._bulk_delete(op) if op.op is Op.DELETE and "ids" in op.payload else self._line_edit(op)

    def _validate(self, op: RowOp) -> None:
        if not REQUEST_ID.match(op.request_id):
            raise WorkRefused(Reason.INVALID, "request_id is [A-Za-z0-9_.:-]{1,200}")
        if op.ref.slot != self.board.slot:
            raise WorkRefused(Reason.INVALID, "the op's slot is not this writer's board")

    def apply(self, op: RowOp) -> Receipt:
        """Steps 0–9 for one row operation; a typed :class:`WorkRefused` on every failure branch."""

        self._validate(op)
        self._qa_fence(self._clone())
        with self.admitted():
            return self._apply(op)

    def _refuse_task_defects(self, changed: list[str]) -> None:
        """Refuse an edit whose CHANGED rows break the task rules, before the commit, the worktree put back to its
        tip (RT-QUEUE-TASK-RULES-AT-WRITE; :func:`agent_runtime.work.boards.work_store.tasks.write_task_defects`)."""

        written: dict[str, tuple[str, str]] = {}
        for note in changed:
            path = self.worktree / note
            if not path.is_file():
                continue
            prior = self._git(["show", f"HEAD:{note}"], repo=self.worktree)
            written[note] = (prior.stdout if prior.returncode == 0 else "", path.read_bytes().decode("utf-8"))
        brain = [row for row in board_rows(replace(self.board, read_root=self.worktree)) if row.ref.note not in written]
        # MUTATION: read ``sibling_rows`` raw (the board's own brain kept as its sibling) and
        # test_a_launcher_board_close_without_hermes_beside_it_leaves_the_task_open reddens (TWO TASKS).
        siblings, visible, _ = self._siblings()
        defects = write_task_defects(written, brain, [row for rows in siblings.values() for row in rows],
                                     siblings_visible=visible)
        if defects:
            self._reset_to_tip()
            self._git(["clean", "-fdq"], repo=self.worktree)
            raise WorkRefused(Reason.GRAMMAR_INVALID, "the write breaks the task rules: " + "; ".join(defects))

    def _apply(self, op: RowOp) -> Receipt:
        tips: list[str] = []
        for replays in range(self._budget):
            self.sync()
            hit = self._replayed(op.request_id)
            if hit is not None:
                return self._replay_receipt(op, hit, replays)
            changed = self._edit(op)
            if not changed:
                return self._receipt(op, None, replays=replays, pushed=False, replayed=False)
            self._refuse_task_defects(changed)
            commit = self._commit(op, changed)
            if self._push(commit):
                return self._receipt(op, commit, replays=replays, pushed=not self.board.local, replayed=False)
            tips.append(self._tip_sha or "")
        raise WorkRefused(Reason.PUSH_CONTENDED, "tips seen: " + ",".join(tips))

    # ── reads of the history ─────────────────────────────────────────────

    def history(self, ref: RowRef) -> dict[str, Any] | None:
        """The last commit at the tip that changed the count of ``<ID>`` in the note — a gone row's ending."""

        done = self._git(["log", "-n", "1", "--format=%H%n%ct%n%B", f"-S`{ref.id}`", self.tip, "--", ref.note],
                         repo=self.worktree)
        lines = str(done.stdout or "").strip("\n").split("\n") if done.returncode == 0 else []
        if len(lines) < 3 or not lines[0]:
            return None
        return {"commit": lines[0], "at": int(lines[1]), "subject": lines[2], "body": "\n".join(lines[3:]).strip()}

    def note_committed_at(self, note: str) -> int | None:
        """The last commit time at the tip for a single note or folder."""

        return self.note_commit_times([note])[note]

    def note_commit_times(self, notes: Iterable[str]) -> dict[str, int | None]:
        """Path-limited commit times, remembered per worktree and pinned tip."""

        requested = set(notes)
        if not requested:
            return {}
        tip = self._tip_commit()
        if tip is None:
            return {note: self._log_committed_at(note) for note in requested}
        key = str(self.worktree)
        with _COMMITTED_AT_LOCK:
            seen_tip, times = _COMMITTED_AT.get(key, (tip, {}))
            if seen_tip == tip and requested <= times.keys():
                return {note: times[note] for note in requested}
            times = dict(times)
        if seen_tip != tip:
            times = self._advanced(seen_tip, tip, times) or {}
        missing = requested - times.keys()
        directory = Path(self.board.brain_dir).as_posix() if self.board.brain_dir else None
        # The single-path door accepts Git pathspecs. Preserve its semantics for unusual filenames
        # containing wildcards, escape characters or leading pathspec magic.
        batch = {note for note in missing if _literal_history_path(note) and directory and
                 (directory == "." or note == directory or note.startswith(directory + "/"))}
        if len(batch) > 1:
            git = partial(self._run, repo=self.worktree, config=_REPO_CONFIG, text=False, timeout=120)
            times.update(batch_note_times(git, tip, directory, batch) or {})
        for note in missing - times.keys():
            times[note] = self._log_committed_at(note, tip)
        with _COMMITTED_AT_LOCK:
            current_tip, current = _COMMITTED_AT.get(key, (tip, {}))
            if current_tip == tip:
                current.update(times)
                _COMMITTED_AT[key] = (tip, current)
            elif current_tip == seen_tip:
                _COMMITTED_AT[key] = (tip, times)
        return {note: times[note] for note in requested}

    def _tip_commit(self) -> str | None:
        if self._read_tip is None:
            done = self._git(["rev-parse", "-q", "--verify", f"{self.tip}^{{commit}}"], repo=self.worktree)
            self._read_tip = str(done.stdout or "").strip() if done.returncode == 0 else ""
        return self._read_tip or None

    def _log_committed_at(self, note: str, tip: str | None = None) -> int | None:
        done = self._git(["log", "-n", "1", "--format=%ct", tip or self.tip, "--", note], repo=self.worktree)
        value = str(done.stdout or "").strip() if done.returncode == 0 else ""
        return int(value) if value.isdigit() else None

    def _advanced(self, old: str, new: str, times: dict[str, int | None]) -> dict[str, int | None] | None:
        """``times`` (read at ``old``) as they read at ``new``, or None when that cannot be said exactly.

        Exact only when ``new`` descends from ``old`` through at most :data:`ADVANCE_LIMIT` commits none of
        which is a merge: then ``git log -n 1 new -- P`` is the newest of those commits that touched P, or
        else the answer at ``old``. Renames are listed as a delete and an add (``--no-renames``), as the
        path-limited log sees them; a quoted path (a name git will not print plain) gives up."""

        if self._git(["merge-base", "--is-ancestor", old, new], repo=self.worktree).returncode != 0:
            return None
        done = self._git(["log", "--no-renames", "--name-only", "--format=%x00%P%x00%ct", "-n",
                          str(ADVANCE_LIMIT + 1), f"{old}..{new}"], repo=self.worktree, config=("core.quotePath=false",))
        if done.returncode != 0:
            return None
        out = {note: stamp for note, stamp in times.items() if _literal_history_path(note)}
        left = set(out)
        commits = 0
        ct: int | None = None
        for line in str(done.stdout or "").split("\n"):
            if line.startswith("\0"):
                _, parents, stamp = line.split("\0")
                commits += 1
                if commits > ADVANCE_LIMIT or len(parents.split()) > 1 or not stamp.isdigit():
                    return None
                ct = int(stamp)
                continue
            if not line:
                continue
            if line.startswith('"'):
                return None
            for note in [n for n in left if n == "." or line == n or line.startswith(n.rstrip("/") + "/")]:
                out[note] = ct
                left.discard(note)
        return out

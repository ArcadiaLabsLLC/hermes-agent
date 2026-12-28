"""The Work writer — one reviewed operation set per commit, in hermes's own worktree, pushed fast-forward (plan §5).

Every write is a :class:`RowOp` resolved by ID with any reviewed steps prepared after sync (``grammar.apply``); no
textual merge, ``rebase``, ``pull`` or ``stash`` ever runs. Steps, in the §5 table's numbering:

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
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, tzinfo
from pathlib import Path, PurePosixPath
from typing import Any

from agent_runtime.vocabulary import write_text_atomic
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.board import Board, RowTargets, board_rows, ids_in_brain, notes
from agent_runtime.work.boards.work_store.checked_out import advance
from agent_runtime.work.boards.work_store.close_step import brain_of_folder, brain_siblings, close_and_step
from agent_runtime.work.boards.work_store.commit_times import NoteCommitTimes
from agent_runtime.work.boards.work_store.brain_skeleton import IDENTITY_PAIRS
from agent_runtime.work.boards.work_store.grammar import Claim, Op, Row, RowRef, apply as apply_line, find, is_queue, local_day, parse_note, row_defects
from agent_runtime.work.boards.work_store.models import OPERATOR
from agent_runtime.work.boards.work_store.queue_notes import is_note_file
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.sibling_queues import sibling_rows
from agent_runtime.work.boards.work_store.tasks import BRAIN_QUEUE_DIRS, write_task_defects
from agent_runtime.work.boards.work_store.wake import OWN_BRAIN
from agent_runtime.work.boards.work_store.worktrees import WorktreeKeeper, _tail

__layer__ = "stores"
__all__ = ["OPERATOR", "REPLAY_BUDGET", "Receipt", "RowOp", "Writer"]

REPLAY_BUDGET = 8
#: A repeated request is looked for in this many of the newest commits. A client repeats one whose answer it lost, within
#: minutes; the busiest board's repository gains some 300 commits a day, so this is two weeks. Past it a
#: row's own guards refuse a second write; a second ``start`` would file its task again.
REQUESTS_WITHIN = 5000
REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")


@dataclass(frozen=True)
class RowOp:
    ref: RowRef
    op: Op
    who: str
    request_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    review: Callable[[], list[RowOp]] | None = None
    intent: str = ""
    affected: tuple[RowRef, ...] = ()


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
    affected: tuple[RowRef, ...] = ()

    def wire(self) -> dict[str, Any]:
        return {"kind": self.kind, "ref": {"slot": self.ref.slot, "note": self.ref.note, "id": self.ref.id},
                "op": self.op.value, "who": self.who, "request_id": self.request_id, "commit": self.commit,
                "replays": self.replays, "pushed": self.pushed, "replayed": self.replayed}


# ── step 5: the precondition each op needs, as a table ──────────────────────


def _holder_or_operator(op: RowOp, row: Row) -> None:
    # The holder is named with or without the claim's place: ``persona:<id>`` writes a row claimed
    # ``persona:<id> on <machine>`` (an agent's claim names its machine, owner ruling 2026-12-20).
    if row.taken is not None and op.who != OPERATOR and Claim("", op.who).claimant != row.taken.claimant:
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
    """SET_STATUS / DELETE / ASSIGN / SET_SKILLS: the row exists; a taken row answers only its holder or the operator."""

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
    Op.ANSWER: _present,
    Op.CLOSE: _present,
}


class Writer(WorktreeKeeper, NoteCommitTimes):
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
        to_write: Callable[[Board], Board] | None = None,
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
        #: Asked before each write which board it goes to now (``left_board.board_to_write``); None keeps ``board``.
        self._to_write = to_write
        self._tip_sha: str | None = None
        #: The clone's git common dir, read once per Writer (the worktree token and the worktree check share it).
        self._clone_common: str | None = None
        #: The worktree's ``HEAD`` as the commit-time reads resolved it; forgotten by ``sync``.
        self._read_tip: str | None = None

    # ── step 4: idempotency ──────────────────────────────────────────────

    def _replayed(self, request_id: str, intent: str = "") -> tuple[str, str] | None:
        pattern = "^request_id: " + request_id.replace(".", "\\.") + "$"
        older = self._git(["rev-list", "-n", "1", f"--skip={REQUESTS_WITHIN}", "HEAD"], repo=self.worktree)
        bound = [f"^{commit}" for commit in str(older.stdout or "").split()]
        # MUTATION: leave the bound out and test_a_repeated_request_is_looked_for_in_the_newest_commits reddens.
        out = self._git(["log", "-n", "1", "-E", f"--grep={pattern}", "--format=%H%n%s%n%b", "HEAD", *bound],
                        repo=self.worktree)
        lines = str(out.stdout or "").splitlines() if out.returncode == 0 else []
        if lines and intent and f"work_intent: {intent}" not in lines[2:]:
            raise WorkRefused(Reason.CONFLICT)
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
            write_text_atomic(self.worktree / target, str(body))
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
            write_text_atomic(path, text + ("" if text.endswith("\n") or not text else "\n") + str(body))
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
        write_text_atomic(path, text + ("" if text.endswith("\n") or not text else "\n") + body)
        return [op.ref.note, *written]

    def _bulk_delete(self, op: RowOp) -> list[str]:
        """DELETE with ``payload.ids``: every named row gone from the note in one commit (the move out)."""

        path, text, rows = self._note_rows(op.ref)
        ids = [str(i) for i in op.payload["ids"]]
        for row_id in ids:
            _present(replace(op, ref=replace(op.ref, id=row_id)), find(rows, row_id))
        drop = {row.line_no - 1 for row in rows if row.ref.id in ids}
        kept = [line for i, line in enumerate(text.split("\n")) if i not in drop]
        write_text_atomic(path, "\n".join(kept))
        return [op.ref.note] if drop else []

    def _line_edit(self, op: RowOp) -> list[str]:
        path, text, rows = self._note_rows(op.ref)
        # A fetch or a lost push can introduce a duplicate after execution admission.
        # Recheck the entire board for claims on each synchronized attempt.
        if op.op is Op.CLAIM:
            rows = board_rows(replace(self.board, read_root=self.worktree))
        row = RowTargets(rows).resolve(op.ref.slot, op.ref.id, note=op.ref.note)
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
        write_text_atomic(path, updated)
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
        row = RowTargets(rows).resolve(op.ref.slot, op.ref.id, note=op.ref.note)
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
            write_text_atomic(archive, archive_text)
            changed.append(archive.relative_to(self.worktree).as_posix())
        for note, note_text in sorted(done.texts.items()):
            if note_text != texts[note]:
                write_text_atomic(note, note_text)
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
        if op.intent:
            body += f"\nwork_intent: {op.intent}"
        if op.intent and op.affected:
            body += "\nwork_rows: " + json.dumps([ref.items() for ref in op.affected], separators=(",", ":"))
        if op.op in (Op.DELETE, Op.CLOSE) and op.payload.get("result"):
            body += "\nresult: " + " ".join(str(op.payload["result"]).split())
        self._must(["commit", "-q", "-m", subject, "-m", body], Reason.COMMIT_FAILED, repo=self.worktree,
                   config=IDENTITY_PAIRS(self.machine_id))
        commit, at = self._must(["log", "-1", "--format=%H %ct"], Reason.COMMIT_FAILED, repo=self.worktree).split()
        self._keep_own(self._tip_sha or "", commit, int(at), changed)
        self._read_tip = commit
        return commit

    def _push(self, commit: str) -> bool:
        """True when the commit is the tip now; False on a non-fast-forward (the caller replays)."""

        if self.board.local:
            # Through the worktree that has the branch checked out, never under it (``checked_out``).
            return advance(self._git, self.worktree, self.board.default_branch, commit, self._tip_sha or "")
        done = self._git(["push", "-q", "origin", f"HEAD:{self.board.default_branch}"], repo=self.worktree)
        if done.returncode == 0:
            return True
        from agent_runtime.realm_git import _push_was_rejected
        if _push_was_rejected(str(done.stderr)):
            return False
        raise WorkRefused(Reason.PUSH_REFUSED, _tail(done.stderr))

    # ── the whole path ───────────────────────────────────────────────────

    def _receipt(self, op: RowOp, commit: str | None, *, replays: int, pushed: bool, replayed: bool) -> Receipt:
        receipt = Receipt(op.ref, op.op, op.who, op.request_id, commit, replays, pushed, replayed,
                          f"work.row_{op.op.value}", op.affected)
        receipts.emit(receipt.kind, **{k: v for k, v in receipt.wire().items() if k != "kind"},
                      workspace_id=self.board.workspace_id)
        return receipt

    def _replay_receipt(self, op: RowOp, hit: tuple[str, str], replays: int) -> Receipt:
        words = hit[1].split()
        ref = replace(op.ref, id=words[2]) if len(words) > 2 and words[0] == "work:" else op.ref
        if op.intent and op.review:
            message = self._must(["show", "-s", "--format=%b", hit[0]], Reason.COMMIT_FAILED, repo=self.worktree)
            encoded = next((line[11:] for line in message.splitlines() if line.startswith("work_rows: ")), "[]")
            refs = [RowRef.of(item) for item in json.loads(encoded)]
            if any(item is None or item.slot != op.ref.slot for item in refs):
                raise WorkRefused(Reason.CONFLICT)
            op = replace(op, affected=tuple(refs))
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
        if self._to_write is not None and (now := self._to_write(self.board)) is not self.board:
            self.board, self._worktree, self._clone_common = now, None, None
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
            hit = self._replayed(op.request_id, op.intent) if op.intent else self._replayed(op.request_id)
            if hit is not None:
                return self._replay_receipt(op, hit, replays)
            if op.review is not None:
                # Materialize and verify the entire decision on each synchronized tip, before any edit.
                operations = op.review()
                op = replace(op, affected=tuple(dict.fromkeys(step.ref for step in operations)))
                try:
                    changed = list(dict.fromkeys(path for step in operations for path in self._edit(step)))
                except Exception:
                    self._reset()
                    raise
            else:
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



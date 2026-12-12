"""A note's last commit time per worktree and tip: remembered, advanced from the new commits, read cold past a limit."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterable
from functools import partial
from pathlib import Path, PurePosixPath

from agent_runtime.vocabulary import register_process_state
from agent_runtime.work.boards.work_store.note_history import batch_note_times
from agent_runtime.work.boards.work_store.worktrees import _REPO_CONFIG

__layer__ = "stores"
__all__ = ["ADVANCE_LIMIT", "NoteCommitTimes"]

#: A note's last commit time at a tip never changes, so it is remembered per worktree: ``worktree -> (tip sha,
#: {note: commit time})``. A list at an unmoved tip asks git one ``rev-parse``; a tip that moved fast-forward by
#: plain commits is advanced from one ``log`` of the new commits (RT-WORK-LIST-SYNC-SERIAL-BOARDS: the per-note
#: ``git log`` was ~half of a 960-row, four-board list).
_COMMITTED_AT: dict[str, tuple[str, dict[str, int | None]]] = {}

_COMMITTED_AT_LOCK = threading.Lock()


def _reset_committed_at() -> None:
    with _COMMITTED_AT_LOCK:
        _COMMITTED_AT.clear()


register_process_state(__name__, _reset_committed_at, holds=("_COMMITTED_AT",))

#: Past this many new commits the remembered times are dropped and read cold.
ADVANCE_LIMIT = 400


def _literal_history_path(note: str) -> bool:
    """A Git pathspec whose changed filenames can be matched byte-for-byte."""

    return (note == PurePosixPath(note).as_posix() and not note.startswith(":")
            and not any(mark in note for mark in "*?[\\") and not os.environ.get("GIT_ICASE_PATHSPECS"))


class NoteCommitTimes:
    """Path-limited commit times of a board's notes, remembered per worktree and pinned tip (RT-WORK-LIST-SYNC-SERIAL-BOARDS)."""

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

"""A note's last commit time, known per worktree and commit. A read answers what is known now and never waits; the rest
is worked out in the background and kept on disk.

Reading them cold walks the whole history (16 s over 78,000 commits), so a new commit's are carried over from an earlier
one's (``note_history.advanced_note_times``). The file, ``<work>/<workspace>/commit_times/<worktree>.json``, holds the last
:data:`COMMITS_KEPT` commits' and may be deleted at any time.
"""

from __future__ import annotations

import contextvars
import logging
import os
import threading
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path, PurePosixPath

from agent_runtime.vocabulary import read_json_dict, register_process_state, write_json_atomic
from agent_runtime.work.boards.work_store.note_history import advanced_note_times, batch_note_times
from agent_runtime.work.boards.work_store.worktrees import _REPO_CONFIG
from agent_runtime.work.locations import work_workspace_dir

__layer__ = "stores"
__all__ = ["COMMITS_KEPT", "NoteCommitTimes"]

logger = logging.getLogger(__name__)

COMMITS_KEPT = 3
Times = dict[str, int | None]
#: ``worktree -> {commit: {note: time}}``, the newest commit last. A note's time at a commit never changes.
_KNOWN: dict[str, dict[str, Times]] = {}
#: ``worktree -> the reads asked for`` while its one background thread runs.
_ASKED: dict[str, list[tuple[str, set[str], Callable[[], None]]]] = {}
_LOCK = threading.Lock()


def _reset() -> None:
    with _LOCK:
        _KNOWN.clear()


register_process_state(__name__, _reset, holds=("_KNOWN",))


def _literal_history_path(note: str) -> bool:
    """A Git pathspec whose changed filenames can be matched byte-for-byte."""

    return (note == PurePosixPath(note).as_posix() and not note.startswith(":")
            and not any(mark in note for mark in "*?[\\") and not os.environ.get("GIT_ICASE_PATHSPECS"))


class NoteCommitTimes:
    """The commit times of a board's notes at its worktree's ``HEAD`` (RT-WORK-LIST-SYNC-SERIAL-BOARDS)."""

    def note_committed_at(self, note: str) -> int | None:
        """The last commit time of one note or folder, None while it is not known."""

        return self.note_commit_times([note]).get(note)

    def note_commit_times(self, notes: Iterable[str]) -> Times:
        """The times known now of ``notes``; one not worked out yet is left out. No history is read."""

        known = self._known().get(self._head() or "", {})
        return {note: known[note] for note in notes if note in known}

    def work_out_times(self, notes: Iterable[str], then: Callable[[], None]) -> None:
        """Work out the times of ``notes`` in the background, one read at a time per worktree, and call ``then``."""

        key, head = str(self.worktree), self._head()
        if head is None:
            return
        with _LOCK:
            running = key in _ASKED
            _ASKED.setdefault(key, []).append((head, set(notes), then))
        if not running:
            run = partial(contextvars.copy_context().run, self._work_out, key)
            threading.Thread(target=run, name="work-note-times", daemon=True).start()

    def _work_out(self, key: str) -> None:
        while True:
            with _LOCK:
                if not _ASKED[key]:
                    del _ASKED[key]
                    return
                head, notes, then = _ASKED[key].pop(0)
            try:
                if missing := notes - self._known().get(head, {}).keys():
                    self._keep(head, self._read_times(head, missing))
                    then()
                    self.tell("times")
            except Exception:
                logger.warning("commit times of %s were not read", key, exc_info=True)

    def _head(self) -> str | None:
        if self._read_tip is None:
            done = self._git(["rev-parse", "-q", "--verify", "HEAD^{commit}"], repo=self.worktree)
            self._read_tip = str(done.stdout or "").strip() if done.returncode == 0 else ""
        return self._read_tip or None

    @property
    def _times_file(self) -> Path:
        return work_workspace_dir(self.board.workspace_id) / "commit_times" / f"{self.worktree.name}.json"

    def _known(self) -> dict[str, Times]:
        key = str(self.worktree)
        with _LOCK:
            if key not in _KNOWN:
                held = read_json_dict(self._times_file) or {}
                _KNOWN[key] = {commit: times for commit, times in held.items() if isinstance(times, dict)}
            return dict(_KNOWN[key])

    def _keep(self, commit: str, times: Times) -> None:
        self._known()
        with _LOCK:
            commits = _KNOWN[str(self.worktree)]
            kept = {**commits, commit: {**commits.pop(commit, {}), **times}}
            _KNOWN[str(self.worktree)] = kept = dict(list(kept.items())[-COMMITS_KEPT:])
            self._times_file.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(self._times_file, kept)

    def _keep_own(self, parent: str, commit: str, at: int, changed: Iterable[str]) -> None:
        """This writer's own commit over ``parent``: the files it changed and their folders have its time, the rest what
        they had, so a write leaves no time unknown."""

        if held := self._known().get(parent):
            moved = {str(up) for path in changed for up in (PurePosixPath(path), *PurePosixPath(path).parents)}
            self._keep(commit, {**{note: at if note in moved else was for note, was in held.items()},
                                **{path: at for path in changed}})

    def _read_times(self, head: str, notes: set[str]) -> Times:
        directory = Path(self.board.brain_dir).as_posix() if self.board.brain_dir else None
        # The single-path door accepts Git pathspecs. Preserve its semantics for unusual filenames
        # containing wildcards, escape characters or leading pathspec magic.
        batch = {note for note in notes if _literal_history_path(note) and directory and
                 (directory == "." or note == directory or note.startswith(directory + "/"))}
        times: Times = {}
        if batch:
            git = partial(self._run, repo=self.worktree, config=_REPO_CONFIG, text=False, timeout=120)
            if earlier := [item for item in self._known().items() if item[0] != head]:
                times = advanced_note_times(git, *earlier[-1], head, directory, batch) or {}
            times = times or batch_note_times(git, head, directory, batch) or {}
        for note in notes - times.keys():
            done = self._git(["log", "-n", "1", "--format=%ct", head, "--", note], repo=self.worktree)
            value = str(done.stdout or "").strip() if done.returncode == 0 else ""
            times[note] = int(value) if value.isdigit() else None
        return times

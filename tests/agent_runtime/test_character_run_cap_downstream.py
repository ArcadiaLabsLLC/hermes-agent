"""Hermes itself caps how many character generations run at once (RT-PKG-THE-SERVE-REFUSES-A-THIRD-CHARACTER-RUN).

The cap is one process-wide slot table taken inside the draft's generation lock, so an RPC's run and an agent's
run from a chat turn count alike; a run past it is refused ``characters_busy`` naming the cap only.
"""

from __future__ import annotations

import threading

import pytest

from agent_runtime.characters import CharactersBusy
from agent_runtime.characters.charsheet import draft_lock


def _hold(started: threading.Event, release: threading.Event) -> threading.Thread:
    def run() -> None:
        with draft_lock.character_run_slot():
            started.set()
            release.wait(10)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert started.wait(10)
    return thread


def test_a_run_past_the_cap_is_refused_and_a_freed_slot_admits_the_next(monkeypatch):
    """KILLING MUTATION: drop the cap refusal in ``character_run_slot`` -> the third run is admitted, red."""
    monkeypatch.setattr(draft_lock, "_RUNS", {})
    monkeypatch.setattr(draft_lock, "CHARACTER_RUNS_CAP", 2)
    first, second = threading.Event(), threading.Event()
    release_first, release_second = threading.Event(), threading.Event()
    one = _hold(first, release_first)
    two = _hold(second, release_second)

    with pytest.raises(CharactersBusy) as refused:
        with draft_lock.character_run_slot():
            pass
    assert (refused.value.code, refused.value.safe_details) == ("characters_busy", {"cap": 2})

    release_first.set()
    one.join(10)
    with draft_lock.character_run_slot():
        with draft_lock.character_run_slot():  # the same thread re-enters its own slot
            assert len(draft_lock._RUNS) == 2
    release_second.set()
    two.join(10)
    assert draft_lock._RUNS == {}


def test_every_draft_generation_takes_a_slot(monkeypatch, tmp_path):
    """The cap lives in the draft's own generation lock, so a run an agent starts from a chat turn counts too.
    KILLING MUTATION: drop ``character_run_slot()`` from ``CharacterDraft.generation_lock`` -> admitted, red."""
    from types import SimpleNamespace

    from agent_runtime.characters import CharacterDraft

    monkeypatch.setattr(draft_lock, "_RUNS", {})
    monkeypatch.setattr(draft_lock, "CHARACTER_RUNS_CAP", 0)
    with pytest.raises(CharactersBusy):
        with CharacterDraft.generation_lock(SimpleNamespace(directory=tmp_path, id="d1"), "rows"):
            pass
    assert not (tmp_path / draft_lock.LOCK_FILENAME).exists()  # the per-draft lock is let go with it

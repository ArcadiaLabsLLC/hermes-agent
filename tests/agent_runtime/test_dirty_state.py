from __future__ import annotations

import subprocess


from hermes_cli.harness_parts.status.dirty import build_dirty_state
from types import SimpleNamespace

Task = SimpleNamespace


def test_dirty_state_reports_runtime_temp_state(monkeypatch):
    monkeypatch.setattr("hermes_cli.harness_parts.status.dirty.repo_dirty_states", lambda repos: [])
    state = build_dirty_state(repos=[])

    assert state["dirty"] is False
    assert "open_tasks" not in state["runtime"]
    assert "stage47_temp_open_tasks" not in state["runtime"]
    assert state["summary"] == "clean"


def test_git_dirty_state_never_writes_the_index_it_reads(tmp_path, monkeypatch):
    """The probe is a read: it must not take ``index.lock`` to refresh the index.

    A plain ``git status`` rewrites a stale index opportunistically, which takes the
    checkout's lock and blocks a concurrent commit (git-audit 2026-10-10). The
    conftest sets ``GIT_OPTIONAL_LOCKS=0`` for test processes only, so it is removed
    here to prove the flag the production call carries itself.
    """
    import os

    from hermes_cli.harness_parts.status.dirty import _git_dirty_state

    monkeypatch.delenv("GIT_OPTIONAL_LOCKS", raising=False)

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("x", encoding="utf-8")
    git("add", "tracked.txt")
    git("commit", "-q", "-m", "seed")
    index = tmp_path / ".git" / "index"
    stamp = index.stat().st_mtime + 100
    os.utime(tracked, (stamp, stamp))  # same bytes, stale stat cache: status would refresh
    before = index.stat().st_mtime_ns

    state = _git_dirty_state(label="probe", root=tmp_path)

    assert state["dirty"] is False
    assert index.stat().st_mtime_ns == before

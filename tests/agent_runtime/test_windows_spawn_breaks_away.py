"""The launcher relaunch outlives its parent's job through upstream's one detach rule.

``relaunch.spawn_detached`` goes through ``_subprocess_compat.popen_detached`` (upstream 4440b3e345):
a new session on POSIX; on Windows ``CREATE_BREAKAWAY_FROM_JOB`` first and, when the parent's job
refuses it (ERROR_ACCESS_DENIED), a spawn inside the job. The fork's own ``popen_breaking_away``
(review w1118a.57 D10) was the same rule and left at FH-FOOT-DETACHED-SPAWN-USES-UPSTREAMS-POPEN.
Built on Linux with a faked ``Popen``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.launcher_supervision import relaunch
from hermes_cli import _subprocess_compat

BREAKAWAY = 0x01000000


class _FakePopen:
    """Records each spawn's kwargs; refuses the breakaway bit when ``refuse`` is set."""

    def __init__(self, refuse: BaseException | None = None) -> None:
        self.refuse = refuse
        self.calls: list[dict] = []

    def __call__(self, argv, **kwargs):
        self.calls.append(kwargs)
        if self.refuse is not None and kwargs.get("creationflags", 0) & BREAKAWAY:
            raise self.refuse
        return SimpleNamespace(pid=4242, argv=argv, kwargs=kwargs, wait=lambda: 0)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(_subprocess_compat, "IS_WINDOWS", True)


def _flags(popen: _FakePopen) -> list[int]:
    return [call.get("creationflags", 0) for call in popen.calls]


def test_the_relaunch_breaks_away_when_the_job_allows_it(monkeypatch, windows):
    popen = _FakePopen()
    monkeypatch.setattr(_subprocess_compat.subprocess, "Popen", popen)
    assert relaunch.spawn_detached(["launcher"], {}).pid == 4242
    assert _flags(popen) == [_subprocess_compat.windows_detach_flags()]
    assert _flags(popen)[0] & BREAKAWAY


def test_a_refused_breakaway_relaunches_inside_the_job(monkeypatch, windows):
    refused = PermissionError(13, "Access is denied")
    refused.winerror = 5  # ERROR_ACCESS_DENIED, as CreateProcess reports it (set by hand off Windows)
    popen = _FakePopen(refuse=refused)
    monkeypatch.setattr(_subprocess_compat.subprocess, "Popen", popen)
    assert relaunch.spawn_detached(["launcher"], {}).pid == 4242
    assert _flags(popen) == [_subprocess_compat.windows_detach_flags(),
                             _subprocess_compat.windows_detach_flags_without_breakaway()]


def test_any_other_spawn_failure_is_not_retried_and_reads_as_no_pid(monkeypatch, windows):
    popen = _FakePopen(refuse=FileNotFoundError(2, "no such program"))
    monkeypatch.setattr(_subprocess_compat.subprocess, "Popen", popen)
    assert relaunch.spawn_detached(["launcher"], {}) is None
    assert len(popen.calls) == 1


def test_off_windows_the_relaunch_starts_a_new_session(monkeypatch):
    monkeypatch.setattr(_subprocess_compat, "IS_WINDOWS", False)
    popen = _FakePopen()
    monkeypatch.setattr(_subprocess_compat.subprocess, "Popen", popen)
    assert relaunch.spawn_detached(["launcher"], {"HERMES_HOME": "x", "PATH": "p"}).pid == 4242
    (call,) = popen.calls
    assert call["start_new_session"] is True and "creationflags" not in call
    assert "HERMES_HOME" not in call["env"]

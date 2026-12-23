"""``RT-NEW-TURN-WAITS-ON-ANOTHER-AGENTS-MODEL-CALL``: one agent's slow reply does not freeze another's turn.

Seen live 2026-11-12 (Eternia lane w1112b-turn5, hermes b2d9d99738): a message to one agent sat in
"Thinking" for as long as ANOTHER agent had a model call in flight — the waiting turns' ``phases`` read
``write_ahead`` 317 ms → ``agent_ready`` 125 793 ms, 87 → 80 743 ms and 142 811 ms, each ending when the
other agent's held call returned.

The process ``HOME`` gate lets runs wanting the same ``HOME`` hold it together.

Killing mutations: ``_ProcessHomeGate.hold`` admits a top-level run only when nobody holds → the side-by-side
test red; it admits any value (``or True``) → "a run saw another profile's HOME"; the line drops its place check
→ "…jumped the line"; the nested branch skips its wait → "…while another run was still inside";
``_holds_anything`` answers ``home_dir.exists()`` → the empty-home test red.
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import ProfileRunnerError
from agent_runtime.turn_run.profile_runner.workdir import _posix_process_home

pytestmark = [pytest.mark.timeout(180), pytest.mark.skipif(os.name == "nt", reason="HOME is not written on Windows")]
_WAIT = 20.0


# ── the gate itself: what still waits, and that HOME never crosses ──────────────────────────────


def _profile(tmp_path, name: str, *, with_home: bool, empty_home: bool = False) -> SimpleNamespace:
    """A profile; ``with_home`` gives it a ``home/`` holding a file (what ``~`` would find)."""

    root = tmp_path / "profiles" / name
    (root / "home").mkdir(parents=True) if with_home or empty_home else root.mkdir(parents=True)
    if with_home:
        (root / "home" / ".gitconfig").write_text("[user]\n", encoding="utf-8")
    return SimpleNamespace(profile_home=root)


def _on_a_thread(call) -> Future:
    """``call()`` on a daemon thread: one that waits for ever is a red here, and does not hold the process."""
    done: Future = Future()

    def _run():
        try:
            done.set_result(call())
        except BaseException as exc:  # the test reads it
            done.set_exception(exc)

    threading.Thread(target=_run, daemon=True).start()
    return done


class _Inside:
    """A run parked inside the gate on its own thread until ``leave``; ``home`` is the HOME it saw."""

    def __init__(self, binding, order: list | None = None, name: str = "") -> None:
        self.entered, self.leave, self.home, self.leaving = threading.Event(), threading.Event(), None, False

        def _run():
            with _posix_process_home(binding):
                self.home = os.environ.get("HOME")
                if order is not None:
                    order.append(name)
                self.entered.set()
                self.leave.wait(_WAIT * 4)  # longer than any wait below: a run let in late is a red, not a pass
                self.leaving = True

        self.run = _on_a_thread(_run)

    def out(self) -> None:
        self.leave.set()
        self.run.result(_WAIT)


def test_runs_that_write_no_home_stand_inside_together_and_home_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", "/the/process/home")
    first = _Inside(_profile(tmp_path, "a", with_home=False))
    assert first.entered.wait(_WAIT)
    second = _Inside(_profile(tmp_path, "b", with_home=False))
    assert second.entered.wait(_WAIT), "a second run that writes no HOME waited for the first"
    first.out(), second.out()
    assert (first.home, second.home, os.environ["HOME"]) == ("/the/process/home",) * 3


def test_an_empty_home_dir_writes_nothing_and_stands_beside_a_run_that_writes_none(tmp_path, monkeypatch):
    """Upstream's ``create_profile`` gives every new agent an EMPTY ``home/`` (ee38f8cf1b): nothing for ``~``."""

    monkeypatch.setenv("HOME", "/the/process/home")
    first = _Inside(_profile(tmp_path, "a", with_home=False))
    assert first.entered.wait(_WAIT)
    fresh = _Inside(_profile(tmp_path, "new-agent", with_home=False, empty_home=True))
    assert fresh.entered.wait(_WAIT), "a new agent's empty home/ made its run wait for another agent's"
    first.out(), fresh.out()
    assert (first.home, fresh.home, os.environ["HOME"]) == ("/the/process/home",) * 3


def test_a_run_never_sees_another_profiles_home_and_nobody_jumps_the_line(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", "/the/process/home")
    alpha, beta = _profile(tmp_path, "alpha", with_home=True), _profile(tmp_path, "beta", with_home=True)
    order: list[str] = []
    first = _Inside(alpha, order, "alpha-1")
    assert first.entered.wait(_WAIT)
    other = _Inside(beta, order, "beta")        # another HOME: waits for alpha to leave
    plain = _Inside(_profile(tmp_path, "plain", with_home=False), order, "plain")  # must not see alpha's HOME
    assert not other.entered.wait(0.5) and not plain.entered.is_set(), "a run saw another profile's HOME"
    late = _Inside(alpha, order, "alpha-2")     # the value in force, but beta is ahead of it in line
    assert not late.entered.wait(0.5), "a later run of the profile in force jumped the line"
    first.out()
    assert other.entered.wait(_WAIT)
    other.out()
    assert plain.entered.wait(_WAIT)
    plain.out()
    assert late.entered.wait(_WAIT)
    late.out()
    assert order == ["alpha-1", "beta", "plain", "alpha-2"]
    assert (first.home, other.home, plain.home, late.home) == (
        str(alpha.profile_home / "home"), str(beta.profile_home / "home"), "/the/process/home",
        str(alpha.profile_home / "home"))
    assert os.environ["HOME"] == "/the/process/home"


def test_a_nested_run_with_its_own_home_gets_home_to_itself_and_puts_the_outer_one_back(tmp_path, monkeypatch):
    """The old lock was reentrant; a nested run of another profile still writes its HOME — alone."""

    monkeypatch.setenv("HOME", "/the/process/home")
    beside = _Inside(_profile(tmp_path, "beside", with_home=False))
    assert beside.entered.wait(_WAIT)
    inner_home = _profile(tmp_path, "inner", with_home=True)
    seen: dict[str, object] = {}
    second_in, refused = threading.Event(), threading.Event()

    def _nested():
        with _posix_process_home(_profile(tmp_path, "outer", with_home=False)):
            assert second_in.wait(_WAIT)
            with _posix_process_home(inner_home):
                seen["beside_was_out"] = beside.leaving
                seen["inner"] = os.environ.get("HOME")
            seen["outer_again"] = os.environ.get("HOME")

    def _second_nested():
        with _posix_process_home(_profile(tmp_path, "outer-2", with_home=False)):
            second_in.set()
            while not _gate_is_being_taken():
                threading.Event().wait(0.01)
            try:
                with _posix_process_home(inner_home):
                    seen["second_entered"] = True
            except ProfileRunnerError:
                refused.set()

    nested = _on_a_thread(_nested)
    second = _on_a_thread(_second_nested)
    assert refused.wait(_WAIT), "two nested runs asking for HOME at once must not wait on each other for ever"
    second.result(_WAIT)
    assert "inner" not in seen, "the nested run wrote its HOME while another run was still inside"
    beside.out()
    nested.result(_WAIT)
    assert seen == {"beside_was_out": True, "inner": str(inner_home.profile_home / "home"),
                    "outer_again": "/the/process/home"}
    assert os.environ["HOME"] == "/the/process/home"


@pytest.mark.parametrize("named", [None, "/named/before"])
def test_the_real_home_stays_known_while_a_profiles_home_is_in_force(tmp_path, monkeypatch, named):
    from agent.file_safety import is_write_denied
    from hermes_constants import get_real_home

    real = str(tmp_path / "person")
    monkeypatch.setenv("HOME", real)
    monkeypatch.delenv("HERMES_REAL_HOME", raising=False)
    if named:
        monkeypatch.setenv("HERMES_REAL_HOME", named)
    before = {name: os.environ.get(name) for name in ("HOME", "HERMES_REAL_HOME")}

    def _known():  # asked by code outside the run
        return get_real_home(), is_write_denied(f"{named or real}/.ssh/authorized_keys")

    ada, bob = _profile(tmp_path, "ada", with_home=True), _profile(tmp_path, "bob", with_home=True)
    with _posix_process_home(ada):
        assert _known() == (named or real, True)
        with _posix_process_home(bob):
            assert (os.environ["HOME"], *_known()) == (str(bob.profile_home / "home"), named or real, True)
        assert (os.environ["HOME"], *_known()) == (str(ada.profile_home / "home"), named or real, True)
    assert {name: os.environ.get(name) for name in before} == before


def _gate_is_being_taken() -> bool:
    from agent_runtime.turn_run import workdir

    return workdir._PROCESS_HOME._sole_owner is not None

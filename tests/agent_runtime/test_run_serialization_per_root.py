"""Run-serialization S5: one run per chat ROOT — another root progresses while one waits.

Plan: ``docs/agent-runtime-harness/archive/run-serialization-retirement-2026-10-15.md`` S5.

The whole scope stack is entered as the session owner's turn enters it. Root A parks inside its
turn — the shape of a turn blocked on an operator approval — until root B's turn has
finished; root B is bound to a different profile, and each records the home and runtime
root it resolves while the other is bound.

Kill-mutation: in ``operator_turn_scopes.scopes`` replace
``root_run_lock(request.root_chat_session_id or request.tool_execution_scope_id)`` with
``root_run_lock(None)`` (every run shares one key, the old process-wide behaviour). Root
B then cannot start until root A gives up waiting, and the overlap test reds.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import AgentRunRequest, runtime_root_signal
from agent_runtime.chat_turn.engine.operator_turn_scopes import scopes
from agent_runtime.chat_turn.engine.profile_runner.status import _binding_for_profile
from hermes_constants import get_hermes_home

_WAIT = 20.0


@pytest.fixture
def two_profiles(tmp_path, monkeypatch):
    homes = {name: tmp_path / "profiles" / name for name in ("alpha", "beta")}
    for home in homes.values():
        home.mkdir(parents=True)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.profile_exists", lambda name: name in homes)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.get_profile_dir", lambda name: homes[name])
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.normalize_profile_name", lambda name: name)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "head"))
    return homes


def _run(profile: str, root: str, hook: dict, runtime_root: Path, errors: list) -> None:
    request = AgentRunRequest(profile=profile, user_message="hi", runtime_root=runtime_root,
                              root_chat_session_id=root, tool_execution_scope_id=root)
    try:
        with scopes(SimpleNamespace(request=request, binding=_binding_for_profile(profile))):
            hook.update(home=get_hermes_home(), root=runtime_root_signal(), env_home=os.environ.get("HERMES_HOME"))
            hook["run"]()
    except BaseException as exc:  # surfaced by the test
        errors.append(exc)


# POSIX too since 2026-11-12: neither profile has a ``home/``, so both pass the HOME gate together
# (``workdir._ProcessHomeGate``, RT-NEW-TURN-WAITS-ON-ANOTHER-AGENTS-MODEL-CALL). Profiles carrying
# DIFFERENT ``home/`` directories still take turns until the upstream home-hook door lands
# (RT-POSIX-TURNS-SERIALIZE-BEHIND); ``test_new_turn_not_held_by_another_agents_call.py`` pins both.
def test_another_root_finishes_while_one_root_waits(tmp_path, two_profiles):
    b_done = threading.Event()
    a_waiting = threading.Event()
    a_saw_b_finish: list[bool] = []

    def a_body():
        a_waiting.set()
        a_saw_b_finish.append(b_done.wait(_WAIT))  # the "approval wait"

    hooks = {"a": {"run": a_body}, "b": {"run": b_done.set}}
    errors: list = []
    a = threading.Thread(target=_run, args=("alpha", "root-a", hooks["a"], tmp_path / "rt-a", errors))
    a.start()
    assert a_waiting.wait(_WAIT)
    b = threading.Thread(target=_run, args=("beta", "root-b", hooks["b"], tmp_path / "rt-b", errors))
    b.start()
    b.join(_WAIT * 2)
    a.join(_WAIT * 2)
    assert not errors, errors
    assert a_saw_b_finish == [True], "root B could not run while root A was parked in its turn"
    for key, profile in (("a", "alpha"), ("b", "beta")):
        seen = hooks[key]
        assert seen["home"] == two_profiles[profile], seen
        assert seen["root"] == str(tmp_path / f"rt-{key}"), seen
        assert seen["env_home"] == str(tmp_path / "head"), seen  # never rewritten


def test_two_turns_of_one_root_still_serialize(tmp_path, two_profiles):
    """Positive control for the lock itself: the SAME root never overlaps."""

    second_started = threading.Event()
    first_waiting = threading.Event()
    first_saw_second: list[bool] = []

    def first_body():
        first_waiting.set()
        first_saw_second.append(second_started.wait(1.5))

    errors: list = []
    first = threading.Thread(target=_run, args=("alpha", "root-x", {"run": first_body}, tmp_path / "rt", errors))
    first.start()
    assert first_waiting.wait(_WAIT)
    second = threading.Thread(target=_run, args=("beta", "root-x", {"run": second_started.set}, tmp_path / "rt", errors))
    second.start()
    first.join(_WAIT * 2)
    second.join(_WAIT * 2)
    assert not errors, errors
    assert first_saw_second == [False], "a second turn of the same root ran inside the first"
    assert second_started.is_set()

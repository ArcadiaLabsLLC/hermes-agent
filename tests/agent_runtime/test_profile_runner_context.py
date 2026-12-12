"""The profile runner binds a run's profile and workdir in CONTEXT, never in process state.

Moved out of ``test_profile_runner.py`` by run-serialization S4/S5 (lane h3-runser),
where these two tests were rewritten from "the env is written and restored" to "the env
is never written": plan ``docs/agent-runtime-harness/archive/run-serialization-retirement-2026-10-15.md``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent_runtime.chat_turn import AgentRunRequest, ProfileAgentRunner
from tests.agent_runtime.test_profile_runner import FakeAgent


# HERMES_HOME is the relative ``before_home``: whatever reads the ambient home resolves it against the
# cwd, so the cwd is a temp dir and nothing lands in the checkout.
@pytest.mark.usefixtures("authority_cwd_in_tmp")
def test_runner_binds_the_profile_in_context_and_leaves_the_process_env_alone(tmp_path, monkeypatch):
    profile_home = tmp_path / "profiles" / "pm"
    (profile_home / "home").mkdir(parents=True)
    # A USED home: an empty one writes nothing (workdir._holds_anything; create_profile makes an empty home/).
    (profile_home / "home" / ".gitconfig").write_text("[user]\n", encoding="utf-8")
    runtime_root = tmp_path / "runtime"
    monkeypatch.setenv("HERMES_HOME", "before_home")
    monkeypatch.setenv("HOME", "before_user_home")
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", "before_runtime")
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.profile_exists", lambda name: True)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.get_profile_dir", lambda name: profile_home)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.normalize_profile_name", lambda name: name)
    seen = {}

    class EnvAgent(FakeAgent):
        def run_conversation(self, user_message, system_message=None, task_id=None):
            from agent_runtime.chat_turn import runtime_root_signal
            from hermes_constants import get_hermes_home

            seen["hermes_home"] = get_hermes_home()
            seen["runtime_root"] = runtime_root_signal()
            seen["env_HERMES_HOME"] = os.environ.get("HERMES_HOME")
            seen["env_HOME"] = os.environ.get("HOME")
            seen["env_HERMES_AGENT_RUNTIME_ROOT"] = os.environ.get("HERMES_AGENT_RUNTIME_ROOT")
            return super().run_conversation(user_message, system_message=system_message, task_id=task_id)

    ProfileAgentRunner(agent_factory=EnvAgent).run(AgentRunRequest(root_chat_session_id="chat-run-43", profile="pm", runtime_root=runtime_root, user_message="hi"))

    # Run-serialization S5: the profile, home and root reach the run through its
    # context; the process env is never rewritten — except POSIX HOME, which has no
    # context hook (``workdir._posix_process_home``).
    assert seen["hermes_home"] == profile_home
    assert seen["runtime_root"] == str(runtime_root)
    assert seen["env_HERMES_HOME"] == "before_home"
    assert seen["env_HERMES_AGENT_RUNTIME_ROOT"] == "before_runtime"
    assert seen["env_HOME"] == ("before_user_home" if os.name == "nt" else str(profile_home / "home"))
    assert os.environ["HERMES_HOME"] == "before_home"
    assert os.environ["HOME"] == "before_user_home"
    assert os.environ["HERMES_AGENT_RUNTIME_ROOT"] == "before_runtime"


def test_runner_executes_agent_inside_requested_workdir_and_restores_caller(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setenv("TERMINAL_CWD", "before_terminal_cwd")
    caller_cwd = Path.cwd()
    seen = {}

    class CwdAgent(FakeAgent):
        def run_conversation(self, user_message, system_message=None, task_id=None):
            from agent.runtime_cwd import resolve_agent_cwd
            from terminal_backends.config import _tenv

            seen["process_cwd"] = Path.cwd()
            seen["env_TERMINAL_CWD"] = os.environ.get("TERMINAL_CWD")
            seen["TERMINAL_CWD"] = _tenv("TERMINAL_CWD")
            seen["agent_cwd"] = resolve_agent_cwd()
            return super().run_conversation(user_message, system_message=system_message, task_id=task_id)

    ProfileAgentRunner(agent_factory=CwdAgent).run(AgentRunRequest(root_chat_session_id="chat-run-76", profile=None, user_message="hi", workdir=repo))

    # Run-serialization S4: the run is grounded through its terminal scope; the process
    # cwd and the process env never move, during the run or after it.
    assert seen["TERMINAL_CWD"] == str(repo.resolve())
    assert seen["agent_cwd"].resolve() == repo.resolve()
    assert seen["process_cwd"] == caller_cwd
    assert seen["env_TERMINAL_CWD"] == "before_terminal_cwd"
    assert Path.cwd() == caller_cwd
    assert os.environ["TERMINAL_CWD"] == "before_terminal_cwd"


def test_runner_asks_the_chosen_credential_check_in_the_profile_before_any_agent(tmp_path, monkeypatch):
    """Review w1118a.69 D1: the run is refused before an agent exists, reading the persona profile's
    pool and choice. MUTATION (kill): drop the call in ``OperatorTurn.run`` — red (the agent runs)."""
    import pytest

    from agent_runtime.providers.login_expiry import NamedProviderNotConfiguredError

    profile_home = tmp_path / "profiles" / "pm"
    (profile_home / "home").mkdir(parents=True)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.profile_exists", lambda name: True)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.get_profile_dir", lambda name: profile_home)
    monkeypatch.setattr("agent_runtime.chat_turn.engine.profile_runner.status.normalize_profile_name", lambda name: name)
    seen = {}

    def refuse(request):
        from hermes_constants import get_hermes_home

        seen["hermes_home"] = get_hermes_home()
        raise NamedProviderNotConfiguredError("chosen unusable", provider="anthropic",
                                              credentials_reason="chosen_credential_unusable")

    class MustNotRun(FakeAgent):
        def __init__(self, *args, **kwargs):
            raise AssertionError("an agent was built for a refused run")

    monkeypatch.setattr("agent_runtime.chat_turn.engine.operator_turn_policy.refuse_an_unusable_chosen_credential", refuse)
    with pytest.raises(NamedProviderNotConfiguredError):
        ProfileAgentRunner(agent_factory=MustNotRun).run(AgentRunRequest(root_chat_session_id="chat-run-115", 
            profile="pm", runtime_root=tmp_path / "runtime", user_message="hi", provider="anthropic"))
    assert seen["hermes_home"] == profile_home

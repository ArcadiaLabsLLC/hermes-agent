"""An agent's code and its tool servers work in that agent's own temp folder, its code with its own terminal settings, in a
program that runs several agents. Upstream's own two builders, as each agent's turn calls them. A goal's check runs as its
own chat: upstream's goals, each check a program that writes down what it was started with."""

import json
import os
import sys
import threading

import pytest

from agent.runtime_scope import bind_profile_scope
from agent_runtime.chat_tools import start_programs_in_their_agents_place
from hermes_constants import SCRATCH_DIR_MARKER_ENV, SCRATCH_TMP_ENV_VARS
from tools import code_execution_env
from tools.mcp import transport
from tests.agent_runtime.test_serve_rpc_agent_create import dev_persona, qa_persona
from tests.agent_runtime.test_terminal_coordinator_doors import _chat, seat


@pytest.fixture
def started(monkeypatch, tmp_path):
    """``started(agent)``: what its code and its tool server are started with."""
    for module, name in ((code_execution_env, "_build_child_env"), (transport, "_build_safe_env")):
        monkeypatch.setattr(module, name, getattr(module, name))  # put back at the end
    for agent, seconds in {"ann": 101, "ben": 202}.items():
        (tmp_path / "profiles" / agent).mkdir(parents=True)
        (tmp_path / "profiles" / agent / "config.yaml").write_text(json.dumps({"terminal": {"timeout": seconds}}))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("TERMINAL_TIMEOUT", "180")  # the program's own
    start_programs_in_their_agents_place()
    start_programs_in_their_agents_place()  # every profile's registration does

    def its(agent):
        with bind_profile_scope(tmp_path / "profiles" / agent):
            return (code_execution_env._build_child_env(rpc_endpoint="s", rpc_token="t", tmpdir="/x", child_python=sys.executable),
                    transport._build_safe_env({}))

    return its


def test_each_agents_programs_get_that_agents_folder_and_settings(started, monkeypatch, tmp_path):
    shared = str(tmp_path / "cache" / "scratch")
    for name in (*SCRATCH_TMP_ENV_VARS, SCRATCH_DIR_MARKER_ENV):
        monkeypatch.setenv(name, shared)
    for agent, seconds in (("ann", "101"), ("ben", "202")):
        code, server = started(agent)
        own = str(tmp_path / "profiles" / agent / "cache" / "scratch")
        # MUTATION: leave ``_temp_folder`` out of either, and it is the shared one.
        assert {env[name] for env in (code, server) for name in SCRATCH_TMP_ENV_VARS if name in env} == {own}
        # MUTATION: leave ``_terminal_settings`` out, and it is the program's 180.
        assert code["TERMINAL_TIMEOUT"] == seconds


def test_a_folder_the_person_or_the_system_named_stays(started, monkeypatch):
    monkeypatch.delenv(SCRATCH_DIR_MARKER_ENV, raising=False)
    for name in SCRATCH_TMP_ENV_VARS:
        monkeypatch.setenv(name, "/named")
    assert {env[name] for env in started("ann") for name in SCRATCH_TMP_ENV_VARS if name in env} == {"/named"}


CHAT, MARK, TOKEN = "HERMES_SESSION_ID", "HERMES_TURN_LINEAGE", "HERMES_SESSION_TURN_AUTHORITY"


@pytest.fixture
def checked(monkeypatch, tmp_path):
    """``checked(chat)``: what the check of *chat*'s goal was started with. ``checked.says``: a program it prints."""
    from gateway import session_context
    from hermes_cli.goals import GoalManager, manager

    monkeypatch.setattr(GoalManager, "_check_gates", GoalManager._check_gates)
    monkeypatch.setattr(manager, "_gate_env", manager._gate_env)
    monkeypatch.setattr(session_context, "_session_context_engaged", True)
    start_programs_in_their_agents_place()
    start_programs_in_their_agents_place()
    script = tmp_path / "check.py"
    script.write_text("import json, os, sys\njson.dump(dict(os.environ), open(sys.argv[1], 'w'))\n")

    def its(chat, *, freeze=None, script=script, before=lambda: None):
        out = tmp_path / f"{chat}.json"
        goal = GoalManager(session_id=chat)
        goal.set("finish it")
        gate = goal.add_gate(f'"{sys.executable}" "{script}" "{out}"')
        if freeze:
            gate.frozen = {str(script): "kept"}
            monkeypatch.setattr(type(gate), "changed_frozen_paths", lambda *_a: [])
        before()
        assert goal._check_gates() is None
        return json.loads(out.read_text())

    return its


def test_a_goals_check_runs_as_its_own_chat_three_at_once(checked, monkeypatch):
    from agent_runtime.chat_turn import turn_authority_scope
    from agent_runtime.vocabulary import LOCAL_CONSOLE
    from gateway.session_context import set_current_session_id

    monkeypatch.setenv(CHAT, "")  # put back at the end
    monkeypatch.setenv("OF_THE_PERSON", "stays")
    together, saw = threading.Barrier(3, timeout=10), {}

    def turn(chat):
        def before():
            set_current_session_id(chat)
            together.wait()

        with turn_authority_scope(LOCAL_CONSOLE, f"token-{chat}"):
            saw[chat] = checked(chat, before=before)

    turns = [threading.Thread(target=turn, args=(chat,)) for chat in ("one", "two", "three")]
    for one in turns:
        one.start()
    for one in turns:
        one.join(20)
    # MUTATION: yield ``env`` as ``build`` gave it and this reddens.
    assert {chat: (env[CHAT], env[TOKEN], env[MARK], env["OF_THE_PERSON"]) for chat, env in saw.items()} == {
        chat: (chat, f"token-{chat}", "1", "stays") for chat in ("one", "two", "three")}


def test_a_goals_check_runs_as_its_own_chat_outside_a_turn(checked, monkeypatch):
    monkeypatch.setenv(CHAT, "elsewhere")
    env = checked("mine", freeze=True)
    # MUTATION: leave ``in_its_chat`` out and this reddens.
    assert (env[CHAT], env.get(TOKEN), env[MARK]) == ("mine", None, "1") and "goal-gate-pycache-" in env["PYTHONPYCACHEPREFIX"]


def test_a_goals_check_runs_as_its_own_chat_and_its_agent(checked, seat, monkeypatch, tmp_path):
    lead, _theirs = seat
    mine, elsewhere = _chat(agent=lead), _chat(session_id="local-" + "f" * 32)
    monkeypatch.setenv(CHAT, elsewhere)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(path for path in sys.path if path))
    asks = tmp_path / "asks.py"
    asks.write_text("import json, sys\nfrom hermes_cli.harness_parts.persona.chat_coordinator import terminal_request_actor\n"
                    "json.dump(terminal_request_actor(), open(sys.argv[1], 'w'))\n")
    assert checked(mine, script=asks) == lead["persona_instance_id"]


def test_a_persons_own_goal_in_a_terminal_is_checked_as_before(checked, monkeypatch):
    from gateway import session_context
    from hermes_cli.goals import manager

    monkeypatch.setattr(session_context, "_session_context_engaged", False)
    monkeypatch.setenv(CHAT, "the-terminals")
    with manager._gate_env(manager.GoalGate(command="x")) as env:
        assert env is None  # upstream's own: the program's environment as it is
    env = checked("another")
    assert env[CHAT] == "the-terminals" and MARK not in env

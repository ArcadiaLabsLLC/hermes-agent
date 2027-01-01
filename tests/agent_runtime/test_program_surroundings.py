"""An agent's code and its tool servers work in that agent's own temp folder, its code with its own terminal settings, in a
program that runs several agents. Upstream's own two builders, as each agent's turn calls them."""

import json
import sys

import pytest

from agent.runtime_scope import bind_profile_scope
from agent_runtime.chat_tools import start_programs_in_their_agents_place
from hermes_constants import SCRATCH_DIR_MARKER_ENV, SCRATCH_TMP_ENV_VARS
from tools import code_execution_env
from tools.mcp import transport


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

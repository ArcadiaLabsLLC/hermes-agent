"""An agent list says whether the gateway of each agent's profile runs."""
import json

import pytest

from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agents import AgentStore
from hermes_cli import profiles as profile_mod


def _persona(persona_id, profile=None):
    return AgentPersona(persona_id, persona_id, "custom", hermes_profile=profile)


def _gateway_rows():
    from agent_runtime.serve_methods import serve_rpc

    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.persona.list", "params": {}})
    assert "error" not in reply, reply
    return {key: {row["persona_id"]: row["gateway_running"] for row in reply["result"][key]}
            for key in ("agents", "available_personas")}


@pytest.mark.timeout(110)
def test_gateway_follows_the_bound_home_through_start_and_stop(tmp_path, monkeypatch):
    """Mutations: report readiness instead of liveness, borrow the active home, or trust a stale PID."""
    from gateway import status
    from tests.hermes_cli.live_gateway import live_gateway

    # Use the upstream no-platform gateway, with its own home, user, lock directory and loopback API.
    home = tmp_path / "state"
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_GATEWAY_LOCK_DIR", str(tmp_path / "user" / "locks"))
    AgentStore().save(_persona("reviewer", "default"))
    AgentStore().save(_persona("inherited"))
    AgentStore().save(_persona("missing", "absent"))

    def check(running):
        rows = _gateway_rows()["agents"]
        assert rows["reviewer"] is rows["inherited"] is running
        assert rows["missing"] is False

    check(False)
    with live_gateway(tmp_path, webapp=False) as gateway:
        pid_file = home / "gateway.pid"
        stale = pid_file.read_bytes()
        try:
            check(True)
        finally:
            assert status.write_planned_stop_marker(json.loads(stale)["pid"])
            assert gateway.process.wait(timeout=30) == 0
    pid_file.write_bytes(stale)
    check(False)
    assert pid_file.read_bytes() == stale, "a list must never clean another profile's PID file"


def test_gateway_of_a_multiplexed_profile_is_probed_once_for_both_lists(monkeypatch):
    """Mutations: use only a private PID, or probe again for each alias."""
    from gateway import status

    home = profile_mod.get_profile_dir("satellite")
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n", encoding="utf-8")
    other = profile_mod.get_profile_dir("other")
    other.mkdir(parents=True)
    (other / "config.yaml").write_text("{}\n", encoding="utf-8")
    AgentStore().save(_persona("elsewhere", "other"))
    AgentStore().save(_persona("one", "satellite"))
    AgentStore().save(_persona("two", "satellite"))
    observed = []

    def serving(profile_dir):
        observed.append(profile_dir)
        return (1234, {}) if profile_dir == home else None

    monkeypatch.setattr(status, "multiplexer_liveness_for_profile", serving)
    rows = _gateway_rows()
    assert rows["agents"]["one"] is rows["agents"]["two"] is True
    assert rows["available_personas"]["one"] is rows["available_personas"]["two"] is True
    assert rows["agents"]["elsewhere"] is rows["available_personas"]["elsewhere"] is False
    assert observed.count(home) == 1

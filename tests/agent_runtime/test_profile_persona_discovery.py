"""Automatic profile-to-Persona admission preserves authored identities."""
import json
from types import SimpleNamespace

import pytest

from agent_runtime.runtime_config import AgentRuntimeConfig
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agents import reconcile_profile_personas
from agent_runtime.agents import AgentStore
from agent_runtime.install_roots import profile_home
from hermes_cli import profiles as profile_mod
import hermes_constants


def _profile(name):
    return SimpleNamespace(name=name, path=name)


def _discover(monkeypatch, *, names, templates=None):
    monkeypatch.setattr(hermes_constants, "named_profile_has_servable_identity", lambda path: True)
    monkeypatch.setattr(profile_mod, "list_profile_names", lambda: ["default", *names])
    monkeypatch.setattr(
        profile_home,
        "available_profile_template_summaries",
        lambda: [_profile(name) for name in (templates if templates is not None else names)],
    )


def _persona(persona_id, profile=None):
    return AgentPersona(persona_id, persona_id, "custom", hermes_profile=profile)


def test_new_named_profile_is_persisted_once_without_creating_instance(monkeypatch):
    _discover(monkeypatch, names=["alice", "bob"])
    cfg = AgentRuntimeConfig()
    first = reconcile_profile_personas(cfg)
    assert [item.id for item in first] == ["profile_alice", "profile_bob"]
    assert [item.id for item in reconcile_profile_personas(cfg)] == []
    assert {item.id for item in AgentStore().list_all()} == {"profile_alice", "profile_bob"}
    assert all(item.role == "profile" and item.autonomy == "propose_only" for item in first)
    assert all(item.include_profile_memory and not hasattr(item, "toolsets") for item in first)
    assert all(item.readiness["auto_discovered_profile"] for item in first)
    assert {item.id for item in ensure_persisted_personas(cfg)} == {"profile_alice", "profile_bob"}
    edited = AgentStore().get("profile_alice")
    edited.display_name = "Tony's Alice"
    AgentStore().save(edited)
    assert reconcile_profile_personas(cfg) == []
    assert AgentStore().get("profile_alice").display_name == "Tony's Alice"


def test_authored_binding_and_config_binding_are_never_overwritten(monkeypatch):
    _discover(monkeypatch, names=["alice", "bob"])
    AgentStore().save(_persona("human", "alice"))
    cfg = AgentRuntimeConfig(personas={"reviewer": {"role": "reviewer", "hermes_profile": "bob"}})
    assert reconcile_profile_personas(cfg) == []
    assert [item.id for item in AgentStore().list_all()] == ["human"]


def test_unrelated_id_collision_is_a_refusal_not_an_overwrite(monkeypatch, caplog):
    _discover(monkeypatch, names=["alice"])
    AgentStore().save(_persona("profile_alice"))
    assert reconcile_profile_personas(AgentRuntimeConfig()) == []
    assert AgentStore().get("profile_alice").hermes_profile is None
    assert "occupied" in caplog.text


def test_tombstones_ghosts_and_default_are_not_admitted(monkeypatch):
    _discover(monkeypatch, names=["alice"], templates=["alice", "ghost", "deleted", "default"])
    assert [item.hermes_profile for item in reconcile_profile_personas(AgentRuntimeConfig())] == ["alice"]


def test_discovery_failure_does_not_write_partial_personas(monkeypatch):
    _discover(monkeypatch, names=["alice"])
    def fail():
        raise OSError("cannot read profile root")
    monkeypatch.setattr(profile_home, "available_profile_template_summaries", fail)
    with pytest.raises(OSError, match="cannot read profile root"):
        reconcile_profile_personas(AgentRuntimeConfig())
    assert AgentStore().list_all() == []


def test_the_persona_list_call_admits_a_new_profile_before_any_frame():
    """KILLING MUTATION (seen red): drop ``admit_new_profile_personas()`` from
    ``listing.read_persona_list_with_new_profiles`` (``runtime.persona.list``'s door) -- with no frame built,
    the list does not name the profile made since."""
    from agent_runtime.serve_methods import serve_rpc

    home = profile_mod._get_profiles_root() / "listed_agent"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n", encoding="utf-8")

    reply = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "runtime.persona.list", "params": {}}
    )

    assert "profile_listed_agent" in {row["persona_id"] for row in reply["result"]["agents"]}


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


def test_a_list_before_the_shipped_agents_are_placed_makes_no_second_base():
    """The phone's second "Base": a roster read ahead of ``init`` discovers the ``base`` profile.
    KILLING MUTATION: drop the catalog's profiles from ``owned`` in ``reconcile_profile_personas``."""
    from hermes_cli.harness_parts.init_commands import init_harness_store

    for name in ("base", "neko"):
        home = profile_mod.get_profile_dir(name)
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("{}\n", encoding="utf-8")
    _gateway_rows()

    init_harness_store()

    assert not {"profile_base", "profile_neko"} & {persona.id for persona in AgentStore().list_all()}

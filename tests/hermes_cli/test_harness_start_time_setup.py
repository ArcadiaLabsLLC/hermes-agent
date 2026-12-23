"""``hermes harness …`` builds its command line with no plugin load, and the verb runs the start-time setup.

``RT-HARNESS-PARSER-PLUGIN-LOAD-TWICE``: the real ``plugins/eternia-harness/plugin.yaml`` names the parser
setup, so the parse loads nothing and runs no migration; ``hermes_cli.harness_parts.entry._harness_entry`` runs
``hermes_cli.harness_parts.start_time_setup.run_start_time_setup`` before the handler; the migrations run
once per process for one set of stores, and none of them rewrites a retired format. A plugin load installs only the process globals
(``RT-FU-CLOSING-A-SESSION-DOES-NOT-COLD-LOAD-PLUGINS``). Each guarantee carries its positive control.
"""

from __future__ import annotations


import pytest

from hermes_cli.harness_parts import entry as harness_mod
from hermes_cli.harness_parts import start_time_setup as start_time

#: The once-per-stores start-time work. No retired-format migration is in it
#: (RT-FU-HERMES-STARTS-WITHOUT-REWRITING-SETTINGS-AND-STORES-FROM-RETIRED-FORMATS, owner 2026-12-05).
ONCE_PER_STORES = ("seed_persona_profile_defaults",)


@pytest.fixture
def start_time_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(start_time, "run_start_time_setup", lambda: calls.append("start_time"))
    return calls


def test_a_harness_verb_runs_the_start_time_setup_before_its_handler(start_time_calls):
    def handler(args):
        start_time_calls.append("handler")
        return 3

    assert harness_mod._harness_entry(handler)("args") == 3
    assert start_time_calls == ["start_time", "handler"]


@pytest.fixture
def counted(monkeypatch):
    ran = []
    for name in ONCE_PER_STORES:
        monkeypatch.setattr(start_time, name, lambda _n=name: ran.append(_n))
    monkeypatch.setattr(start_time, "_MIGRATED", set())
    for name in ("bind_mission_chat_door",):
        monkeypatch.setattr(f"hermes_cli.harness_parts.mission_chat_door_binding.{name}", lambda: ran.append("door"))
    monkeypatch.setattr("agent_runtime.vocabulary.harness_toolset.ensure_harness_core", lambda: ran.append("harness_core"))
    monkeypatch.setattr("agent_runtime.running_work.running.process_presence.install_process_presence", lambda: None)
    monkeypatch.setattr("agent_runtime.mcp.guardrail_names.add_registry_spelled_filesystem_reads", lambda: None)
    return ran


def test_two_calls_run_the_seed_once_and_the_globals_twice(counted, tmp_path, monkeypatch):
    start_time.run_start_time_setup()
    start_time.run_start_time_setup()  # two harness verbs' entries in one process

    assert [n for n in counted if n in ONCE_PER_STORES] == list(ONCE_PER_STORES)
    assert counted.count("door") == 2 and counted.count("harness_core") == 2
    # Positive control: another profile home is another set of stores, and its seed DOES run.
    other = tmp_path / "other_home"
    other.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(other))
    start_time.run_start_time_setup()
    assert [n for n in counted if n in ONCE_PER_STORES] == list(ONCE_PER_STORES) * 2


def test_a_frozen_config_worker_runs_no_seed(counted, monkeypatch):
    monkeypatch.setattr(start_time, "_worker_config_frozen", lambda: True)

    start_time.run_start_time_setup()

    assert [n for n in counted if n in ONCE_PER_STORES] == []
    assert counted.count("harness_core") == 1  # the globals still install


def test_the_globals_install_the_dialler_a_call_to_another_install_dials_through(counted, tmp_path):
    """RT-PKG-WORKS-REMOTE-DISPATCH-TAKES-ITS-DIAL-FROM-THE-TRANSPORT: running-work never imports the transport's dial;
    every harness entry and plugin load installs it. Before, a peer call refuses as unreachable; after, the call reaches
    the real dial, whose guard answers. Killed by dropping ``install_peer_dialler(dial_peer)`` from the globals."""

    from agent_runtime.vocabulary import call_peer_method

    before = call_peer_method(tmp_path, "inst_never_paired", "peer.ping")
    assert before["refusal"]["reason"] == "peer_unreachable"
    assert before["refusal"]["message"] == "no peer dialler is installed in this process"

    start_time.install_harness_globals()

    after = call_peer_method(tmp_path, "inst_never_paired", "peer.ping")
    assert after["refusal"] == {"reason": "peer_unreachable",
                                "message": "no install 'inst_never_paired' is paired with this root"}


def test_the_globals_tell_the_paired_installs_when_an_agent_list_moves(counted, monkeypatch):
    """RT-PKG-AGENTS-AND-CHATS-READ-THE-INSTALL-ID-AND-MEDIA-WORDS-FROM-BELOW-THEM: agents do not call devices; every
    harness entry and plugin load registers devices' roster announce on the agents' listing listeners, so a create,
    rename, re-place or retire tells the paired installs their cached roster is stale. Killed by dropping
    ``add_listing_listener(roster_moved)`` from the globals (red recorded 2026-12-20, w1220k-hmdevices: nothing is
    announced)."""

    from agent_runtime.agents.identity import persona_instance_changes
    from agent_runtime.devices import gateway_announce

    monkeypatch.setattr(persona_instance_changes, "_LISTING_LISTENERS", [])
    sent = []
    monkeypatch.setattr(gateway_announce, "announce_in_background", lambda root, payload: sent.append(payload))

    start_time.install_harness_globals()
    start_time.install_harness_globals()
    persona_instance_changes.instance_listing_changed("pi_retired", ("ws_one",))

    assert sent == [{"roster_changed": True}]

def test_a_workspace_written_by_a_harness_verb_reaches_the_brain_path_list(counted):
    """RT-PKG-THE-WORKSPACE-STORE-TELLS-ITS-CHANGES-BY-EVENT-SO-THE-BRAIN-LIST-CAN-MOVE-INTO-WORK: the workspace store
    does not call the brain-path list; a harness verb's entry registers its listener into the verb's one-call serve
    scope (RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST). Killed by dropping
    ``register_brain_paths_listener()`` from the globals (red recorded 2026-12-12, w1127m-hmstore1) and by the entry
    binding no scope (red recorded 2026-12-20, w1220ze-hmservescope): the created workspace is not in the list."""

    from agent_runtime.work import brain_paths
    from agent_runtime.store import WorkspaceStore
    from hermes_cli.harness_parts.entry import _harness_entry

    def verb(_args):
        WorkspaceStore().create(name="Gamma", workspace_id="ws-gamma")
        assert (brain_paths.read_brain_paths() or {}).get("workspaces", {}).get("ws-gamma", {}).get("name") == "Gamma"
        WorkspaceStore().rename("ws-gamma", "Gamma two")
        return brain_paths.read_brain_paths()["workspaces"]["ws-gamma"]["name"]

    assert _harness_entry(verb)(None) == "Gamma two"

"""Eternia says who took an agent off the map: ``runtime.persona.instance.removals``, asked on the ``agents`` notice.

Through the dispatcher on ``test_read_accounts``' stores and the removals' own doors. MEMBER and STRANGER are paired
devices of two accounts; only MEMBER reads the team's workspace.
"""

from __future__ import annotations

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_binding import add_instance
from agent_runtime.realm_families.persona_instance_sync.replicate import retire_replica
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - the fixtures
    GHOST, MEMBER, STRANGER, TEAM, call, dev_persona, qa_persona, result, world)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

READ = "runtime.persona.instance.removals"


@pytest.fixture
def seat():
    """Places one more agent, named *name*."""

    def place(name, workspace_id=WORKSPACE):
        return add_instance(PersonaInstanceStore(), persona_id="dev", placement_id=f"{name.lower()}_agent_9",
                            display_name=name, workspace_id=workspace_id).id

    return place


@pytest.fixture
def phone():
    """MEMBER's phone as this computer's devices list names it."""

    from agent_runtime.devices import peer_store_root
    from agent_runtime.devices.serve_gateway_auth.store import write_devices

    write_devices(peer_store_root(), {MEMBER: {
        "device_id": MEMBER, "name": "Pixel", "tier": "console", "created_at": "2026-12-24T00:00:00Z",
        "verifier": "v", "client_scope": MEMBER, "machine_id": "m",
        "account_device_id": "dev-1"}})


def _told(account, *ids):
    return {row["persona_instance_id"]: row for row in result(account, READ, persona_instance_ids=list(ids))["removals"]}


def _who(account, agent):
    who = _told(account, agent)[agent]["who"]
    return who and (who["kind"], who["name"], who["yours"])


def test_each_reader_is_told_who_removed_the_agent(world, seat, phone):  # noqa: F811
    def removed(by):
        agent = seat(f"Base{len(gone)}")
        gone.append(agent)
        by(agent)
        return agent

    gone: list[str] = []
    store = PersonaInstanceStore()
    by_console = removed(lambda agent: result(None, "runtime.agent.retire", persona_instance_id=agent))
    by_phone = removed(lambda agent: result(MEMBER, "runtime.agent.retire", persona_instance_id=agent))
    by_agent = removed(lambda agent: store.retire(agent, requested_by=world["local"]))
    by_realm = removed(lambda agent: retire_replica(store, agent))
    by_nobody = removed(store.retire)

    row = _told(None, by_console)[by_console]
    assert (row["agent_name"], row["workspace_id"], row["workspace_name"]) == ("Base0", WORKSPACE, f"seed {WORKSPACE}")
    assert _who(None, by_console) == ("you", None, True)
    assert _who(STRANGER, by_console) == ("computer", None, False)
    assert _who(MEMBER, by_phone) == ("you", None, True)
    for reader in (None, MEMBER, STRANGER):
        assert _who(reader, by_agent) == ("agent", "Local", False)
        assert _who(reader, by_realm) == ("realm", None, False)
        assert _who(reader, by_nobody) == ("unknown", None, False)
    # The phone's name is its own account's: the signed-in console reads it, another account's device never.
    told = call(None, READ, persona_instance_ids=[by_phone], client_scope=MEMBER)["result"]["removals"][0]["who"]
    assert told == {"kind": "device", "name": "Pixel", "yours": True, "account_device_id": "dev-1"}
    assert _told(STRANGER, by_phone)[by_phone]["who"] == {
        "kind": "device", "name": None, "yours": False, "account_device_id": None}
    assert set(_told(None, *gone)) == set(gone)


def test_a_removed_agent_is_told_only_to_who_may_read_where_it_sat(world, seat):  # noqa: F811
    from agent_runtime.store import WorkspaceStore

    store = PersonaInstanceStore()
    in_team, gone_with_it, nowhere = seat("Secret", TEAM), seat("Orphan", GHOST), seat("Loose", None)
    here = seat("Here")
    for agent in (in_team, gone_with_it, nowhere):
        store.retire(agent)
    store.retire(here, requested_by=world["team"])
    nothing = result(STRANGER, READ, persona_instance_ids=["personainst_ghost"])
    assert nothing == {"removals": [], "complete": True}
    # A live agent, one of a team, of a deleted workspace or of none: each is an unknown id to the stranger.
    for agent in (world["local"], in_team, gone_with_it, nowhere):
        assert result(STRANGER, READ, persona_instance_ids=[agent]) == nothing, agent
    assert set(_told(MEMBER, in_team, gone_with_it, nowhere)) == set(_told(None, in_team, gone_with_it)) == {in_team}
    # Who removed it is fenced as well: the team's agent has a name only for who reads the team.
    assert _who(MEMBER, here) == _who(None, here) == ("agent", "Team", False)
    assert _who(STRANGER, here) == ("agent", None, False)
    world["backend"]["up"] = False
    assert result(MEMBER, READ, persona_instance_ids=[in_team]) == {"removals": [], "complete": False}
    # Left since: the workspace is still here, the account reads it no more.
    world["backend"]["up"] = True
    team = WorkspaceStore().get(TEAM)
    team.realm_id = "realm_left"
    WorkspaceStore().save(team)
    assert _told(MEMBER, in_team) == {}


@pytest.mark.parametrize("ids", [[], ["x"] * 51, "x", [""], None])
def test_a_bad_list_is_refused(ids):
    assert call(None, READ, persona_instance_ids=ids)["error"]["data"]["param"] == "persona_instance_ids"

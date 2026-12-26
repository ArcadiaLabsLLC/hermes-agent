"""A push about a workspace reaches a paired account only while it may read the workspace, and none is lost for one
that may: the agents feed and the office's. MEMBER and STRANGER are ``test_read_accounts``' paired accounts."""

from __future__ import annotations

import threading

import pytest

from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve import (
    PERSONA_INSTANCE_SUBSCRIPTIONS, publish_instance_change, publish_office_change, release_all)
from agent_runtime.serve.socket import asked_pushes, instance_push
from agent_runtime.serve_methods.serve_rpc import caller_scope
from tests.agent_runtime.test_office_watch_before_the_office import _give_to_the_realm, _place_agent
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - fixtures
    MEMBER, STRANGER, TEAM, WORKSPACE, call, dev_persona, qa_persona, world)
from tests.waiting import wait_until

AGENTS, OFFICE = "runtime.persona.instance.subscribe", "runtime.office.subscribe"


@pytest.fixture(autouse=True)
def _released():
    yield
    for key in ("op", MEMBER, STRANGER):
        release_all(key)


@pytest.fixture
def heard(world):  # noqa: F811
    """``heard[account]``: the agents' pushes of the local workspace, which every account reads at first."""

    sinks = {None: [], MEMBER: [], STRANGER: []}
    for account, sink in sinks.items():
        assert "result" in call(account, AGENTS, emit=sink.append, workspace_id=WORKSPACE)
    return sinks


def _say(monkeypatch, agent, **facts):
    change = {"workspace_id": WORKSPACE, "persona_instance_id": agent, **facts}
    monkeypatch.setattr(instance_push, "instance_change", lambda _id: change)
    publish_instance_change(agent)


def _working(frames):
    return [frame["params"]["working"] for frame in frames]


def test_an_account_that_lost_the_workspace_hears_no_more_of_its_agents(world, heard):
    _give_to_the_realm(world["realm"], WORKSPACE)
    publish_instance_change(world["local"])
    assert len(heard[None]) == 1  # this computer's own window waits for nobody
    wait_until(lambda: heard[MEMBER] and not PERSONA_INSTANCE_SUBSCRIPTIONS.watches(STRANGER, WORKSPACE), timeout=5)
    assert heard[MEMBER] == heard[None] and heard[STRANGER] == []


def test_a_device_paired_to_another_account_since_is_not_told(world, heard, monkeypatch):
    monkeypatch.setattr(caller_scope, "device_identity",
                        lambda device: ("device", STRANGER if device == MEMBER else device))
    publish_instance_change(world["local"])
    wait_until(lambda: heard[STRANGER] and not PERSONA_INSTANCE_SUBSCRIPTIONS.watches(MEMBER, WORKSPACE), timeout=5)
    assert heard[MEMBER] == []


def test_one_agents_pushes_keep_their_order_and_a_slow_backend_holds_up_no_other_account(world, heard, monkeypatch):
    _give_to_the_realm(world["realm"], WORKSPACE)
    asked, answer = [], threading.Event()

    def slow(method, url, **kw):
        asked.append(url)
        assert answer.wait(5)
        return 200, {"allowed": True}

    monkeypatch.setattr(realm_membership, "_request_json", slow)
    turns = [True, False, True, False]
    for working in turns:
        _say(monkeypatch, world["local"], working=working)
    assert _working(heard[None]) == turns
    # The stranger's lane was worked meanwhile, and the member was told nothing yet.
    wait_until(lambda: not PERSONA_INSTANCE_SUBSCRIPTIONS.watches(STRANGER, WORKSPACE), timeout=5)
    assert heard[MEMBER] == []
    answer.set()
    wait_until(lambda: len(heard[MEMBER]) == 4, timeout=5)
    assert _working(heard[MEMBER]) == turns
    assert len(asked) <= 2  # the first round had begun with the first push; the rest is one more


def test_what_could_not_be_asked_is_told_as_it_is_once_the_backend_answers(world, heard, monkeypatch):
    office = []
    _give_to_the_realm(world["realm"], WORKSPACE)
    _place_agent(TEAM)
    assert "result" in call(MEMBER, OFFICE, emit=office.append, workspace_id=TEAM)
    asked = []

    def down(method, url, **kw):
        asked.append(url)
        raise RealmSyncError("sync_remote_unreachable", "down", retryable=True)

    up = realm_membership._request_json
    monkeypatch.setattr(realm_membership, "_request_json", down)
    _say(monkeypatch, world["local"], working=True)
    publish_office_change(TEAM)
    wait_until(lambda: asked and not asked_pushes._lanes, timeout=5)
    assert heard[MEMBER] == office == []
    assert PERSONA_INSTANCE_SUBSCRIPTIONS.watches(MEMBER, WORKSPACE)

    monkeypatch.setattr(instance_push, "instance_change", lambda _id: {
        "workspace_id": WORKSPACE, "persona_instance_id": world["local"], "working": False})
    monkeypatch.setattr(realm_membership, "_request_json", up)
    # Any ask that is answered.
    assert "result" in call(MEMBER, "runtime.workspace.get", workspace_id=TEAM)
    wait_until(lambda: heard[MEMBER] and office, timeout=5)
    assert _working(heard[MEMBER]) == [False]
    assert [frame["params"] for frame in office] == [{"workspace_id": TEAM}]

"""A push about a workspace reaches a paired account only while it may read the workspace, and none is lost for one
that may: the agents feed and the office's. MEMBER and STRANGER are ``test_read_accounts``' paired accounts."""

from __future__ import annotations

import threading

import pytest

from agent_runtime.devices import own_account
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve import (
    PERSONA_INSTANCE_SUBSCRIPTIONS, publish_instance_change, publish_office_change, release_all)
from agent_runtime.serve.socket import asked_pushes, instance_push, list_changes
from agent_runtime.serve.socket.list_changes import publish_list_change
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from tests.agent_runtime.asked_lanes import all_told
from tests.agent_runtime.test_office_watch_before_the_office import _give_to_the_realm, _place_agent
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - fixtures
    MEMBER, STRANGER, TEAM, WORKSPACE, call, dev_persona, qa_persona, world)
from tests.waiting import wait_until

AGENTS, OFFICE = "runtime.persona.instance.subscribe", "runtime.office.subscribe"
LISTS = "runtime.lists.subscribe"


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
    turns = [1, 2, 3, 4]
    for turn in turns:
        _say(monkeypatch, world["local"], working=turn)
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
    all_told()
    assert asked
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


def _agents_moved():
    publish_list_change(list_changes.ListKind.AGENTS, {"persona_instance_id": "agent", "workspace_ids": [TEAM]})


def test_the_owners_window_never_waits_for_an_answer_from_the_backend(world, monkeypatch):
    """Naming no account, or its own; and one whose account the backend must answer for waits on its own lane."""

    named = "c" * 64
    monkeypatch.setattr(own_account, "is_namespace_account", lambda scope: scope == named)
    answer, threads = threading.Event(), []

    def hangs(method, url, **kw):
        threads.append(threading.current_thread())
        assert answer.wait(5)
        return 200, {"allowed": True}

    plain, own, other, member = [], [], [], []
    monkeypatch.setattr(realm_membership, "_request_json", hangs)
    for key, sink, scope in (("op", plain, None), ("own", own, named), ("other", other, MEMBER)):
        params = {} if scope is None else {"client_scope": scope}
        frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": LISTS, "params": params},
                                         RpcContext(emit=lambda _f, sink=sink: sink.append(threading.current_thread()),
                                                    connection_key=key))
        assert "result" in frame, frame
    assert "result" in call(MEMBER, LISTS, emit=member.append)
    try:
        _agents_moved()
        # On the publisher's own return, while both asks hang.
        assert plain == own == [threading.current_thread()]
        wait_until(lambda: len(threads) == 2, timeout=5)
        assert threading.current_thread() not in threads and other == member == []
        answer.set()
        all_told()
        assert len(other) == len(member) == 1
    finally:
        answer.set()
        for key in ("own", "other"):
            release_all(key)


def test_a_list_notice_that_could_not_be_asked_is_told_once_the_backend_answers(world):  # noqa: F811
    member = []
    assert "result" in call(MEMBER, LISTS, emit=member.append)
    world["backend"]["up"] = False
    _agents_moved()
    all_told()
    assert member == []
    world["backend"]["up"] = True
    assert "result" in call(MEMBER, "runtime.workspace.get", workspace_id=TEAM)
    wait_until(lambda: member, timeout=5)
    assert [frame["params"]["workspace_ids"] for frame in member] == [[TEAM]]


def test_a_notice_that_needs_no_backend_passes_an_ask_that_hangs(world, monkeypatch):  # noqa: F811
    member, asked, answer = [], threading.Event(), threading.Event()
    assert "result" in call(MEMBER, LISTS, emit=member.append)

    def slow(method, url, **kw):
        asked.set()
        assert answer.wait(5)
        return 200, {"allowed": True}

    monkeypatch.setattr(realm_membership, "_request_json", slow)
    _agents_moved()
    assert asked.wait(5)
    list_changes.publish_chat_change("personainst_dev_1", "chat", "created", MEMBER)
    wait_until(lambda: member, timeout=3)
    answer.set()
    all_told()
    assert [frame["params"]["kind"] for frame in member] == ["chats", "agents"]


def test_a_chat_that_records_no_account_is_heard_of_as_its_agent_is_read(world, monkeypatch):  # noqa: F811
    heard, asks = {STRANGER: [], MEMBER: [], None: []}, []
    for who, sink in heard.items():
        assert "result" in call(who, LISTS, emit=sink.append)
    backend = realm_membership._request_json
    monkeypatch.setattr(realm_membership, "_request_json", lambda *a, **kw: asks.append(1) or backend(*a, **kw))

    def moved(agent, *changes):
        for change in changes:
            list_changes.publish_chat_change(agent, "chat", change, None)
            all_told()
        told = [[frame["params"]["change"] for frame in heard[who] if frame["params"]["kind"] == "chats"]
                for who in (STRANGER, MEMBER, None)]
        for sink in heard.values():
            sink.clear()
        return told

    assert moved(world["local"], "renamed") == [["renamed"]] * 3 and asks == []  # of no team: nobody is asked
    busy = ["turn_started", "asked", "answered", "turn_ended"]
    assert moved(world["team"], *busy) == [[], busy, busy]
    assert len(asks) == 1
    for sink in heard.values():
        sink.clear()
    world["backend"]["up"] = False
    publish_list_change(list_changes.ListKind.REALMS, {"realm_id": world["realm"], "change": "realm.updated"})
    all_told()
    assert moved(world["team"], "turn_started") == [[], [], ["turn_started"]]  # the realm moved: asked anew
    world["backend"]["up"] = True
    assert "result" in call(MEMBER, "runtime.workspace.get", workspace_id=TEAM)  # somebody else's ask was answered
    wait_until(lambda: heard[MEMBER], timeout=5)
    assert heard[STRANGER] == [] and "turn_started" in str(heard[MEMBER])


def test_a_busy_agent_does_not_fill_the_lane_of_an_account_that_waits(world, heard, monkeypatch):
    _give_to_the_realm(world["realm"], WORKSPACE)
    asked, answer = threading.Event(), threading.Event()

    def slow(method, url, **kw):
        asked.set()
        assert answer.wait(10)
        return 200, {"allowed": True}

    monkeypatch.setattr(realm_membership, "_request_json", slow)
    _say(monkeypatch, world["local"], working=0)
    assert asked.wait(5)
    last = 3 * asked_pushes.MOST_WAITING
    _say(monkeypatch, "another agent", working="once")
    for turn in range(1, last + 1):
        _say(monkeypatch, world["local"], working=turn)
    assert len(asked_pushes._lanes[MEMBER, False].waiting) <= asked_pushes.MOST_WAITING + 1
    answer.set()
    all_told()
    # The order holds, what is skipped is older, and the quiet agent's one push is not lost among them.
    told = _working(heard[MEMBER])
    assert told[-1] == last and "once" in told
    turns = [turn for turn in told if turn != "once"]
    assert turns == sorted(turns)

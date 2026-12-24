"""A connected Eternia hears which list moved by push, without the frame: workspaces, realms, agents, chats.

Rows RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME (a chat's moves,
its creation included, are ``test_chat_list_moves_push.py``). A real serve socket subscribes with
``runtime.lists.subscribe``; the writes are the stores' own (the verbs Eternia and the CLI call land there),
and each says ``runtime.lists.changed {kind, ...}`` naming the list and the ids that moved.
"""
from __future__ import annotations
from agent_runtime.chat_binding import add_instance

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve import LISTS_CHANGED_METHOD
from tests.agent_runtime.test_chat_list_moves_push import _quiet_follower
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

pytestmark = pytest.mark.timeout(120)

SUBSCRIBE = "runtime.lists.subscribe"


@pytest.fixture(autouse=True)
def _no_earlier_follower():
    _quiet_follower()


def _heard(connection, rid: str) -> list[dict]:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.realm.list", "params": {}})
    frames = []
    while (frame := connection.read_frame()) is not None and frame.get("id") != rid:
        if frame.get("method") == LISTS_CHANGED_METHOD:
            frames.append(frame["params"])
    return frames


def _notices(connection, last, *, count: int = 1, heard: list[dict] | None = None) -> list[dict]:
    """*heard* and the notices after it up to the *count*-th one *last* names; they are read off the event log, so they come after the
    answers of the calls that wrote."""

    connection.set_timeout(15.0)
    heard = list(heard or ())
    while sum(map(last, heard)) < count:
        frame = connection.read_frame()
        assert frame is not None, heard
        if frame.get("method") == LISTS_CHANGED_METHOD:
            heard.append(frame["params"])
    return heard


def _subscribe(connection, rid: str = "sub") -> None:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": SUBSCRIBE, "params": {}})
    assert _read_rpc(connection, rid)["result"] == {"subscribed": True}


def _in_serve(connection, monkeypatch, rid: str, write):
    """Run ``write`` inside the serve, as a verb's write runs there (the store bus is the serve's own); its result
    and the notices this connection heard before the answer."""

    from agent_runtime.serve_methods.serve_rpc import registry
    from agent_runtime.vocabulary import TIER_READ

    done = []
    monkeypatch.setitem(registry._METHODS, "runtime.test.write", lambda rid_, params, context=None: done.append(
        write()) or {"jsonrpc": "2.0", "id": rid_, "result": {}})
    monkeypatch.setitem(registry._METHOD_TIERS, "runtime.test.write", TIER_READ)
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.test.write", "params": {}})
    heard = []
    while (frame := connection.read_frame()) is not None and frame.get("id") != rid:
        if frame.get("method") == LISTS_CHANGED_METHOD:
            heard.append(frame["params"])
    assert frame is not None and "result" in frame
    return done[0], heard


def _of(heard: list[dict], kind: str) -> list[dict]:
    return [notice for notice in heard if notice["kind"] == kind]


def test_a_workspace_or_realm_write_pushes_a_notice_naming_its_list(isolate_agent_runtime_root, monkeypatch):
    """KILLING MUTATIONS (each seen red): the follower not telling ``_list_move``'s notice -> nothing heard; the
    ``slots.`` types left out of its table -> a workspace's folder slots go unheard."""

    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.workspaces import load_document, write_document

    def _writes():
        realm = RealmStore().create(name="Side realm")
        workspace = WorkspaceStore().create(name="Team", realm_id=realm.id)
        WorkspaceStore().rename(workspace.id, "Team two")
        write_document(workspace.id, load_document(workspace.id))
        RealmStore().set_active(realm.id)
        return realm, workspace

    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="bystander") as (bystander, _):
        _subscribe(watcher)
        (realm, workspace), heard = _in_serve(watcher, monkeypatch, "writes", _writes)
        heard = _notices(watcher, lambda notice: notice.get("change") == "realm.activated", heard=heard)
        watcher.send({"jsonrpc": "2.0", "id": "stop", "method": SUBSCRIBE, "params": {"watch": False}})
        assert _read_rpc(watcher, "stop")["result"] == {"subscribed": False}
        _subscribe(bystander)
        WorkspaceStore().rename(workspace.id, "Team three")  # outside the serve: as the command line writes
        heard_by_the_next = _notices(bystander, lambda notice: True)
        heard_after_stop = _heard(watcher, "after")

    workspaces = [(notice["workspace_id"], notice["change"]) for notice in _of(heard, "workspaces")]
    assert workspaces.count((workspace.id, "workspace.created")) == 1
    assert workspaces.count((workspace.id, "workspace.updated")) == 1  # the rename
    assert workspaces.count((workspace.id, "slots.written")) == 1
    assert {notice.get("realm_id") for notice in _of(heard, "workspaces")
            if notice["change"] == "workspace.created"} == {realm.id}
    realms = [(notice["realm_id"], notice["change"]) for notice in _of(heard, "realms")]
    assert (realm.id, "realm.created") in realms
    assert (realm.id, "realm.activated") in realms
    assert {notice["kind"] for notice in heard} == {"workspaces", "realms"}
    # The bystander heard nothing of what was written before it subscribed.
    assert heard_by_the_next == [{"kind": "workspaces", "workspace_id": workspace.id, "change": "workspace.updated"}]
    assert heard_after_stop == []


def test_an_office_write_of_the_serve_itself_is_told_once(isolate_agent_runtime_root, monkeypatch, caplog):
    """And a damaged office line in the log costs no other line's notice.

    KILLING MUTATIONS (each seen red): ``_store_wrote`` keeping no office event -> told by the office and the follower;
    the follower not asking whether the line names a workspace -> it gives up the read and skips the log."""

    from agent_runtime.office import OfficeStore
    from agent_runtime.store import EventLog, WorkspaceStore
    from agent_runtime.vocabulary import Event

    workspace = WorkspaceStore().create(name="Team")
    OfficeStore().ensure_surface(workspace.id, created_by="seed")
    actor = {"persona_id": "qa", "persona_instance_id": "personainst_qa_agent_9c8a382f", "items": [
        {"item_id": "personainst_qa_agent_9c8a382f", "kind": "agent", "persona_id": "qa", "position": [1.0, 2.0],
         "scale": 1.0}]}

    def _write():
        EventLog().append(Event(workspace.created_at, "office.surface.created", None, None, None, {"workspace_id": []}))
        OfficeStore().upsert_actor_outcome(workspace.id, actor, updated_by="operator")
        WorkspaceStore().rename(workspace.id, "Team two")  # the log's next line: its notice comes after the office's

    with running_serve() as handle, client(handle, name="watcher") as (watcher, _):
        _subscribe(watcher)
        watcher.send({"jsonrpc": "2.0", "id": "map", "method": "runtime.office.subscribe",
                      "params": {"workspace_id": workspace.id}})
        assert "result" in _read_rpc(watcher, "map")
        read, methods = watcher.read_frame, []
        monkeypatch.setattr(watcher, "read_frame", lambda: (
            methods.append(((frame := read()) or {}).get("method")), frame)[1])
        _, heard = _in_serve(watcher, monkeypatch, "write", _write)
        _notices(watcher, lambda notice: notice["kind"] == "workspaces", heard=heard)

    assert methods.count("runtime.office.patch") == 1
    assert "follower read failed" not in caplog.text


def test_an_agent_added_renamed_placed_or_retired_pushes_one_agents_notice(isolate_agent_runtime_root, monkeypatch):
    """Each list-row write of an agent says so once, naming the workspaces it left or joined, whether another
    process wrote it (the writes outside the serve here reach it by the event log alone, as the command line's do)
    or the serve itself; a state-only write says nothing, and a profile's edit names the profile.

    KILLING MUTATIONS (each seen red): the instance store's ``_write`` not calling ``listing_changed`` (the add,
    rename and move go unheard); ``retire`` not calling it (the retire goes unheard); the follower
    not telling ``persona.updated`` (the profile's edit goes unheard)."""

    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.vocabulary import AgentPersona

    store = PersonaInstanceStore()
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _):
        _subscribe(watcher)
        agent = add_instance(store, persona_id="dev", placement_id="team_agent_1", display_name="Dev")
        store.patch_fields(agent.id, workspace_id="ws_one")
        _, heard = _in_serve(watcher, monkeypatch, "rename",
                             lambda: store.patch_fields(agent.id, display_name="Dev renamed"))
        store.patch_fields(agent.id, workspace_id="ws_two")
        store.patch_fields(agent.id, token_budget_used=5)
        store.retire(agent.id)
        AgentStore().save(AgentPersona(id="dev", display_name="Dev", role="agent"))
        heard = _of(_notices(watcher, lambda notice: "persona_id" in notice, heard=heard), "agents")

    # The removal says so, after its record is written: Eternia asks who did it (``test_agent_removals``).
    said = {"kind": "agents", "persona_instance_id": agent.id}
    assert heard == [{**said, "workspace_ids": workspaces}
                     for workspaces in ([], ["ws_one"], ["ws_one"], ["ws_one", "ws_two"])
                     ] + [{**said, "workspace_ids": ["ws_two"], "change": "retired"}, {"kind": "agents", "persona_id": "dev"}]


@pytest.mark.parametrize("edit,heard_expected", [
    ({"provider": "openrouter", "model": "fixture/model-b"}, True),  # set_model and the agent_default select
    ({"skills": ["local/fixture-skill"]}, True),                          # a skills edit through update_profile
    ({"current_chat_goal": "a goal"}, False),                       # a profile write the agent list does not show
], ids=["model", "skills", "goal-only"])
def test_an_agents_model_or_skills_change_pushes_one_agents_notice(isolate_agent_runtime_root, edit, heard_expected):
    """Row RT-FU-AN-AGENTS-MODEL-SKILLS-OR-A-CHATS-PERMISSION-CHANGE-TELLS-THE-LISTS. ``update_profile`` is the one
    store door ``runtime.persona.instance.set_model``, the ``agent_default`` select and
    ``runtime.persona.instance.update_profile`` reach. KILLING MUTATION (seen red): the model lane and
    ``skill_overrides`` left out of the store's ``_LISTING_FIELDS`` -> the model and skills edits go unheard."""

    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    agent = add_instance(store, persona_id="dev", placement_id="team_agent_1", display_name="Dev")
    store.patch_fields(agent.id, workspace_id="ws_one")
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _):
        _subscribe(watcher)
        store.update_profile(agent.id, requested_by="operator", **edit)
        store.patch_fields(agent.id, workspace_id=None)  # what comes next: the edit's own notice stands before it
        heard = _of(_notices(watcher, lambda notice: True, count=1 + heard_expected), "agents")

    edited, left = ({"kind": "agents", "persona_instance_id": agent.id, "workspace_ids": ["ws_one"]} for _ in range(2))
    assert heard == ([edited, left] if heard_expected else [left])


@pytest.mark.parametrize("params,reason", [({}, "no_push_channel"), ({"watch": "yes"}, "invalid_params"),
                                           ({"kind": "agents"}, "invalid_params")])
def test_a_bad_or_unpushable_subscribe_is_refused(isolate_agent_runtime_root, params, reason):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": SUBSCRIBE, "params": params})
    assert reply["error"]["data"]["reason"] == reason

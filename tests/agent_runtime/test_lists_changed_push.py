"""A connected Eternia hears which list moved by push, without the frame: workspaces, realms, agents, chats.

Rows RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME and
RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME. A real serve socket subscribes with
``runtime.lists.subscribe``; the writes are the stores' own (the verbs Eternia and the CLI call land there),
and each says ``runtime.lists.changed {kind, ...}`` naming the list and the ids that moved.
"""
from __future__ import annotations

import pytest

from agent_runtime import serve_rpc
from agent_runtime.serve_workspace_subscriptions import LISTS_CHANGED_METHOD
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

pytestmark = pytest.mark.timeout(120)

SUBSCRIBE = "runtime.lists.subscribe"


def _heard(connection, rid: str) -> list[dict]:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.realm.list", "params": {}})
    frames = []
    while (frame := connection.read_frame()) is not None and frame.get("id") != rid:
        if frame.get("method") == LISTS_CHANGED_METHOD:
            frames.append(frame["params"])
    return frames


def _subscribe(connection, rid: str = "sub") -> None:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": SUBSCRIBE, "params": {}})
    assert _read_rpc(connection, rid)["result"] == {"subscribed": True}


def _of(heard: list[dict], kind: str) -> list[dict]:
    return [notice for notice in heard if notice["kind"] == kind]


def test_a_workspace_or_realm_write_pushes_a_notice_naming_its_list(isolate_agent_runtime_root):
    """KILLING MUTATION (seen red): ``emit_store_event`` not telling its listeners -> nothing heard."""

    from agent_runtime.store import RealmStore, WorkspaceStore

    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="bystander") as (bystander, _):
        _subscribe(watcher)
        realm = RealmStore().create(name="Side realm")
        workspace = WorkspaceStore().create(name="Team", realm_id=realm.id)
        WorkspaceStore().rename(workspace.id, "Team two")
        RealmStore().set_active(realm.id)
        heard = _heard(watcher, "after")
        heard_by_bystander = _heard(bystander, "after2")
        watcher.send({"jsonrpc": "2.0", "id": "stop", "method": SUBSCRIBE, "params": {"watch": False}})
        assert _read_rpc(watcher, "stop")["result"] == {"subscribed": False}
        WorkspaceStore().rename(workspace.id, "Team three")
        heard_after_stop = _heard(watcher, "after3")

    workspaces = [(notice["workspace_id"], notice["change"]) for notice in _of(heard, "workspaces")]
    assert workspaces.count((workspace.id, "workspace.created")) == 1
    assert workspaces.count((workspace.id, "workspace.updated")) == 1  # the rename
    assert {notice.get("realm_id") for notice in _of(heard, "workspaces")
            if notice["change"] == "workspace.created"} == {realm.id}
    realms = [(notice["realm_id"], notice["change"]) for notice in _of(heard, "realms")]
    assert (realm.id, "realm.created") in realms
    assert (realm.id, "realm.activated") in realms
    assert {notice["kind"] for notice in heard} == {"workspaces", "realms"}
    assert heard_by_bystander == []
    assert heard_after_stop == []


def test_an_agent_added_renamed_placed_or_retired_pushes_one_agents_notice(isolate_agent_runtime_root):
    """Each list-row write of an agent says so once, naming the workspaces it left or joined; a state-only
    write says nothing.

    KILLING MUTATIONS (each seen red): the instance store's ``_write`` not calling
    ``instance_listing_changed`` (the add, rename and move go unheard); ``_archive_instance_row`` not calling it
    (the retire goes unheard)."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import WorkerSessionState

    store = PersonaInstanceStore()
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _):
        _subscribe(watcher)
        agent = store.add_instance(persona_id="dev", placement_id="team_agent_1", display_name="Dev")
        store.patch_fields(agent.id, workspace_id="ws_one")
        added = _of(_heard(watcher, "a1"), "agents")
        store.patch_fields(agent.id, display_name="Dev renamed")
        renamed = _of(_heard(watcher, "a2"), "agents")
        store.patch_fields(agent.id, workspace_id="ws_two")
        moved = _of(_heard(watcher, "a3"), "agents")
        store.patch_fields(agent.id, state=WorkerSessionState.RUNNING)
        state_only = _of(_heard(watcher, "a4"), "agents")
        store.retire(agent.id)
        retired = _of(_heard(watcher, "a5"), "agents")

    assert added == [{"kind": "agents", "persona_instance_id": agent.id, "workspace_ids": []},
                     {"kind": "agents", "persona_instance_id": agent.id, "workspace_ids": ["ws_one"]}]
    assert renamed == [{"kind": "agents", "persona_instance_id": agent.id, "workspace_ids": ["ws_one"]}]
    assert moved == [{"kind": "agents", "persona_instance_id": agent.id, "workspace_ids": ["ws_one", "ws_two"]}]
    assert state_only == []
    assert retired == [{"kind": "agents", "persona_instance_id": agent.id, "workspace_ids": ["ws_two"]}]


def test_a_new_chat_pushes_one_chats_notice(isolate_agent_runtime_root, tmp_path):
    """KILLING MUTATION (seen red): ``ensure_persona_chat_session`` not calling ``chat_listed`` -> unheard."""

    from agent_runtime.agents import persona_chat_session_id_for
    from agent_runtime.persona_chat_durability import ensure_persona_chat_session
    from hermes_state import SessionDB

    db = SessionDB(tmp_path / "state.db")
    session_id = persona_chat_session_id_for("personainst_dev_1")
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _):
        _subscribe(watcher)
        assert ensure_persona_chat_session(session_db=db, session_id=session_id, persona_id="dev", required=True)
        first = _of(_heard(watcher, "c1"), "chats")
        assert ensure_persona_chat_session(session_db=db, session_id=session_id, persona_id="dev", required=True)
        again = _of(_heard(watcher, "c2"), "chats")

    assert first == [{"kind": "chats", "persona_instance_id": "personainst_dev_1", "session_id": session_id,
                      "change": "created"}]
    assert again == []


@pytest.mark.parametrize("params,reason", [({}, "no_push_channel"), ({"watch": "yes"}, "invalid_params"),
                                           ({"kind": "agents"}, "invalid_params")])
def test_a_bad_or_unpushable_subscribe_is_refused(isolate_agent_runtime_root, params, reason):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": SUBSCRIBE, "params": params})
    assert reply["error"]["data"]["reason"] == reason

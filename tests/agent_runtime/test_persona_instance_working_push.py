"""Eternia reads whether each agent is working as Hermes judges it, and hears the change by push.

Row RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE (the working
half). Two agents in one workspace; the session owner starts and ends a turn of one of them; the list call and a real
serve socket's ``runtime.persona.instance.changed`` frames say which agent works.
"""
from __future__ import annotations

from contextlib import closing

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.agents import instance_may_have_changed
from agent_runtime.serve import PERSONA_INSTANCE_CHANGED_METHOD, PERSONA_INSTANCE_SUBSCRIPTIONS
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

pytestmark = pytest.mark.timeout(120)

OTHER_WORKSPACE = "ws_other_team"


def _result(method: str, params: dict) -> dict:
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params})
    assert "error" not in reply, reply
    return reply["result"]


@pytest.fixture
def two_agents(isolate_agent_runtime_root, recorded_owner):  # noqa: F811
    """Two agents and the first one's chat; ``(owner, chat, first, second)``."""
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    AgentStore().save(AgentPersona(id="dev", display_name="Dev Agent", role="dev"))
    _seed_workspace()
    _seed_workspace(OTHER_WORKSPACE)
    ids = [_result("runtime.agent.create", {"persona_id": "dev", "workspace_id": WORKSPACE,
                                            "idempotency_key": name, "display_name": name})["persona_instance_id"]
           for name in ("Talker", "Idler")]
    chat = f"persona_chat_{ids[0]}_aaaaaaaaaaaa"
    with closing(chat_store()) as db:
        stored_chat(db, chat, "dev", persona_instance_id=ids[0])
    return recorded_owner, chat, *ids


def _working(workspace_id: str = WORKSPACE) -> dict[str, bool]:
    rows = _result("runtime.persona.instance.list", {"workspace_id": workspace_id})["persona_instances"]
    return {row["persona_instance_id"]: row["working"] for row in rows}


def _statuses(instance_id):
    rows = _result("runtime.persona.instance.list", {"workspace_id": WORKSPACE})["persona_instances"]
    detail = _result("runtime.persona.instance.detail", {"instance_id": instance_id})
    return next(row["status"] for row in rows if row["persona_instance_id"] == instance_id), detail["status"]


def _changes(connection, until) -> list[dict]:
    """Every ``changed`` frame the connection carries up to the first frame ``until`` holds for."""
    frames = []
    while (frame := connection.read_frame()) is not None:
        if frame.get("method") == PERSONA_INSTANCE_CHANGED_METHOD:
            frames.append(frame["params"])
        if until(frame):
            return frames
    raise AssertionError(f"the connection closed after {frames}")


def _changes_so_far(connection, rid: str) -> list[dict]:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.persona.instance.list",
                     "params": {"workspace_id": WORKSPACE}})
    return _changes(connection, lambda frame: frame.get("id") == rid)


def _is_change(frame) -> bool:
    return frame.get("method") == PERSONA_INSTANCE_CHANGED_METHOD


def test_the_list_says_which_agent_is_mid_turn(two_agents):
    """Killing mutation: drop ``working`` from the list rows (roster) -> KeyError, red."""
    owner, chat, talker, idler = two_agents

    assert _working() == {talker: False, idler: False}
    owner.start(chat)
    assert _working() == {talker: True, idler: False}
    owner.end(chat)
    assert _working() == {talker: False, idler: False}


def test_a_subscriber_hears_each_turn_start_and_end_once_and_another_workspace_hears_none(two_agents):
    """MUTATION: drop ``_light(agent)`` after ``tell_chat_activity`` in ``owner_activity.hear_turns`` -> no start frame, red."""
    owner, chat, talker, idler = two_agents

    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="elsewhere") as (elsewhere, _):
        watcher.send({"jsonrpc": "2.0", "id": "sub", "method": "runtime.persona.instance.subscribe",
                      "params": {"workspace_id": WORKSPACE}})
        answer = _read_rpc(watcher, "sub")["result"]
        elsewhere.send({"jsonrpc": "2.0", "id": "sub2", "method": "runtime.persona.instance.subscribe",
                        "params": {"workspace_id": OTHER_WORKSPACE}})
        assert _read_rpc(elsewhere, "sub2")["result"]["persona_instances"] == []

        owner.start(chat)
        heard = _changes(watcher, _is_change)
        active = _statuses(talker)
        owner.end(chat)
        heard += _changes(watcher, _is_change)
        idle = _statuses(talker)
        heard += _changes_so_far(watcher, "after")
        heard_elsewhere = _changes_so_far(elsewhere, "after2")

    assert answer["subscribed"] is True
    assert {row["persona_instance_id"]: row["working"] for row in answer["persona_instances"]} == {
        talker: False, idler: False}
    assert active == ("running", "running") and idle == ("idle", "idle")
    assert heard == [
        {"workspace_id": WORKSPACE, "persona_instance_id": talker, "state": heard[0]["state"],
         "working": True, "status": active[0]},
        {"workspace_id": WORKSPACE, "persona_instance_id": talker, "state": heard[0]["state"],
         "working": False, "status": idle[0]},
    ]
    assert heard_elsewhere == []


def test_a_short_reply_that_was_over_before_its_start_was_heard_still_ends_for_who_saw_it_run(two_agents):
    """The start and the end of a short turn are often heard in one look at the event log, both with the agent idle again.
    Whoever listed the agents in between saw it run, and stayed on "Computing" (seen live 2026-12-23).

    MUTATION: push only a ``working`` that differs from the last one pushed -> nothing is said here, red."""
    owner, chat, talker, _idler = two_agents
    heard: list[dict] = []

    def tell() -> list[bool]:
        heard.clear()
        instance_may_have_changed(talker)
        return [frame["params"]["working"] for frame in heard]

    PERSONA_INSTANCE_SUBSCRIPTIONS.register("watcher", heard.append, WORKSPACE)
    try:
        tell()  # an earlier reply's end
        owner.start(chat)
        assert _working()[talker] is True
        owner.end(chat)
        assert tell() == [False]
    finally:
        PERSONA_INSTANCE_SUBSCRIPTIONS.release("watcher")


def test_a_caller_with_no_push_channel_is_refused(two_agents):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": "runtime.persona.instance.subscribe",
                                      "params": {"workspace_id": WORKSPACE}})
    assert reply["error"]["data"]["reason"] == "no_push_channel"


def test_a_side_question_lights_no_agent_but_still_guards_it(two_agents, monkeypatch, tmp_path):
    """It runs beside the chats and names none, so its end is told to nobody: a light it set would stay on."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.agents.identity.persona_assignments import in_turn
    from agent_runtime.store import OwnerChat, OwnerWork

    _, _, talker, _ = two_agents
    agent = PersonaInstanceStore().get(talker)
    profile = AgentStore().get(agent.persona_id).hermes_profile or "default"
    aside = OwnerWork((OwnerChat(profile, tmp_path, ""),))
    monkeypatch.setattr(in_turn, "shown_work", lambda: aside)
    monkeypatch.setattr(in_turn, "owner_work", lambda: aside)
    assert not any(_working().values())
    assert in_turn.agent_in_turn(agent)

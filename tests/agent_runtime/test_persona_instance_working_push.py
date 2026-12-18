"""Eternia reads whether each agent is working as Hermes judges it, and hears the change by push.

Row RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE (the working
half). Two agents in one workspace; one starts and ends a chat turn through the real turn journal
and ``ChatTurnPresence``; the list call and a real serve socket's ``runtime.persona.instance.changed``
frames say which agent works.
"""
from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve import PERSONA_INSTANCE_CHANGED_METHOD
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
def two_agents(isolate_agent_runtime_root):
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    AgentStore().save(AgentPersona(id="dev", display_name="Dev Agent", role="dev", model=None, provider=None,
                                   api_mode=None, system_prompt_path=""))
    _seed_workspace()
    _seed_workspace(OTHER_WORKSPACE)
    ids = [_result("runtime.agent.create", {"persona_id": "dev", "workspace_id": WORKSPACE,
                                            "idempotency_key": name, "display_name": name})["persona_instance_id"]
           for name in ("Talker", "Idler")]
    return ids


class _Turn:
    """One chat turn of an agent through the real journal and presence publishes."""

    def __init__(self, instance_id: str) -> None:
        from agent_runtime.chat_turn import ChatTurnPresence

        self.instance_id, self.presence = instance_id, ChatTurnPresence()
        self.keys = {"session_id": f"persona_chat_{instance_id}_root", "client_message_id": "m1", "turn_id": "m1"}

    def _journal(self, state: str) -> None:
        from agent_runtime.chat_turn import MissionChatTurnPersistOutcome, transition_mission_chat_turn

        assert transition_mission_chat_turn(**self.keys, state=state, metadata={
            "persona_instance_id": self.instance_id, "root_chat_session_id": self.keys["session_id"]},
        ) == MissionChatTurnPersistOutcome.PERSISTED

    def start(self) -> None:
        self._journal("pending")
        self._journal("executing")
        assert self.presence.publish_started(persona_id="dev", persona_instance_id=self.instance_id, **self.keys)

    def end(self) -> None:
        self._journal("native_committed")
        assert self.presence.publish_ended()


def _working(workspace_id: str = WORKSPACE) -> dict[str, bool]:
    rows = _result("runtime.persona.instance.list", {"workspace_id": workspace_id})["persona_instances"]
    return {row["persona_instance_id"]: row["working"] for row in rows}


def _statuses(instance_id):
    rows = _result("runtime.persona.instance.list", {"workspace_id": WORKSPACE})["persona_instances"]
    detail = _result("runtime.persona.instance.detail", {"instance_id": instance_id})
    return next(row["status"] for row in rows if row["persona_instance_id"] == instance_id), detail["status"]


def _drain_until_reply(connection, rid: str) -> list[dict]:
    """Every ``changed`` frame the connection carries before the reply to a round trip ``rid``."""
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.persona.instance.list",
                     "params": {"workspace_id": WORKSPACE}})
    frames = []
    while (frame := connection.read_frame()) is not None and frame.get("id") != rid:
        if frame.get("method") == PERSONA_INSTANCE_CHANGED_METHOD:
            frames.append(frame["params"])
    return frames


def test_the_list_says_which_agent_is_mid_turn(two_agents):
    """Killing mutation: drop ``working`` from the list rows (roster) -> KeyError, red."""
    talker, idler = two_agents
    turn = _Turn(talker)

    assert _working() == {talker: False, idler: False}
    turn.start()
    assert _working() == {talker: True, idler: False}
    turn.end()
    assert _working() == {talker: False, idler: False}


def test_a_subscriber_hears_each_turn_start_and_end_once_and_another_workspace_hears_none(two_agents):
    """Killing mutation: drop ``_instance_may_have_changed`` from ``publish_started`` -> no start frame, red."""
    talker, idler = two_agents
    turn = _Turn(talker)

    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="elsewhere") as (elsewhere, _):
        watcher.send({"jsonrpc": "2.0", "id": "sub", "method": "runtime.persona.instance.subscribe",
                      "params": {"workspace_id": WORKSPACE}})
        answer = _read_rpc(watcher, "sub")["result"]
        elsewhere.send({"jsonrpc": "2.0", "id": "sub2", "method": "runtime.persona.instance.subscribe",
                        "params": {"workspace_id": OTHER_WORKSPACE}})
        assert _read_rpc(elsewhere, "sub2")["result"]["persona_instances"] == []

        turn.start()
        active = _statuses(talker)
        turn.end()
        idle = _statuses(talker)
        heard = _drain_until_reply(watcher, "after")
        heard_elsewhere = _drain_until_reply(elsewhere, "after2")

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


def test_waiting_for_a_person_stays_blocked_and_finished_work_is_complete(two_agents):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import WorkerSessionState

    store = PersonaInstanceStore()
    seat = store.get(two_agents[0])
    seat.state = WorkerSessionState.WAITING_ON_HUMAN
    store.update(seat)
    assert _statuses(seat.id) == ("blocked", "blocked")
    seat.state = WorkerSessionState.COMPLETED
    store.update(seat)
    assert _statuses(seat.id) == ("completed", "completed")


def test_a_state_write_pushes_the_agents_change(two_agents):
    """Killing mutation: drop ``instance_may_have_changed`` from the store's write -> no frame, red."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import WorkerSessionState

    _talker, idler = two_agents
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _):
        watcher.send({"jsonrpc": "2.0", "id": "sub", "method": "runtime.persona.instance.subscribe",
                      "params": {"workspace_id": WORKSPACE}})
        _read_rpc(watcher, "sub")
        store = PersonaInstanceStore()
        instance = store.get(idler)
        instance.state = WorkerSessionState.RUNNING
        store.update(instance)
        store.update(store.get(idler))  # an unchanged write pushes nothing
        heard = _drain_until_reply(watcher, "after")

    assert heard == [{"workspace_id": WORKSPACE, "persona_instance_id": idler, "state": "running", "working": True, "status": "running"}]


def test_a_caller_with_no_push_channel_is_refused(two_agents):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": "runtime.persona.instance.subscribe",
                                      "params": {"workspace_id": WORKSPACE}})
    assert reply["error"]["data"]["reason"] == "no_push_channel"

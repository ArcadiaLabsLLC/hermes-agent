"""Stop and "Send to background" on one tool call of a turn the session owner runs, asked through the running-now verbs
Eternia already calls: the strip's row, its Stop, the background and its Stop, and a Stop that comes after the end.

A real authority runs the turns of one account's chat, and of another account's beside it. The rows name a turn by its
submission id and the owner by its admission id, so nothing here is found in this process but through the owner's calls.
"""

from __future__ import annotations

import json
import threading
import time
import uuid

import pytest

from agent_runtime import rpc_methods
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.test_authority_chat_verbs import CONVERSATION, MINE, OTHER, _reason, chat
from tests.agent_runtime.test_authority_turn_policy import persona_turns

CANCEL, PROMOTE, PEEK = "runtime.work.cancel", "runtime.work.background.promote", "runtime.work.running.peek"
SCOPED = "runtime.work.running.scoped"
TOO_LATE = ("ok", "already_finished")
pytestmark = pytest.mark.timeout(240)  # a real gateway start and its turns


class _Desk:
    """The verbs, as this computer's console or as a paired device of an account; and turns to press Stop on."""

    def __init__(self, authority, model, chat, monkeypatch):
        from agent_runtime import chat_turn
        from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, TIER_CONSOLE, RpcCaller
        from tests.agent_runtime.test_device_chat_link import _pair

        self.authority, self.model, self.chat = authority, model, chat
        client = chat_turn.AuthorityClient(authority.held["runner"], authority.loop)  # no socket to dial here
        monkeypatch.setattr(chat_turn, "AuthorityClient", lambda: client, raising=False)
        self.mine, self.other = (
            RpcCaller(kind=CALLER_DEVICE, device_id=_pair(scope).device_id, device_tier=TIER_CONSOLE,
                      device_kind=DEVICE_KIND_DEVICE, transport="gateway") for scope in (MINE, OTHER))

    def ask(self, method, caller=LOCAL_CONSOLE, **params):
        late = []
        context = RpcContext(caller=caller, spawn_reply=lambda reply: late.append(reply()) or True,
                             interrupt_operator=lambda *_: False)
        reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
        return late[0] if late else reply

    def rows(self, kind, caller=LOCAL_CONSOLE, session=None):
        rows = self.ask(SCOPED, caller, session_id=session or self.chat["session_id"])["result"]["rows"]
        return [row for row in rows if row["kind"] == kind and not row.get("finished_at")]

    def send(self, *script, session=None):
        self.model.requests.clear()
        self.model.script = list(script)
        turn = threading.Thread(target=self.authority.turn, kwargs={"session_id": session or self.chat["session_id"]})
        turn.start()
        return turn

    def results(self):
        return [str(result) for result in self.model.tool_results()]


def _until(found, seconds=60):
    deadline = time.monotonic() + seconds
    while not (value := found()):
        assert time.monotonic() < deadline, found
        time.sleep(0.05)
    return value


@pytest.fixture
def desk(persona_turns, chat, monkeypatch):
    authority, model, _persona = persona_turns
    return _Desk(authority, model, chat, monkeypatch)


def _shell(command):
    return {"tool": "terminal", "args": {"command": command, "timeout": 60}}


def test_stop_ends_the_one_command_and_the_reply_goes_on(desk):
    turn = desk.send(_shell("echo STARTED; sleep 50"), {"text": "carried on"})
    [call] = _until(lambda: [row for row in desk.rows("tool_call") if "STARTED" in str(row.get("tail_preview"))])
    [reply] = desk.rows("chat_turn")
    # What the strip under the tool card matches and shows.
    assert (call["parent_work_id"], call["tool_call_id"], call["cancellable"]) == (reply["work_id"], "call_1", True)
    assert (call["tool_name"], call["timeout_seconds"]) == ("terminal", 60) and "sleep 50" in call["command"]
    tool = reply["current_tool"]
    assert (tool["name"], tool["call_id"], tool["promotable"]) == ("terminal", "call_1", False)
    assert call["owner"]["session_id"] == desk.chat["session_id"]
    assert "STARTED" in desk.ask(PEEK, desk.mine, work_id=call["work_id"])["result"]["tail"]

    assert desk.rows("tool_call", desk.other) == []
    for method in (PEEK, CANCEL, PROMOTE):
        assert _reason(desk.ask(method, desk.other, work_id=call["work_id"])) == "not_found", method

    stopped = desk.ask(CANCEL, desk.mine, work_id=call["work_id"])["result"]
    assert (stopped["status"], stopped["stopped"], stopped["turn_continues"]) == ("cancelled", "tool_call", True)
    turn.join(20)
    assert not turn.is_alive() and len(desk.model.requests) == 2  # the reply read the result and went on
    assert "interrupted" in desk.results()[-1]

    # Too late: the command, and the reply it was in. Said to the chat's account and the console, to nobody else.
    for work_id in (call["work_id"], reply["work_id"]):
        for caller in (desk.mine, LOCAL_CONSOLE):
            late = desk.ask(CANCEL, caller, work_id=work_id)["result"]
            assert (late["status"], late["outcome"]) == TOO_LATE
        # MUTATION: skip ``sees`` in ``ended_on_the_owner`` and the other account is told the turn ran.
        assert _reason(desk.ask(CANCEL, desk.other, work_id=work_id)) == "not_found"
    assert _reason(desk.ask(CANCEL, work_id="chat_turn:never-was")) == "not_found"


def test_a_late_stop_of_a_command_leaves_the_reply_and_its_next_command_running(desk):
    turn = desk.send(_shell("sleep 0.3"), _shell("sleep 6; echo KEPT"), {"text": "ok"})
    [first] = _until(lambda: desk.rows("tool_call"))
    [second] = _until(lambda: [row for row in desk.rows("tool_call") if row["work_id"] != first["work_id"]])
    late = desk.ask(CANCEL, desk.mine, work_id=first["work_id"])["result"]
    assert (late["status"], late["outcome"]) == TOO_LATE
    assert [row["work_id"] for row in desk.rows("tool_call")] == [second["work_id"]]
    turn.join(40)
    assert "KEPT" in desk.results()[-1]


def test_messages_that_waited_together_are_one_row_named_by_the_first(desk):
    """The app shows such a turn under its first message, and the owner runs it under that one's admission."""
    first = desk.send({"sleep": 3, "text": "one"}, _shell("echo STARTED; sleep 50"), {"text": "both"})
    _until(lambda: desk.rows("chat_turn"))
    waiting = [threading.Thread(target=desk.authority.turn, args=(text,), kwargs={
        "session_id": desk.chat["session_id"], "submission_id": text}) for text in ("alpha", "beta")]
    for sender in waiting:
        sender.start()
        time.sleep(0.5)
    [call] = _until(lambda: desk.rows("tool_call"))
    assert "beta" in str(desk.model.requests[-1]["messages"][-1])  # one turn answers both
    # MUTATION: name the row by the newest message and the app finds no row for its card.
    assert call["work_id"] == "tool_call:alpha:" + call["tool_call_id"]
    assert desk.ask(CANCEL, desk.mine, work_id=call["work_id"])["result"]["status"] == "cancelled"
    for turn in (first, *waiting):
        turn.join(30)
        assert not turn.is_alive()


def test_the_chats_own_stop_reaches_the_owners_reply_and_says_when_it_was_too_late(desk):
    turn = desk.send({"sleep": 20, "text": "too late"})
    [reply] = _until(lambda: desk.rows("chat_turn"))
    named = {**desk.chat, "turn_request_id": reply["work_id"].partition(":")[2]}
    stop = CONVERSATION + "stop"
    assert _reason(desk.ask(stop, **named, client_scope=OTHER)) == "conversation_owner_changed"
    assert desk.rows("chat_turn")
    told = desk.ask(stop, **named, client_scope=MINE)["result"]
    assert (told["outcome"], told["owner_observed"], told["stopped"]) == ("stop_requested", True, "turn")
    turn.join(15)
    assert not turn.is_alive()
    assert desk.ask(stop, **named, client_scope=MINE)["result"]["outcome"] == "finished"
    assert _reason(desk.ask(stop, **{**named, "turn_request_id": "never-was"}, client_scope=MINE)) \
        == "execution_not_admitted"


@pytest.fixture
def slow_tool(monkeypatch):
    """``search_files`` answers when told to, or stops when its thread is interrupted, as a long MCP call does."""
    from tools import registry as registry_module
    from tools.context import is_interrupted

    answer = threading.Event()

    def handler(args, **_):
        while not answer.wait(0.05):
            if is_interrupted():
                return json.dumps({"error": "interrupted"})
        return json.dumps({"found": "NEEDLE"})

    entry = registry_module.registry.get_entry("search_files")
    monkeypatch.setattr(entry, "handler", handler)
    yield answer
    answer.set()


def test_a_long_call_goes_to_the_background_and_is_stopped_there(desk, slow_tool):
    turn = desk.send({"tool": "search_files", "args": {"pattern": "x"}}, {"text": "meanwhile"}, {"text": "noted"})
    [reply] = _until(lambda: [row for row in desk.rows("chat_turn") if (row.get("current_tool") or {}).get("promotable")])
    aim = {"work_id": reply["work_id"], "tool_call_id": reply["current_tool"]["call_id"]}
    assert _reason(desk.ask(PROMOTE, desk.other, **aim)) == "not_found"
    assert _reason(desk.ask(PROMOTE, desk.mine, **{**aim, "tool_call_id": "call_9"})) == "not_promotable"
    assert desk.ask(PROMOTE, desk.mine, **aim)["result"]["outcome"] == "promote_requested"
    turn.join(20)
    assert not turn.is_alive() and "running_in_background" in desk.results()[0]

    # MUTATION: keep the owner's own key as the row's session and the chat's account does not see it.
    [call] = _until(lambda: desk.rows("tool_call", desk.mine))
    assert (call["background"], call["cancellable"], call["tool_call_id"]) == (True, True, "call_1")
    assert call["owner"]["persona_instance_id"] == desk.chat["persona_instance_id"]
    assert desk.rows("tool_call", desk.other) == []
    assert _reason(desk.ask(CANCEL, desk.other, work_id=call["work_id"])) == "not_found"
    assert desk.ask(CANCEL, desk.mine, work_id=call["work_id"])["result"]["status"] == "cancel_requested"
    # The chat is told by a turn of its own, as for any background work.
    _until(lambda: any("(cancelled)" in json.dumps(body["messages"]) for body in desk.model.requests))


def test_the_owner_acts_only_on_a_call_of_the_chat_that_is_named(desk, slow_tool):
    """The owner's calls themselves: a caller that may control one chat reaches no other through it."""
    authority = desk.authority

    async def second():
        rpc, _ = await authority.client()
        made = await rpc("session.create", request_id=uuid.uuid4().hex, cwd=str(authority.home), source="gui",
                         follow_profile_config=True)
        return made["session_id"]

    def owner(method, refused=False, **params):
        async def call():
            rpc, _ = await authority.client()
            return await rpc("plugin.eternia-harness.running." + method, refused=refused, **params)
        return authority.run(call())

    from agent_runtime.running_work.running.owner_running import owner_turns

    bystander, session = authority.run(second()), desk.chat["session_id"]
    turn = desk.send({"tool": "search_files", "args": {"pattern": "x"}}, {"text": "ok"}, {"text": "noted"})
    _until(lambda: [row for row in desk.rows("chat_turn") if (row.get("current_tool") or {}).get("promotable")])
    [running] = owner_turns()[0]
    aim = {"turn_id": running.admission_id, "call_id": "call_1"}
    # MUTATION: drop the chat from ``turn_of_chat`` and both of these reach the first chat's call.
    assert owner("stop_call", session_id=bystander, **aim) == {"stopped": False}
    assert owner("background_call", session_id=bystander, **aim)["code"] == "not_promotable"
    assert owner("stop_call", refused=True, **aim)  # no chat named
    assert owner("turns", turn_ids=["another"]) == {"turns": {}}

    handle = owner("background_call", session_id=session, **aim)["handle"]
    turn.join(20)
    assert not turn.is_alive()
    # MUTATION: skip the chat in ``stop_call_rpc`` and the bystander's Stop ends it.
    assert owner("stop_call", session_id=bystander, handle=handle) == {"stopped": False}
    assert owner("stop_call", session_id=session, handle=handle) == {"stopped": True}
    _until(lambda: owner("stop_call", session_id=session, handle=handle) == {"stopped": False})


def test_an_agents_last_use_counts_its_turns_on_the_owner(desk):
    from agent_runtime.store import last_turn_started_by_instance

    agent = desk.chat["persona_instance_id"]
    before = last_turn_started_by_instance()[agent]
    time.sleep(0.05)
    desk.send({"text": "again"}).join(30)
    after = last_turn_started_by_instance()
    # MUTATION: read the journal alone and the agent was never used.
    assert after[agent] > before and set(after) == {agent}

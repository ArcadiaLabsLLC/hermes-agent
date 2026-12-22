"""A turn on the session authority acts as whoever started it: an outsider's (another install's, a bot's, an
unreadable one) is held for your approval before it manages agents, yours and your devices' run, and only yours and
theirs get the token their shell's ``harness`` commands act with. Real turns, as ``test_authority_turn_policy``.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from agent_runtime.serve import TurnRequesters
from agent_runtime.vocabulary import CALLER_DEVICE, LOCAL_CONSOLE, UNKNOWN_CALLER
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401
from tests.agent_runtime.test_serve_socket_lane import running_serve

#: Reads as an agent-management verb to the hold, and runs no other install's ``hermes``.
_RETIRE = "echo harness persona instance retire someone"
_ASKING = pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 1\n"], indirect=True)


def _signed_in(subject):
    return {"user_id": subject, "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create", "session:operator"]}


def _owner():
    from gateway.owner_identity import host_owner_subject

    return _signed_in(host_owner_subject())


_PEER = _signed_in('auth:v1:["eternia-peer","","other-install"]')
_PHONE = _signed_in('auth:v1:["eternia-device","","account"]')


def _retires(model):
    model.script = [{"tool": "terminal", "args": {"command": _RETIRE}}, {"text": "done"}]


def _held(model):
    """Whether the last retire was refused for want of an approval, rather than run."""
    result = json.loads(model.tool_results()[-1])
    ran = result.get("output", "").strip() == _RETIRE.removeprefix("echo ")
    assert ran or "change your agents" in json.dumps(result) or "BLOCKED" in json.dumps(result), result
    return not ran


@_ASKING
def test_only_an_outsiders_turn_waits_for_your_approval(persona_turns):  # noqa: F811
    """An author that cannot be read counts as an outsider. Mutations: answer LOCAL_CONSOLE for any principal in
    ``_principal_caller``; answer it from the ``except`` of ``_turn_requester``; drop the eternia-device arm."""
    from agent_runtime.chat_turn.engine.authority_policy import _turn_requester

    authority, model, _persona = persona_turns
    for identity, held in ((_PEER, True), (_owner(), False), (_PHONE, False)):
        authority.identity = identity
        _retires(model)
        turn = authority.turn()
        assert _held(model) is held, identity
        assert any(e.get("type") == "approval.request" for e in turn.events) is held
    assert _turn_requester((authority.held["authority"], "no-such-chat", 0)) is UNKNOWN_CALLER
    assert _turn_requester(None) is UNKNOWN_CALLER


async def _automatic_turn(authority, session_id):
    """One turn the gateway queues itself, through the one door goal rounds, ``/loop`` ticks and wakes
    share (a wake has no goal or loop state to keep), run to its end."""
    from gateway.session_automation import admit_route_wake
    from gateway.session_persistence import authority_persistence
    from hermes_constants import set_hermes_home_override

    set_hermes_home_override(authority.home)  # this task's own context: the chat's profile
    owner = authority.held["authority"]
    source = owner.sessions[session_id].source
    rpc, _viewer = await authority.client()  # a wake runs while someone has the chat open
    await rpc("session.resume", session_id=session_id)
    assert await admit_route_wake(owner.runner, owner.runner._delivery_adapter_for(source), source, "keep going",
                                  "kanban-wake")
    for _ in range(600):
        await asyncio.sleep(0.05)
        rows = authority_persistence(owner).admissions.list(session_id=session_id, pending_only=False)
        if rows[-1].principal_id.startswith("automation:") and rows[-1].status == "terminal":
            return
    raise AssertionError("the automatic turn did not settle")


@_ASKING
def test_a_goal_round_is_yours_only_in_a_chat_no_outsider_wrote_in(persona_turns):  # noqa: F811
    """Your goal runs without asking, an outsider's is held, and neither borrows the other's standing: once an
    outsider wrote in the chat its rounds are held, your later message included. Mutations: answer the newest
    message's sender in ``_turn_requester``; answer LOCAL_CONSOLE for an ``automation:`` principal."""
    authority, model, _persona = persona_turns

    def round_is_held(session_id):
        _retires(model)
        authority.run(_automatic_turn(authority, session_id))
        return _held(model)

    authority.identity = _owner()
    chat = authority.turn("reach the goal").session_id
    assert not round_is_held(chat)
    authority.identity = _PEER
    authority.turn("a request", session_id=chat)
    assert round_is_held(chat)
    authority.identity = _owner()
    authority.turn("carry on", session_id=chat)
    assert round_is_held(chat)


def test_your_turns_shell_carries_a_token_the_serve_answers_until_the_turn_ends(persona_turns, monkeypatch):  # noqa: F811
    """The machine owner's and a device's turn get their own, an outsider's gets none. Mutations: skip the ``drop`` in
    ``_release_subscription``; lend for ``UNKNOWN_CALLER`` in ``_author_scopes``; lend "local" to a device."""
    authority, model, _persona = persona_turns
    held, lend = {}, TurnRequesters.lend

    def lending(self, requester, holder=""):
        token = lend(self, requester, holder)
        held[token] = (self, requester)
        return token

    monkeypatch.setattr(TurnRequesters, "lend", lending)
    with running_serve():
        for identity, kind in ((_owner(), LOCAL_CONSOLE.kind), (_PHONE, CALLER_DEVICE), (_PEER, None)):
            authority.identity = identity
            model.script = [{"tool": "terminal", "args": {"command": "echo [$HERMES_SESSION_TURN_AUTHORITY]"}}]
            authority.turn()
            token = json.loads(model.tool_results()[-1])["output"].strip("[]\n ")
            assert (held[token][1].kind if token else None) == kind
            deadline = time.monotonic() + 5
            while token and held[token][0].requester_for_token(token) and time.monotonic() < deadline:
                time.sleep(0.02)  # the serve hears the closed connection on its own thread
            assert not token or held[token][0].requester_for_token(token) is None

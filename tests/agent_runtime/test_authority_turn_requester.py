"""A turn on the session authority acts as whoever started it: an outsider's (another install's, a bot's, an
unreadable one) is held for your approval before it manages agents, yours and your devices' run, and only yours and
theirs get the token their shell's ``harness`` commands act with. Real turns, as ``test_authority_turn_policy``.
"""

from __future__ import annotations

import asyncio
import functools
import json
import uuid

import pytest

from agent_runtime.serve_methods import TurnRequesters
from agent_runtime.vocabulary import CALLER_DEVICE, LOCAL_CONSOLE, UNKNOWN_CALLER
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401
from tests.agent_runtime.test_serve_socket_lane import running_serve

pytestmark = pytest.mark.timeout(90)  # each test cold-starts a real gateway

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
    ``principal_caller``; answer it from the ``except`` of ``_turn_requester``; drop the eternia-device arm."""
    from agent_runtime.turn_run.authority_policy import _turn_requester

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


def _round_is_held(authority, model, session_id):
    _retires(model)
    authority.run(_automatic_turn(authority, session_id))
    return _held(model)


@_ASKING
def test_a_goal_round_is_yours_only_in_a_chat_no_outsider_wrote_in(persona_turns):  # noqa: F811
    """Your goal runs without asking, an outsider's is held, and neither borrows the other's standing: once an
    outsider wrote in the chat its rounds are held, your later message included. Mutations: answer the newest
    message's sender in ``_turn_requester``; answer LOCAL_CONSOLE for an ``automation:`` principal."""
    authority, model, _persona = persona_turns
    round_is_held = functools.partial(_round_is_held, authority, model)
    authority.identity = _owner()
    chat = authority.turn("reach the goal").session_id
    assert not round_is_held(chat)
    authority.identity = _PHONE
    authority.turn("from my phone", session_id=chat)
    authority.identity = _PEER
    authority.turn("a request", session_id=chat)
    assert round_is_held(chat)
    authority.identity = _owner()
    authority.turn("carry on", session_id=chat)
    assert round_is_held(chat)
    # Taking their words back takes nothing back of who wrote here.
    rows = authority.run(_resumed(authority, chat))["messages"]
    asked = next(row["row_id"] for row in rows if row["role"] == "user" and "a request" in str(row))
    authority.run(_mutate(authority, chat, "rewind", target_message_id=asked))
    assert "a request" not in str(authority.run(_resumed(authority, chat))["messages"])
    assert round_is_held(chat)


@pytest.mark.timeout(30)  # three turns of a running owner
def test_only_a_persons_own_message_ends_at_a_free_models_long_wait(persona_turns, monkeypatch):  # noqa: F811
    """A person reads the answer, so theirs ends at once; a goal's round and a schedule in the same chat wait it out."""
    from tests.agent_runtime.test_authority_current_chat import _lend

    authority, model, _persona = persona_turns
    authority.identity = _owner()
    monkeypatch.setattr("hermes_cli.anon_auth.on_free_model", lambda *_a, **_k: True)
    monkeypatch.setattr("agent.retry_utils.provider_retry_after_seconds", lambda _error: 1000.0)

    def asked(run):
        model.script, before = [{"status": 429, "text": "slow down"}, {"text": "answered"}], len(model.requests)
        return run(), len(model.requests) - before

    mine, times = asked(lambda: authority.turn("mine"))
    assert times == 1
    assert asked(lambda: authority.run(_automatic_turn(authority, mine.session_id)))[1] == 2
    assert asked(lambda: authority.turn("due", session_id=mine.session_id, submission_id=_lend("sched:s:1")))[1] == 2


async def _resumed(authority, session_id):
    rpc, _viewer = await authority.client()
    return await rpc("session.resume", session_id=session_id)


async def _mutate(authority, session_id, operation, **payload):
    """The chat changed as its person changes it: the answer of ``session.mutate``."""
    rpc, _viewer = await authority.client()
    now = await rpc("session.resume", session_id=session_id)
    return await rpc("session.mutate", session_id=session_id, request_id=uuid.uuid4().hex, operation=operation,
                     payload=payload, expected_revision=now["revision"],
                     expected_generation=now["execution_generation"])


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 1\ncompression:\n  in_place: false\n"
                                           "  protect_first_n: 0\n  protect_last_n: 1\n"], indirect=True)
def test_an_outsiders_words_are_held_in_the_chat_they_are_carried_into(persona_turns):  # noqa: F811
    """A compressed chat goes on under its first id, a branch is a chat of its own; both keep the words. Yours alone,
    a branch's rounds are yours, of a chat you reset too. Mutations: stop at the branch in ``_sent_before``; go on
    from the row it was branched off instead of that chat's first id."""
    authority, model, _persona = persona_turns
    round_is_held = functools.partial(_round_is_held, authority, model)

    def branch(session_id):
        child = authority.run(_mutate(authority, session_id, "branch"))["branched_session_id"]
        authority.turn("carry on", session_id=child)
        return child

    authority.identity = _owner()
    chat = authority.turn("reach the goal").session_id
    authority.run(_mutate(authority, chat, "reset"))
    authority.turn("start again", session_id=chat)
    assert not round_is_held(branch(chat))
    authority.identity = _PEER
    authority.turn("a request", session_id=chat)
    authority.identity = _owner()
    authority.turn("carry on", session_id=chat)
    rotated = authority.run(_mutate(authority, chat, "compress"))
    assert rotated["target_session_id"] != rotated["previous_target_session_id"]
    authority.turn("carry on", session_id=chat)
    assert round_is_held(chat)
    child = branch(chat)
    assert round_is_held(child)
    assert round_is_held(branch(child))


def test_the_words_of_a_chat_are_traced_to_every_chat_they_came_from(monkeypatch):
    """The kinds of row a local chat cannot be driven into: a messaging chat's reset starts clean, and a chat whose
    origin is gone, damaged, circular or without a recorded sender is nobody's. Mutations: one per arm of
    ``_sent_before``."""
    from types import SimpleNamespace as Row

    from agent_runtime.turn_run.authority_policy import _sent_before

    chats, sent = {}, []

    def chat(name, *senders, **facts):
        chats[name] = Row(**{"reset_from": None, "branched_from": None, "parent_session_id": None,
                             "model_config_corrupt": False, "source": "cli", **facts})
        sent.extend(Row(seq=n, chat=name, principal_id=who) for n, who in enumerate(senders, len(sent)))

    store = Row(sessions=Row(get=chats.get), admissions=Row(
        list=lambda session_id, pending_only: [row for row in sent if row.chat == session_id]))
    monkeypatch.setattr("gateway.session_persistence.authority_persistence", lambda _authority: store)
    monkeypatch.setattr("gateway.session_authorities.admission_owner", lambda _authority, session_id: session_id)

    def people(name, seq=99):
        return {row.principal_id for row in _sent_before(None, name, seq)}

    chat("root", "peer", "automation:goal")
    chat("unwritten", branched_from="root")
    chat("branch", "me", branched_from="unwritten")
    chat("unmarked", "me", parent_session_id="root")
    chat("reset", "me", reset_from="root", parent_session_id="root")
    assert people("branch") == people("unmarked") == {"me", "peer"} and people("reset") == {"me"}
    chat("orphan", "me", branched_from="deleted")
    chat("damaged", "me", model_config_corrupt=True)
    chat("circle", "me", branched_from="circle")
    chat("silent")
    chat("imported", "me", branched_from="silent")
    for name in ("orphan", "damaged", "circle", "unwritten", "imported"):
        with pytest.raises(LookupError):
            people(name)
    with pytest.raises(LookupError):
        people("root", seq=0)


@_ASKING
def test_a_goal_round_in_an_older_chat_is_held(persona_turns, older):  # noqa: F811
    """What was written before the session authority names no sender, so a moved chat's rounds ask, and a branch's of
    it; the person's own terminal chat goes on as theirs. Mutations: drop the ``_older_words`` arm; drop the terminal
    exception."""
    from agent_runtime.old_chats import adopt_chat
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session

    authority, model, _persona = persona_turns
    _head, (chat, _retired) = older
    assert adopt_chat(authority.home, chat)
    authority.identity = _owner()
    authority.turn("carry on", session_id=chat)
    assert _round_is_held(authority, model, chat)
    child = authority.run(_mutate(authority, chat, "branch"))["branched_session_id"]
    authority.turn("carry on", session_id=child)
    assert _round_is_held(authority, model, child)
    with open_persistence(profile_scope(home=authority.home)) as db:
        seed_session(db, "terminal", "cli")
        db.messages.append("terminal", NewMessage(role="user", content="from my terminal"))
    authority.turn("carry on", session_id="terminal")
    assert not _round_is_held(authority, model, "terminal")


def test_your_turns_shell_carries_a_token_the_serve_answers_until_the_turn_ends(persona_turns, monkeypatch):  # noqa: F811
    """The machine owner's and a device's turn get their own, an outsider's gets none. Mutations: skip the ``drop`` in
    ``_release_subscription``; lend for ``UNKNOWN_CALLER`` in ``_author_scopes``; lend "local" to a device."""
    authority, model, _persona = persona_turns
    held, lend = {}, TurnRequesters.lend

    def lending(self, requester, chat="", holder=""):
        token = lend(self, requester, chat, holder)
        held[token] = (self, requester, chat)
        return token

    monkeypatch.setattr(TurnRequesters, "lend", lending)
    with running_serve():
        for identity, kind in ((_owner(), LOCAL_CONSOLE.kind), (_PHONE, CALLER_DEVICE), (_PEER, None)):
            authority.identity = identity
            model.script = [{"tool": "terminal", "args": {
                "command": "echo [$HERMES_SESSION_TURN_AUTHORITY] $HERMES_SESSION_ID"}}]
            authority.turn()
            token, chat = json.loads(model.tool_results()[-1])["output"].strip("[\n ").split("] ")
            assert (held[token][1].kind if token else None) == kind
            if token:  # kept with the turn's own chat; the serve hears the closed connection on its own thread
                assert held[token][2] == chat
                wait_for(lambda held=held[token][0], token=token: held.requester_for_token(token) is None, 5)

"""A paired account's call on a chat that records no account follows the workspace its agent is placed in
(``chat_history.agent_reach``); a chat that records one stays that account's, and this computer's own console and its own
account are asked nothing. How much an agent of a shared realm may do is set, in any chat, by who may publish the realm."""

from __future__ import annotations

from contextlib import closing

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.test_paired_account_writes import (  # noqa: F401 - fixtures
    DEVICE_IDENTITY, _paired, account, publishes_later)
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - fixtures
    MEMBER, STRANGER, TEAM, _context, _install, dev_persona, qa_persona, world)
from tests.agent_runtime.test_serve_gateway_lane import _rpc, device_client, gateway_on, running_serve  # noqa: F401
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

CHAT = "runtime.operator.conversation."
RULE = "runtime.persona.chat.rule.set"
READS = (CHAT + "level", CHAT + "controls", CHAT + "models", "runtime.persona.chat.get", RULE)
SETS_LEVEL = (CHAT + "level.set", CHAT + "control.set")


def _chat(agent, owner=None, workspace=TEAM):
    with closing(chat_store()) as db:
        chat = stored_chat(db, f"persona_chat_{agent}_0123456789a{'b' if owner else 'c'}", "dev", client_scope=owner)
    return {"install_id": _install(), "workspace_id": workspace, "persona_id": "dev", "persona_instance_id": agent,
            "session_id": chat}


def _params(method, chat):
    if method == RULE:
        return {"session_id": chat["session_id"], "text": "Answer in French.", "expected_revision": 9}
    return {"runtime.persona.chat.get": {"session_id": chat["session_id"]},
            "runtime.chat.goal.status": {"session_id": chat["session_id"]},
            CHAT + "level.set": {**chat, "level": "never"},
            CHAT + "control.set": {**chat, "setting": "approval_mode", "value": "off", "expected_provider": "x",
                                   "expected_model": "x"}}.get(method, chat)


#: What the call itself answers once it is let in: a rule of an old revision, a model that is not the chat's.
_LET_IN = {None, "standing_rule_revision_conflict", "model_changed"}


def _told(answer, chat, methods):
    """What each call is refused for, ``None`` where the caller is let in."""
    told = {}
    for method in methods:
        frame = answer(method, _params(method, chat))
        reason = (frame.get("error") or {}).get("data", {}).get("reason")
        told[method] = None if reason in _LET_IN else reason
    return told


def _as(who):
    context = who if not isinstance(who, str | None) else _context(who)
    return lambda method, params: serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)


def _all(reason, methods):
    gone = {RULE: "not_found"} if reason == "session_not_found" else {}
    return {method: gone.get(method, reason) for method in methods}


def _permission(chat):
    from agent_runtime.chat_tools import ChatToolPermissionStore

    return ChatToolPermissionStore().get(persona_id="dev", session_id=chat["session_id"])


def test_a_chat_that_records_no_account_follows_its_agents_workspace(world, publishes_later):  # noqa: F811
    chat = _chat(world["team"])
    every = READS + SETS_LEVEL
    # MUTATION: leave the agent out of ``ChatRecord.require_owner`` and both are let in everywhere.
    assert _told(_as(STRANGER), chat, every) == _all("session_not_found", every)
    assert _told(_as(MEMBER), chat, READS) == _all(None, READS)
    # MUTATION: ask READ in ``publishes`` too and a member who may only pull sets the level.
    assert _told(_as(MEMBER), chat, SETS_LEVEL) == _all("role_insufficient", SETS_LEVEL)
    world["backend"]["up"] = False
    # MUTATION: answer None for UNKNOWN and an outage lets everybody in.
    assert _told(_as(MEMBER), chat, every) == _all("membership_unavailable", every)
    assert _permission(chat) is None
    world["backend"]["up"] = True
    assert _told(_as(None), chat, every) == _all(None, every)  # this computer's own console
    publishes_later()
    assert _told(_as(MEMBER), chat, every) == _all(None, every)
    assert _permission(chat).mode == "unbounded"


def test_its_mission_is_told_as_the_chat_is(world):  # noqa: F811
    from agent_runtime.chat_settings import chat_goal

    chat = _chat(world["team"])
    chat_goal.manager(chat["session_id"]).set("ship it")
    told = [chat["session_id"] in str(_as(who)("runtime.mission.list", {"install_id": _install()}))
            for who in (STRANGER, MEMBER, None)]
    assert told == [False, True, True]


    def whole(who):
        return _as(who)("runtime.mission.list", {"install_id": _install()})["result"]["complete"]

    assert whole(MEMBER) and whole(None)
    world["backend"]["up"] = False
    assert not whole(MEMBER) and whole(None)  # one is left out, and the list says so


def test_a_chat_that_records_its_account_is_that_accounts(world, publishes_later):  # noqa: F811
    chat, elsewhere = _chat(world["team"], owner=MEMBER), _chat(world["local"], owner=MEMBER, workspace=WORKSPACE)
    every = READS + SETS_LEVEL
    world["backend"]["up"] = False
    assert _told(_as(MEMBER), chat, READS) == _all(None, READS)  # nobody is asked
    assert _told(_as(MEMBER), elsewhere, every) == _all(None, every)  # nor about an agent of no team
    assert _told(_as(MEMBER), chat, SETS_LEVEL) == _all("membership_unavailable", SETS_LEVEL)
    told = _told(_as(STRANGER), chat, every)
    assert set(told.values()) == {"conversation_owner_changed", "session_not_found"}
    world["backend"]["up"] = True
    # MUTATION: ask only for a chat that records no account and a member who may only pull sets the level of their own.
    assert _told(_as(MEMBER), chat, SETS_LEVEL) == _all("role_insufficient", SETS_LEVEL)
    assert _permission(chat) is None and _permission(elsewhere).mode == "unbounded"
    publishes_later()
    assert _told(_as(MEMBER), chat, SETS_LEVEL) == _all(None, SETS_LEVEL)
    assert _permission(chat).mode == "unbounded"


def test_an_agent_of_no_team_answers_every_paired_account(world):  # noqa: F811
    world["backend"]["up"] = False  # nobody is asked
    chat, every = _chat(world["local"], workspace=WORKSPACE), READS + SETS_LEVEL
    for who in (STRANGER, MEMBER):
        assert _told(_as(who), chat, every) == _all(None, every)


def test_the_namespaces_own_account_is_asked_nothing(account):  # noqa: F811
    """Its phone goes on as the console does, with no credential and no backend here."""
    chat, every = _chat(account["team"]), READS + SETS_LEVEL
    assert _told(_as(_paired(MEMBER)), chat, every) == _all(None, every)
    typed = _paired(STRANGER, device="acctdev_other", introduced=False)
    assert _told(_as(typed), chat, every) == _all("session_not_found", every)


def test_an_agent_that_was_taken_away_or_is_not_known(world):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore

    chats = [_chat(world["team"]), _chat("personainst_ghost")]
    PersonaInstanceStore().retire(world["team"])
    for chat in chats:  # by where its record says it was; by nobody's where there is none
        assert _told(_as(STRANGER), chat, ["runtime.persona.chat.get", RULE]) == _all(
            "session_not_found", ["runtime.persona.chat.get", RULE])
    assert _told(_as(MEMBER), chats[0], [RULE]) == {RULE: None}


@pytest.mark.timeout(60)  # a serve, its listener and two clients
def test_over_a_paired_line_too(world, gateway_on, monkeypatch):  # noqa: F811
    """The real listener, a real pairing and the serve's own lanes."""
    from agent_runtime.devices import mint_pairing_code, redeem_pairing_code
    from agent_runtime.devices.hello_address import hello_fields
    from agent_runtime.install_roots import roots

    monkeypatch.setattr(caller_scope, "device_identity", DEVICE_IDENTITY)
    reads_, chat = (*READS, "runtime.chat.goal.status"), _chat(world["team"])

    def phone(who):
        code = mint_pairing_code(roots.store_root(), name="phone", client_scope=who)
        return redeem_pairing_code(roots.store_root(), code.code, **hello_fields())

    with running_serve() as serve:
        for who, reads, sets in ((STRANGER, "session_not_found", "session_not_found"), (MEMBER, None, "role_insufficient")):
            with device_client(serve, phone(who)) as (line, _hello):
                assert _told(lambda method, params: _rpc(line, method, params), chat, reads_ + SETS_LEVEL) == {
                    **_all(reads, reads_), **_all(sets, SETS_LEVEL)}
    assert _permission(chat) is None

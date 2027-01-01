"""The serve's authority at the features' doors (03-transport-and-wire.md § The authority a guarded feature takes)."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from unittest import mock

import pytest

from agent_runtime.serve_methods import authorize, handle_request
from agent_runtime.vocabulary import (
    CALLER_DEVICE,
    CALLER_PEER,
    CLI_CONSOLE,
    DEVICE_KIND_DEVICE,
    TIER_CONSOLE,
    TIER_READ,
    AuthorizedCaller,
    CallAuthorization,
    RpcCaller,
    authority_refusal,
)
from agent_runtime.work import WorkRefused, batch_request, work_request

_REPO = Path(__file__).resolve().parents[2]
_READ_DEVICE = RpcCaller(kind=CALLER_DEVICE, transport="gateway", device_id="phone", device_tier=TIER_READ,
                         device_kind=DEVICE_KIND_DEVICE)
_PEER = RpcCaller(kind=CALLER_PEER, transport="gateway", peer_install_id="other")


def test_only_the_serve_mints_an_authority():
    """Case 1. Mutations: drop the ``__module__`` check, or ``_ServeAuthority``'s key check."""

    with pytest.raises(TypeError):
        AuthorizedCaller()
    with pytest.raises(TypeError):
        type("Forged", (AuthorizedCaller,), {"permits": lambda self, m, t: None})
    token = authorize(TIER_CONSOLE, CLI_CONSOLE, method="runtime.agent.retire").authority
    with pytest.raises(TypeError):
        type(token)(object(), CLI_CONSOLE, "runtime.agent.retire", TIER_CONSOLE)
    for steal in (copy.copy, copy.deepcopy):
        with pytest.raises(TypeError):
            steal(token)
    with pytest.raises(AttributeError):
        token._caller = _READ_DEVICE


_LOOK_ALIKE = mock.Mock(spec=AuthorizedCaller, **{"permits.return_value": CallAuthorization(
    ok=True, reason="console_grandfathered", tier=TIER_CONSOLE, caller_kind="local_console")})


@pytest.mark.parametrize("authority", [None, CLI_CONSOLE, {"kind": "local_console"}, _LOOK_ALIKE])
def test_a_guarded_feature_refuses_a_call_with_no_serve_authority(authority):
    """Cases 2 and 9: nothing but the serve's own token runs a guarded call. Mutations: skip ``work_request``'s
    check; use ``isinstance`` in ``authority_refusal`` (the Mock passes it)."""

    with pytest.raises(WorkRefused) as refused:
        work_request("list", {}, authority)
    assert refused.value.reason == "scope_denied"
    with pytest.raises(WorkRefused):
        batch_request("review", {}, authority)


def test_an_authority_is_asked_again_for_each_call():
    """Cases 4 and 6: a token answers only what its own caller may run. Mutation: ``permits`` answers the
    mint-time verdict."""

    ping = authorize(TIER_READ, _PEER, method="peer.ping").authority
    assert authority_refusal(ping, method="peer.ping", tier=TIER_READ) is None
    assert authority_refusal(ping, method="runtime.agent.retire", tier=TIER_CONSOLE).reason == "scope_denied"
    reader = authorize(TIER_READ, _READ_DEVICE, method="runtime.work.list").authority
    assert authority_refusal(reader, method="runtime.work.capabilities", tier=TIER_READ) is None
    assert authority_refusal(reader, method="runtime.work.start", tier=TIER_CONSOLE) is not None
    assert authorize(TIER_CONSOLE, _READ_DEVICE, method="runtime.work.start").authority is None


def test_a_dispatched_call_hands_its_feature_the_serves_authority(monkeypatch):
    """The method lane mints on an allow. Mutation: ``handle_request`` leaves ``context.authority`` unset."""

    from agent_runtime.serve_methods.serve_rpc import registry

    seen = []
    monkeypatch.setitem(registry._METHODS, "runtime.test.authority", lambda rid, params, context: seen.append(
        context.authority) or {"jsonrpc": "2.0", "id": rid, "result": {}})
    monkeypatch.setitem(registry._METHOD_TIERS, "runtime.test.authority", TIER_CONSOLE)
    handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.test.authority", "params": {}})
    assert authority_refusal(seen[0], method="runtime.test.authority", tier=TIER_CONSOLE) is None


def test_no_feature_defines_or_builds_an_authority():
    """Case 8, the gate: only the serve's mint subclasses the token, holds its key or builds one around it."""

    allowed = {_REPO / "agent_runtime/serve_methods/authorization/authority.py", _REPO / "agent_runtime/vocabulary/call_authority.py"}
    pattern = re.compile(r"\(\s*AuthorizedCaller\s*\)|_ServeAuthority|\b_MINT\b|AuthorizedCaller\._admitted\s*=")
    offenders = [
        path.relative_to(_REPO).as_posix()
        for root in ("agent_runtime", "hermes_cli", "plugins", "gateway", "tools")
        for path in (_REPO / root).rglob("*.py")
        if path not in allowed and pattern.search(path.read_text(encoding="utf-8", errors="replace"))
    ]
    assert offenders == []


@pytest.mark.parametrize("authority", [None, CLI_CONSOLE, _LOOK_ALIKE])
def test_a_guarded_agent_verb_refuses_a_call_with_no_serve_authority(authority):
    """Case 2 for the agent verbs: create, place and retire refuse before reading anything. Mutations: answer None in
    ``refuse_unauthorized``; skip ``perform_agent_retire``'s check."""

    from agent_runtime.agent_lifecycle import perform_agent_create, perform_agent_place, perform_agent_retire

    for verb in (perform_agent_create, perform_agent_place, perform_agent_retire):
        outcome = verb({"persona_id": "persona_x", "persona_instance_id": "personainst_x_1"}, authority=authority)
        assert outcome.refusal is not None and outcome.refusal.data["reason"] == "scope_denied", verb.__name__


def test_only_runtime_steps_place_a_seat_without_a_call_check():
    """The plan's "Runtime steps that are not calls": the modules that may run the place body with no call check.
    One added is a visible line here with its reason."""

    steps = {
        "agent_runtime/agent_lifecycle/perform.py",  # where the body lives
        "agent_runtime/messaging/platforms/verbs.py",  # a bot's own copy, a step of bot.add
        "agent_runtime/agent_lifecycle/staff.py",  # staffing, from open_chat and agent_add_instance
        "agent_runtime/agent_edits/copy.py",  # an edit's copy places its new seat
        "agent_runtime/workspace_admin/workspace_create.py",  # a workspace copied with its agents places each copy
    }
    callers = {
        path.relative_to(_REPO).as_posix()
        for root in ("agent_runtime", "hermes_cli", "plugins", "gateway", "tools")
        for path in (_REPO / root).rglob("*.py")
        if "place_agent_seat(" in path.read_text(encoding="utf-8", errors="replace")
    }
    assert callers == steps


@pytest.mark.parametrize("authority", [None, CLI_CONSOLE, _LOOK_ALIKE])
def test_an_agent_edit_and_its_offers_need_the_serves_authority(authority):
    """Case 2 for agents/identity: an edit preview and the action offers refuse or offer nothing without the serve's
    own token. Mutations: skip ``require_access``'s check; skip ``_principal_refusal``'s."""

    from agent_runtime.agent_edits import preview_agent_edit
    from agent_runtime.agents import AgentEditRefused

    with pytest.raises(AgentEditRefused):
        preview_agent_edit({"subject": {"kind": "profile", "persona_id": "persona_x"}}, authority=authority)

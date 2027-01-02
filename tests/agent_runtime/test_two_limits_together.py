"""Where two limits meet in one chat, or in a branch of it, the chat has what both allow: of Talk only and Look only neither
lies inside the other."""

from __future__ import annotations

import itertools

import pytest

from agent_runtime.chat_tools import ChatToolPermissionStore, mode_block, resolve_chat_lane_bundle
from agent_runtime.chat_tools.tool_names import tool_names_for_toolsets
from tests.agent_runtime.placed_agent import PERSONA, placed_agent, qa_persona  # noqa: F401  (fixtures)

LIMITS = ("talk_only", "read_only", "bounded")


@pytest.fixture
def may(qa_persona):  # noqa: F811
    """The tools a chat's next turn may use."""

    def tools(chat):
        bundle = resolve_chat_lane_bundle(qa_persona, session_id=chat)
        block = mode_block(bundle.permission_mode, bundle.blocked_tool_names)
        return {name for name in tool_names_for_toolsets(list(bundle.enabled_toolsets), blocked_tool_names=[])
                if name not in block}

    return tools


@pytest.mark.parametrize("default", ["unbounded", *LIMITS])
def test_a_chat_has_what_both_its_limits_allow(may, monkeypatch, default):
    """Every pair, the first for good and the second for two turns, in the chat and in a branch of it; the first alone
    once the turns are over. A limit for some turns also meets the default of a chat nobody chose a level for."""
    for asks in ("tool_permissions", "permission_default"):
        monkeypatch.setattr(f"agent_runtime.chat_tools.{asks}.default_permission_mode", lambda: default)
    store = ChatToolPermissionStore()
    alone = {}
    for mode in LIMITS:
        store.set(persona_id=PERSONA, session_id=mode, mode=mode, reason="test")
        alone[mode] = may(mode)
    alone[None] = may("nobody_chose")
    assert alone["read_only"] - alone["talk_only"]
    assert "memory" in alone["talk_only"] - alone["read_only"]
    for standing, turns in itertools.product((None, *LIMITS), LIMITS):
        chat, branch = f"{standing}-{turns}", f"{standing}-{turns}-branch"
        if standing:
            store.set(persona_id=PERSONA, session_id=chat, mode=standing, reason="test")
        store.set(persona_id=PERSONA, session_id=chat, mode=turns, reason="test", turns_remaining=2)
        store.copy(persona_id=PERSONA, session_id=chat, to=branch)
        for held in (chat, branch):
            assert may(held) == alone[standing] & alone[turns], held
            for _turn in range(2):
                store.consume_turn(persona_id=PERSONA, session_id=held)
            assert may(held) == alone[standing], held


@pytest.mark.parametrize(("one", "other"), list(itertools.product((None, *LIMITS), LIMITS)))
def test_a_branch_held_within_a_second_limit_has_what_both_allow(may, one, other):
    store = ChatToolPermissionStore()
    store.set(persona_id=PERSONA, session_id="other", mode=other, reason="test")
    both = may("one") & may("other")
    if one:
        store.set(persona_id=PERSONA, session_id="one", mode=one, reason="test")
        both = may("one") & may("other")
        store.copy(persona_id=PERSONA, session_id="one", to="branch", within=other)
    else:
        store.hold(persona_id=PERSONA, session_id="branch", within=other, reason="test")
    assert may("branch") == both


def test_a_branch_held_within_a_limit_keeps_it_for_good(may):
    """Also where its chat's own limit was for one reply, and the chat is on the default again after it."""
    store = ChatToolPermissionStore()
    store.set(persona_id=PERSONA, session_id="other", mode="read_only", reason="test")
    store.set(persona_id=PERSONA, session_id="one", mode="talk_only", reason="test", turns_remaining=1)
    store.copy(persona_id=PERSONA, session_id="one", to="branch", within="read_only")
    store.consume_turn(persona_id=PERSONA, session_id="branch")
    assert may("branch") == may("other")

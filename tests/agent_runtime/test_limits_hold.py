"""What a person took from a chat stays taken: with the file of chat permissions damaged, in a branch of the chat, and
at every place that asks what a mode allows."""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from agent_runtime.chat_settings import SessionControlStore
from agent_runtime.chat_tools import ChatToolPermissionStore, PermissionsUnreadable, permission_options_for_subject
from agent_runtime.chat_verbs import chat_level
from agent_runtime.vocabulary import PERMISSION_MODES
from tests.agent_runtime.placed_agent import PERSONA, chat_head, placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.test_operator_session_inspection import inspect, target


def _mode(chat):
    return permission_options_for_subject("neko", session_id=chat).permission_mode


@pytest.fixture
def limited():
    """Two limited chats in one file."""
    store = ChatToolPermissionStore()
    for chat in ("a", "b"):
        store.set(persona_id="neko", session_id=chat, mode="read_only", reason="test")
    return store


@pytest.mark.parametrize("damage", [b'{"neko::a": {"mo', b"", b"[]", b"\xff\xfe", None])
def test_a_damaged_file_keeps_every_chat_limited(limited, damage):
    if damage is None:  # it is there and cannot be opened
        limited.path.unlink()
        limited.path.mkdir()
    else:
        limited.path.write_bytes(damage)
    assert [_mode(chat) for chat in ("a", "b", "never_limited")] == ["no_tools"] * 3
    for save in (lambda: limited.set(persona_id="neko", session_id="a", mode="unbounded", reason="test"),
                 lambda: limited.consume_turn(persona_id="neko", session_id="a"),
                 lambda: limited.copy(persona_id="neko", session_id="a", to="c")):
        with pytest.raises(PermissionsUnreadable):
            save()
    assert limited.path.is_dir() if damage is None else limited.path.read_bytes() == damage


@pytest.mark.parametrize("record", [None, "read_only", {}, {"mode": "talk"}, {"mode": "unbounded", "turns_remaining": "x"}])
def test_a_damaged_record_has_no_tools_and_a_missing_one_is_no_limit(limited, record):
    table = json.loads(limited.path.read_text(encoding="utf-8"))
    limited.path.write_text(json.dumps({**table, "neko::a": record}), encoding="utf-8")
    assert (_mode("a"), _mode("b"), _mode("never_limited")) == ("no_tools", "read_only", "unbounded")
    limited.path.unlink()
    assert _mode("a") == "unbounded"


def test_a_save_is_read_whole(limited):
    """A save that is written in place is met half done; the read waits for it."""
    limited.set(persona_id="neko", session_id="a", mode="unbounded", reason="test")
    whole, reading = limited.path.read_bytes(), threading.Event()
    seen = []

    def read():
        reading.set()
        seen.append(_mode("a"))

    with limited._writing():
        limited.path.write_bytes(whole[:-20])
        reader = threading.Thread(target=read)
        reader.start()
        reading.wait(5)
        reader.join(0.05)
        limited.path.write_bytes(whole)
    reader.join(5)
    assert seen == ["unbounded"]


def test_a_level_is_refused_while_the_file_is_damaged_or_the_level_unknown(placed_agent, monkeypatch):  # noqa: F811
    chat = target(placed_agent["persona_instance_id"])
    inspect("level.set", {**chat, "level": "every"})
    path = ChatToolPermissionStore().path
    # A level somebody lists and gives no mode is no level: not full access.
    monkeypatch.setitem(chat_level.LEVEL_APPROVALS, "later", "off")
    assert inspect("level.set", {**chat, "level": "later"})["error"]["data"]["reason"] == "invalid_level"
    assert inspect("level", chat)["result"]["level"] == "every"
    with pytest.raises(ValueError):
        ChatToolPermissionStore().set(persona_id=PERSONA, session_id=chat["session_id"], mode="talk", reason="test")
    path.write_text("{", encoding="utf-8")
    assert inspect("level", chat)["result"]["level"] == "custom"  # no tools, which is no level to pick
    for ask in ({"level": "never"}, {"level": None}, {"allow_next_reply": True}):
        assert inspect("level.set", {**chat, **ask})["error"]["data"]["reason"] == "permissions_unreadable"
    assert path.read_text(encoding="utf-8") == "{"
    assert SessionControlStore().read(chat["session_id"])["approval_mode"] == "manual"


def test_a_mode_nobody_listed_has_no_tools():
    from agent_runtime.chat_tools import mode_block
    from agent_runtime.vocabulary import level_name, permission_mode_is_unbounded

    block = mode_block("talk", ())
    assert all(name in block for name in ("read_file", "session_search", "write_file", "made_later"))
    assert level_name("talk", "off") == "custom" and not permission_mode_is_unbounded("talk")


#: What each mode allows, place by place: (a tool that writes, one nobody here knows, a push by its mode alone,
#: the heavy tools, the level it reads as, whether a count of turns on it narrows). A new mode gets its line here.
ALLOWS = {
    "talk_only": (False, False, False, True, "talk", True),
    "profile_default": (True, True, False, False, "custom", False),
    "bounded": (True, True, False, False, "custom", True),
    "read_only": (False, False, False, True, "look", True),
    "unbounded": (True, True, True, True, "never", False),
}


@pytest.mark.parametrize("mode", PERMISSION_MODES)
def test_every_place_asks_what_the_mode_allows(mode, qa_persona, monkeypatch):  # noqa: F811
    """MUTATION: add a mode to ``permission_modes._MODE_TOOLS`` alone and it has no line here; compare with one mode's
    name at any of these places and the next mode that names its tools is wide there."""
    from contextlib import nullcontext

    from agent_runtime.chat_tools import other_shells, persona_tool_diff, turn_permission_scope, why_refused
    from agent_runtime.chat_tools.permission_default import cost_cut_applies
    from agent_runtime.chat_tools.registry_population import ensure_tool_registry_populated
    from agent_runtime.chat_tools.tool_permissions import extra_blocked_tools_for_permission_mode
    from agent_runtime.mcp.admission.resolve import _apply_permission_mode
    from agent_runtime.tool_guards import turn_grant
    from agent_runtime.tool_guards.terminal_envelope import (
        LANE_MISSION_CHAT, TerminalEnvelopeScope, envelope_decision, terminal_envelope_scope)
    from agent_runtime.turn_run.operator_turn_runtime import _blocked_tool_names_for_run
    from agent_runtime.vocabulary import level_name, permission_mode_is_restriction

    ensure_tool_registry_populated()  # before it, a tool is one that cannot run
    writes, later, pushes, heavy, level, narrows = ALLOWS[mode]
    scope = TerminalEnvelopeScope(lane=LANE_MISSION_CHAT, role="dev", permission_mode=mode)
    block = _blocked_tool_names_for_run(
        SimpleNamespace(blocked_tool_names=(), mcp_admission=None, terminal_envelope_scope=scope))
    assert ("write_file" not in block, "made_later" not in block) == (writes, later)
    assert ("write_file" not in extra_blocked_tools_for_permission_mode(mode)) == writes
    assert (envelope_decision("git push", scope=scope).outcome == "granted") == pushes
    assert cost_cut_applies(mode) is not heavy
    assert level_name(mode, "off") == level
    assert permission_mode_is_restriction(mode) is narrows
    assert (_apply_permission_mode("nobody_knows_it", {}, permission_mode=mode)[2] is None) == later
    with terminal_envelope_scope(scope):
        assert (why_refused("write_file").code == "level") is not writes
    # What the person is shown of it.
    shown = persona_tool_diff(qa_persona, session_id="chat", permission_mode=mode)
    rows = {row["name"]: row["reason"] for row in shown["tool_visibility"]["blocked_tools"]}
    assert (rows.get("write_file") == "permission_mode") is not writes, rows
    assert ("write_file" in shown["tool_surface"]["blocked"]) is not writes
    # A helper that outlives the one reply the chat was lifted for is held as the chat is.
    store = ChatToolPermissionStore()
    store.set(persona_id=PERSONA, session_id="chat", mode=mode, reason="test")
    store.set(persona_id=PERSONA, session_id="chat", mode="unbounded", reason="test", turns_remaining=1)
    with turn_permission_scope(qa_persona, "chat", by_a_person=True):
        assert ("made_later" not in turn_grant(PERSONA, "chat").block_after) == later
    # A skill opened before the chat's turn began: its command lines run only where any tool may.
    monkeypatch.setattr("agent_runtime.agents.profile_personas", lambda _home: [qa_persona])
    monkeypatch.setattr("agent_runtime.chats.open_chat",
                        lambda name, **_how: nullcontext((SimpleNamespace(root={"id": name}), None)))
    monkeypatch.setattr("agent_runtime.chats.is_story", lambda _store, _chat: False)
    assert other_shells.chat_names_its_tools("chat") is not later

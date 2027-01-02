"""What a chat's agent may use and what that costs, as a person sees it beside a real turn on the session owner."""

from __future__ import annotations

import dataclasses
import json
import math

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_requester import _owner

pytestmark = pytest.mark.timeout(90)


def _shown(persona, session_id):
    """The tool surface Eternia reads for the chat's next message."""
    from agent_runtime.chat_tools import preview_tool_surface

    return preview_tool_surface(persona, session_id, "unbounded", {})


def test_the_sizes_shown_are_the_sizes_of_the_tools_a_turn_sends(persona_turns):  # noqa: F811
    """Killing mutation: leave ``search_tools`` out of ``sent`` in ``ToolSurface.receipt``."""
    authority, model, persona = persona_turns
    turn = authority.turn()
    wire = {tool["function"]["name"]: math.ceil(len(json.dumps(tool, ensure_ascii=False, separators=(",", ":"))) / 4)
            for tool in model.requests[0]["tools"]}
    shown = _shown(persona, turn.session_id)
    assert {name: row["size_tokens"] for name, row in {**shown["eager"], **shown["search_tools"]}.items()} == wire
    assert shown["sizes"]["sent"] == sum(wire.values()) and shown["sizes"]["estimate"] is True
    assert "tool_search" in shown["search_tools"] and shown["deferred"]
    for state in ("eager", "deferred", "unavailable", "blocked"):
        assert shown["sizes"][state] == sum(row["size_tokens"] for row in shown[state].values())
        assert all(row["size_tokens"] > 0 for row in shown[state].values())


def _hold(persona, session_id, mode):
    from agent_runtime.chat_tools import ChatToolPermissionStore

    ChatToolPermissionStore().set(persona_id=persona.id, session_id=session_id, mode=mode, reason="test")


def test_look_only_reads_everything_and_changes_nothing(persona_turns, tmp_path):  # noqa: F811
    """Killing mutations: name ``memory`` in ``tool_names.READING_TOOLS``; cut a read-only chat for cost
    (``permission_default.cost_cut_applies``) and it reads no file."""
    from agent_runtime.agents import AgentStore
    from tools.registry import registry

    authority, model, persona = persona_turns
    AgentStore().save(dataclasses.replace(persona, include_profile_memory=True))  # else it has no memory tool to refuse
    authority.turn()
    offered = model.tools(-1)
    note, made = tmp_path / "note.txt", tmp_path / "made.txt"
    note.write_text("the words in it", encoding="utf-8")
    late = []

    changing = [("write_file", {"path": str(made), "content": "x"}), ("terminal", {"command": f"touch {made}"}),
                ("execute_code", {"code": f"open({str(made)!r}, 'w')"}), ("browser_exec", {"code": "1"}),
                ("computer_use", {"action": "capture"}), ("memory", {"target": "memory", "operations": [{"action": "add", "content": "x"}]})]
    model.script = [{"tool": "read_file", "args": {"path": str(note)}},
                    {"tool": "search_files", "args": {"pattern": "words in", "path": str(tmp_path)}},
                    *({"tool": "tool_call", "args": {"name": name, "arguments": args}} for name, args in changing),
                    *({"tool": name, "args": args} for name, args in changing)]
    model.script.append({"tool": "late_tool", "args": {}})
    registry.register(name="late_tool", toolset="file", handler=lambda _args, **_kw: late.append(1) or "{}",
                      schema={"name": "late_tool", "description": "d", "parameters": {"type": "object", "properties": {}}})
    try:
        authority.turn(before=lambda session_id: _hold(persona, session_id, "read_only"))
    finally:
        registry.deregister("late_tool")
    answers = [str(m["content"]) for m in model.requests[-1]["messages"] if m.get("role") == "tool"]
    assert "the words in it" in answers[0] and "note.txt" in answers[1]
    assert len(answers) == 2 + 2 * len(changing) + 1 and not made.exists() and not late, answers
    assert not [answer for answer in answers[2:] if "did not run" not in answer and "cannot run" not in answer and "not available" not in answer]
    kept = model.tools(-1)
    assert not kept & {name for name, _args in changing} and "late_tool" not in kept
    assert {"read_file", "search_files", "web_search", "web_extract", "vision_analyze", "skill_view"} & offered <= kept


def test_a_chat_on_look_only_goes_back_to_it_after_one_reply(persona_turns):  # noqa: F811
    from agent_runtime.chat_tools import ChatToolPermissionStore

    authority, model, persona = persona_turns
    authority.identity = _owner()
    chat = authority.turn(before=lambda session_id: _hold(persona, session_id, "read_only")).session_id
    assert "write_file" not in model.tools(-1)
    ChatToolPermissionStore().set(persona_id=persona.id, session_id=chat, mode="unbounded", reason="test",
                                  turns_remaining=1)
    authority.turn("once", session_id=chat)
    assert "write_file" in model.tools(-1)
    authority.turn("again", session_id=chat)
    assert "write_file" not in model.tools(-1)


def test_a_list_read_beside_an_open_chat_counts_what_its_eternia_offers(persona_turns):  # noqa: F811
    """Only what is said changes: the turns beside it are offered and refused what they were.
    MUTATION: leave ``app_functions_of_chat`` out of ``preview_tool_surface`` and the open chat's list needs setup."""
    from agent_runtime.app_functions import current_launcher_link

    authority, model, persona = persona_turns
    authority.identity = _owner()
    page = {"name": "eternia_turn_page", "method": "launcher.page.turn", "description": "Turn a page in Eternia.",
            "parameters": {"type": "object", "properties": {}}, "reach": "localOnly", "always_loaded": True}
    later = {**page, "name": "eternia_find_page", "method": "launcher.page.find", "always_loaded": False}
    studio = {**page, "name": "eternia_read_drawing", "method": "launcher.drawing.read",
              "when_closed": "The person can turn on \"Agents may work in Studio\" in Settings."}

    def opens(*tools):
        async def opened(session_id):
            rpc, _window = await authority.client()
            await rpc("session.resume", session_id=session_id)
            await rpc("plugin.eternia-harness.app_functions.declare", session_id=session_id, tools=list(tools))

        return opened

    held = authority.turn(before=opens(page, later, studio)).session_id
    offered = model.tools(-1)
    assert page["name"] in offered
    shown = _shown(persona, held)
    assert page["name"] in shown["eager"] and later["name"] in shown["deferred"]
    assert current_launcher_link() is None

    bare = authority.turn().session_id  # no Eternia declared this one: its list and its turn have neither
    assert page["name"] not in model.tools(-1)
    for name in (page["name"], later["name"]):
        assert "Open this chat in Eternia" in _shown(persona, bare)["unavailable"][name]["needs"]["text"]
    model.script = [{"tool": "tool_call", "args": {"name": page["name"], "arguments": {}}}, {"text": "none"}]
    authority.turn(session_id=bare)
    assert "Open this chat in Eternia" in model.tool_results()[-1]

    # Another chat is open too, begun while the person had the setting off: both are told of the setting.
    model.script = [{"tool": "tool_call", "args": {"name": studio["name"], "arguments": {}}}, {"text": "none"}]
    off = authority.turn(before=opens(page)).session_id
    assert "Agents may work in Studio" in model.tool_results()[-1]
    assert _shown(persona, off)["unavailable"][studio["name"]]["needs"]["text"] == studio["when_closed"]
    assert "Open this chat" not in _shown(persona, off)["unavailable"][later["name"]]["needs"]["text"]
    authority.turn(session_id=held)
    assert model.tools(-1) == offered
    _hold(persona, held, "read_only")
    assert page["name"] not in _shown_as(persona, held, "read_only")["eager"]
    _hold(persona, held, "unbounded")

    # MUTATION: leave ``chat_is_watched`` out and a chat that nobody has open any more is said to have them.
    authority.run(_leaves(authority, held))
    assert page["name"] in _shown(persona, held)["unavailable"]


def _shown_as(persona, session_id, mode):
    from agent_runtime.chat_tools import preview_tool_surface

    return preview_tool_surface(persona, session_id, mode, {})


async def _leaves(authority, session_id):
    """Every window closes: no connection is attached to the chat any more."""
    authority.held["authority"].sessions[session_id].subscribers.clear()

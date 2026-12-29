"""A tool call that did not run says why, to the agent, in the live chat and in the chat read again; and a tool that
cannot run here says what it needs."""

from __future__ import annotations

import json
import types

import pytest

from agent_runtime.chat_tools import ChatToolPermissionStore, refused_calls, tool_needs
from agent_runtime.chat_tools.bundled_toolsets import write_approval
from agent_runtime.serve_process.gateway_view import device_result
from agent_runtime.vocabulary import RefusedCall, read_refused_call
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

PLUGIN = "plugin.eternia-harness."


def _told(authority, turn):
    """``{call id: (name, what the live chat was told, what the chat page says)}`` of the turn's calls, in order."""

    async def page():
        rpc, _ = await authority.client()
        return (await rpc(PLUGIN + "chat_page", session_id=turn.session_id))["messages"]

    live = {}
    for event in turn.events:
        payload = event.get("payload") or {}
        call = payload.get("tool_call_id") or payload.get("tool_id")
        if event.get("type") in ("tool.start", "tool.complete", PLUGIN + "tool.extra") and call:
            live.setdefault(call, {})[event["type"]] = payload
    rows = {row["tool_call_id"]: row for row in authority.run(page()) if row["role"] == "tool"}
    return [types.SimpleNamespace(name=got["tool.start"]["name"], end=got["tool.complete"], live=got[PLUGIN + "tool.extra"]["refused"],
                                  row=rows[call]) for call, got in live.items()]


@pytest.mark.timeout(60)  # a real gateway start and two turns
def test_a_write_under_look_only_says_the_level_stopped_it(persona_turns, tmp_path):  # noqa: F811
    """Called by name, which upstream's name check turns back, and through the search, which the hook does."""
    authority, model, _persona = persona_turns
    chat, target = authority.turn("hello").session_id, tmp_path / "x"
    ChatToolPermissionStore().set(persona_id="neko", session_id=chat, mode="read_only", reason="the chat's level")
    write_approval(authority.home, "web", mode="revoke")
    write = {"path": str(target), "content": "x"}
    model.script = [{"tool": "write_file", "args": write},
                    {"tool": "tool_call", "args": {"name": "terminal", "arguments": {"command": f"touch {target}"}}},
                    {"tool": "web_search", "args": {"query": "x"}}, {"text": "ok"}]
    turn = authority.turn("write it", session_id=chat)

    named, bridged, off = _told(authority, turn)
    assert not target.exists() and turn.outcome == "completed"
    assert (named.name, named.live["code"], named.live["level"], named.live["group"]) == ("write_file", "level", "look", "file")
    assert (bridged.name, bridged.live["code"], bridged.live["group"]) == ("terminal", "level", "terminal")
    assert (off.live["code"], off.live["level"], off.live["group"]) == ("switched_off", None, "web")
    for call in (named, bridged, off):
        assert call.end["is_error"] is True and call.live["text"] in str(call.end)
        assert call.row["refused"] == call.live and "[refused:" not in call.row["content"]
    # The agent reads the same reason, and a phone the same fields off the row as it is stored.
    said = model.tool_results()[-1]
    assert read_refused_call(said).code == "switched_off"
    [row] = device_result("session.resume", {"messages": [
        {"role": "tool", "tool_name": "web_search", "content": said}]})["messages"]
    assert row["refused"] == off.live and row["is_error"] is True and "[refused:" not in row["content"]


def test_a_chrome_tool_names_the_running_chrome_it_needs(monkeypatch):
    from agent_runtime.chat_tools import compute_tool_surface

    monkeypatch.setattr(tool_needs, "_has_the_browser_program", lambda: True)
    monkeypatch.setattr("tools.browser_cdp_tool._browser_cdp_check", lambda: False)
    from tools.registry import invalidate_check_fn_cache

    invalidate_check_fn_cache()
    rows = compute_tool_surface(enabled_toolsets=["browser-cdp"]).receipt()["unavailable"]
    for name in ("browser_cdp", "browser_dialog"):
        assert rows[name]["needs"]["code"] == "running_chrome" and "Start Chrome" in rows[name]["needs"]["text"]
        assert (rows[name]["reason"], rows[name]["restorable_via"]) == ("check_fn_unavailable", "browser.cdp_url")
        told = refused_calls.why_refused(name)
        assert told.code == "cannot_run" and rows[name]["needs"]["text"] in told.text


def test_a_tool_the_config_always_sends_names_the_setting(monkeypatch):
    from hermes_constants import get_hermes_home

    from agent_runtime.chat_tools import compute_tool_surface

    (get_hermes_home() / "config.yaml").write_text(
        "tools:\n  tool_search:\n    never_defer: [web_search]\n", encoding="utf-8")
    sent = compute_tool_surface(enabled_toolsets=["web", "todo", "skills"]).receipt()["eager"]
    assert sent["web_search"]["restorable_via"] == "tools.tool_search.never_defer"
    assert sent["todo_list"]["reason"] == "promoted_eager" and "restorable_via" not in sent["todo_list"]


@pytest.mark.parametrize("content", [
    None, "[refused: level]", '{"error": "no such file"}', '{"error": "x\\n[refused: level]", "output": "y"}',
    '{"error": "x\\n[refused: nonsense]"}', '{"output": "x\\n[refused: level]"}',
])
def test_a_call_that_ran_is_no_refusal(content):
    assert read_refused_call(content) is None


def test_a_refusal_is_read_back_whole():
    for kept in (RefusedCall("level", "write_file did not run.", "look", "file"), RefusedCall("other", "No.")):
        told = json.dumps({"error": kept.told()})
        assert read_refused_call(told) == read_refused_call(told + "\n\nA hint about the folder.") == kept

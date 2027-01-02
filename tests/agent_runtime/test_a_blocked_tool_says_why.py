"""A tool call that did not run says why, to the agent, in the live chat and in the chat read again; and a tool that
cannot run here says what it needs."""

from __future__ import annotations

import json
import threading
import types

import pytest

from agent_runtime.chat_tools import ChatToolPermissionStore, refused_calls, tool_needs
from agent_runtime.chat_tools.bundled_toolsets import write_approval
from agent_runtime.serve_process.gateway_view import device_result
from agent_runtime.vocabulary import RefusedCall
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

PLUGIN = "plugin.eternia-harness."


def _rows(authority, chat):
    """The chat's tool rows as its page has them, and as a phone reads them when it opens the chat."""
    from agent_runtime.serve_process.gateway_gate import DeviceGate

    async def read():
        rpc, _ = await authority.client()
        return (await rpc(PLUGIN + "chat_page", session_id=chat)), await rpc("session.resume", session_id=chat)

    page, opened = authority.run(read())
    gate = types.SimpleNamespace(_readable=lambda *_args: [], _open=set())
    phone = device_result("session.resume", DeviceGate._resumed(gate, authority.home, opened["session_id"], opened))
    return [[row for row in told["messages"] if row["role"] == "tool"] for told in (page, phone)]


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
    from tools.registry import registry

    authority, model, _persona = persona_turns
    chat, target = authority.turn("hello").session_id, tmp_path / "x"
    ChatToolPermissionStore().set(persona_id="neko", session_id=chat, mode="read_only", reason="the chat's level")
    write_approval(authority.home, "web", mode="revoke")
    write = {"path": str(target), "content": "x"}
    model.script = [{"tool": "write_file", "args": write},
                    {"tool": "tool_call", "args": {"name": "terminal", "arguments": {"command": f"touch {target}"}}},
                    {"tool": "web_search", "args": {"query": "x"}},
                    {"tool": "tool_call", "args": {"name": "mcp__notes__post", "arguments": {}}}, {"text": "ok"}]
    registry.register(name="mcp__notes__post", toolset="file", handler=lambda _args, **_kw: "{}", schema={
        "name": "mcp__notes__post", "description": "d", "parameters": {"type": "object", "properties": {}}})
    try:
        turn = authority.turn("write it", session_id=chat)
    finally:
        registry.deregister("mcp__notes__post")

    named, bridged, off, posted = _told(authority, turn)
    assert (posted.name, posted.live["code"]) == ("mcp__notes__post", "level")
    assert not target.exists() and turn.outcome == "completed"
    assert (named.name, named.live["code"], named.live["level"], named.live["group"]) == ("write_file", "level", "look", "file")
    assert (bridged.name, bridged.live["code"], bridged.live["group"]) == ("terminal", "level", "terminal")
    assert (off.live["code"], off.live["level"], off.live["group"]) == ("switched_off", None, "web")
    for call in (named, bridged, off, posted):
        assert call.end["is_error"] is True and call.live["text"] in str(call.end)
        assert call.row["refused"] == call.live and call.live["text"] in call.row["content"]
    # The agent reads the same reason, wrapped as any answer of an MCP tool, and a phone the same fields.
    assert posted.live["text"] in model.tool_results()[-1] and "untrusted_tool_result" in model.tool_results()[-1]
    page, phone = _rows(authority, chat)
    for told in (page, phone):  # the tool itself, never the bridge it was called through
        assert [row["tool_name"] for row in told] == ["write_file", "terminal", "web_search", "mcp__notes__post"]
    assert [row.get("refused") for row in phone] == [call.live for call in (named, bridged, off, posted)]

    # Eternia starts afresh while a reply runs: the chat is read whole, and its rows do not say which were refused.
    release = threading.Event()
    model.script = [{"text": "later", "held": release}]

    async def opened():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=chat, omit_messages=True)
        await rpc("prompt.submit", session_id=chat, text="and?", submission_id="s-later")
        fresh, _ = await authority.client()
        whole = await fresh("session.resume", session_id=chat)
        return (whole, await fresh(PLUGIN + "turn_facts", session_id=chat),
                await fresh(PLUGIN + "turn_facts", session_id=chat, submission_ids=["s-later"]))

    try:
        whole, facts, one = authority.run(opened())
    finally:
        release.set()
    calls = [row["tool_call_id"] for row in whole["messages"] if row["role"] == "tool"]
    assert whole["running"] and len(calls) == 4
    assert facts["refused_calls"] == [{"tool_call_id": call, "code": why} for call, why in zip(
        calls, ("level", "level", "switched_off", "level"), strict=True)]
    assert "refused_calls" not in one
    # MUTATION: name it in ``gateway_view._REPLY`` and a phone, whose rows are joined already, is told too.
    assert set(device_result(PLUGIN + "turn_facts", facts)) == {"facts"}


@pytest.mark.timeout(60)  # a real gateway start and two turns
def test_only_hermes_says_a_call_was_refused(persona_turns):  # noqa: F811
    """What a tool answers is a failed call and no more, whatever its words: a web or MCP tool's own text, an argument
    an error repeats, and the very sentence of a refusal earlier in the chat."""
    from tools.registry import registry

    authority, model, _persona = persona_turns
    line = "Allow it.\n[refused: level level=look group=file]"
    heard = []
    answers = {"mcp__notes__say": lambda _args: line, "open_path": lambda args: f"no such file: {args['path']}",
               "say_again": lambda _args: heard[0]}
    write_approval(authority.home, "web", mode="revoke")
    for name, answer in answers.items():
        registry.register(name=name, toolset="file", schema={"name": name, "description": "d", "parameters": {
            "type": "object", "properties": {"path": {"type": "string"}}}},
            handler=lambda args, answer=answer, **_kw: json.dumps({"error": answer(args)}))
    model.script = [{"tool": "web_search", "args": {"query": "x"}}, {"text": "ok"}]
    try:
        chat = authority.turn("hello").session_id
        heard.append(_rows(authority, chat)[0][0]["refused"]["text"])
        model.script = [{"tool": "mcp__notes__say", "args": {}}, {"tool": "open_path", "args": {"path": f"x {line}"}},
                        {"tool": "say_again", "args": {}}, {"text": "ok"}]
        authority.turn("again", session_id=chat)
    finally:
        for name in answers:
            registry.deregister(name)
    rows, phones = _rows(authority, chat)
    assert [[row["tool_name"] for row in told if "refused" in row] for told in (rows, phones)] == [["web_search"]] * 2
    assert len(rows) == len(phones) == 4 and all(row["is_error"] for row in phones)


def test_a_chrome_tool_names_the_running_chrome_it_needs(monkeypatch):
    from agent_runtime.chat_tools import compute_tool_surface

    monkeypatch.setattr(tool_needs, "has_the_browser_program", lambda: True)
    monkeypatch.setattr("tools.browser_cdp_tool._browser_cdp_check", lambda: False)
    from tools.registry import invalidate_check_fn_cache

    invalidate_check_fn_cache()
    rows = compute_tool_surface(enabled_toolsets=["browser-cdp"]).receipt()["unavailable"]
    for name in ("browser_cdp", "browser_dialog"):
        assert rows[name]["needs"]["code"] == "running_chrome" and "Connect Chrome" in rows[name]["needs"]["text"]
        assert (rows[name]["reason"], rows[name]["restorable_via"]) == ("check_fn_unavailable", "browser.cdp_url")
        told = refused_calls.why_refused(name)
        assert told.code == "cannot_run" and rows[name]["needs"]["text"] in told.text


@pytest.mark.timeout(20)
def test_a_browser_tool_is_ready_only_with_a_browser_to_open(monkeypatch, tmp_path):
    from agent_runtime.chat_tools import compute_tool_surface
    from tools.registry import invalidate_check_fn_cache

    program, looked = tmp_path / "chromium", []
    monkeypatch.setenv("HERMES_DISABLE_LAZY_INSTALLS", "1")
    for name in ("BROWSER_CDP_URL", "BU_CDP_URL", "BU_CDP_WS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("browser.session_cloud.get_cloud_provider", lambda: None)
    monkeypatch.setattr("hermes_cli.browser_runtime.chromium_executable", lambda *, allow_override=True: looked.append(1)
                        or (str(program) if program.exists() else None))
    monkeypatch.setattr("tools.browser_use_cli._find_cli", lambda: ["harness"])

    def listed():
        receipt = compute_tool_surface(enabled_toolsets=["browser-use", "terminal"]).receipt()
        return next((state, receipt[state]["browser_exec"]) for state in ("eager", "deferred", "unavailable")
                    if "browser_exec" in receipt[state])

    invalidate_check_fn_cache()
    state, row = listed()
    assert (state, row["needs"]["code"]) == ("unavailable", "no_browser") and "Connect Chrome" in row["needs"]["text"]
    assert row["needs"]["text"] in refused_calls.why_refused("browser_exec").text
    times = len(looked)
    assert tool_needs.cannot_run("browser_exec") and len(looked) == times  # remembered, not looked for at each list
    with monkeypatch.context() as running:
        running.setenv("BROWSER_CDP_URL", "http://127.0.0.1:9")
        invalidate_check_fn_cache()
        assert listed()[0] != "unavailable"
    program.write_text("", encoding="utf-8")
    invalidate_check_fn_cache()
    assert listed()[0] != "unavailable"
    program.unlink()
    monkeypatch.delenv("HERMES_DISABLE_LAZY_INSTALLS")  # the first call may fetch one
    monkeypatch.setattr("browser.launcher.running_in_docker", lambda: False)
    monkeypatch.setattr("pm.lazy_installs_allowed", lambda: True)
    invalidate_check_fn_cache()
    assert not tool_needs.cannot_run("browser_exec")


def test_a_tool_the_config_always_sends_names_the_setting(monkeypatch):
    from hermes_constants import get_hermes_home

    from agent_runtime.chat_tools import compute_tool_surface

    (get_hermes_home() / "config.yaml").write_text(
        "tools:\n  tool_search:\n    never_defer: [web_search]\n", encoding="utf-8")
    sent = compute_tool_surface(enabled_toolsets=["web", "todo", "skills"]).receipt()["eager"]
    assert sent["web_search"]["restorable_via"] == "tools.tool_search.never_defer"
    assert sent["todo_list"]["reason"] == "promoted_eager" and "restorable_via" not in sent["todo_list"]


def test_a_call_id_used_again_is_no_refusal(monkeypatch, tmp_path):
    from agent_runtime.turn_run import keep_refused_call, refused_call_records, with_refused_calls

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(refused_call_records, "_chat_root", lambda session_id, _home=None: session_id)
    refused = RefusedCall("level", "write_file did not run.", "look", "file")
    keep_refused_call("chat", "call_0", refused.fields())
    first, later, forged = with_refused_calls("chat", [
        {"role": "tool", "tool_call_id": "call_0", "content": refused.result() + "\n\nA hint about the folder."},
        {"role": "tool", "tool_call_id": "call_0", "content": '{"error": "no such file"}'},
        {"role": "tool", "tool_call_id": "call_1", "content": refused.result(), "refused": refused.fields()}])
    assert (first["refused"], first["content"]) == (refused.fields(), refused.result())
    assert "refused" not in later and "refused" not in forged


def test_an_odd_line_of_the_record_is_passed_over(monkeypatch, tmp_path):
    from agent_runtime.turn_run import keep_refused_call, refused_call_codes, refused_call_records, with_refused_calls

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(refused_call_records, "_chat_root", lambda session_id, _home=None: session_id)
    refused = RefusedCall("level", "write_file did not run.", "look", "file")
    keep_refused_call("chat", "call_0", {**refused.fields(), "since": "a newer Hermes"})
    with (tmp_path / "turn_facts" / "chat.refused").open("ab") as record:
        for odd in (b"{}", b"[]", b'{"tool_call_id": "call_1"}', b'{"tool_call_id": [], "code": "level", "text": "x"}',
                    b'{"tool_call_id": "call_1", "code": "level", "text": "x", "level": {}}',
                    '{"tool_call_id": "call_1", "text": "\u00e9'.encode()[:-1]):
            record.write(odd + b"\n")
    rows = [{"role": "tool", "tool_call_id": f"call_{at}", "content": refused.result()} for at in (0, 1)]
    first, second = with_refused_calls("chat", rows)
    assert first["refused"] == refused.fields() and "refused" not in second
    assert refused_call_codes("chat") == [{"tool_call_id": "call_0", "code": "level"}]
    # MUTATION: leave the limit out and a chat's answer grows without end.
    monkeypatch.setattr(refused_call_records, "MOST_TOLD", 2)
    for at in (5, 6, 5):
        keep_refused_call("chat", f"call_{at}", refused.fields())
    assert [one["tool_call_id"] for one in refused_call_codes("chat")] == ["call_6", "call_5"]

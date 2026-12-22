"""Upstream documentation evolves independently of the fork's wire budget."""


def test_a_briefed_builtin_keeps_upstream_text_in_the_registry():
    """No built-in is briefed at registration (``terminal`` left 2026-09-26, lane PF-1):
    the registry holds upstream's live text for ``tool_describe``, the wire gets the brief."""
    from tools.registry import discover_builtin_tools, registry
    from tools.terminal_tool import TERMINAL_SCHEMA
    from agent_runtime.chat_tools.tool_full_descriptions import full_tool_description

    discover_builtin_tools()
    registered = registry.get_entry("terminal").schema
    assert registered["description"] == TERMINAL_SCHEMA["description"]
    assert registered["description"] != BRIEF_DESCRIPTIONS["terminal"]
    assert full_tool_description("terminal") is None  # tool_describe serves the registry text
    wire = brief_request_tools({"tools": [{"type": "function", "function": registered}]})
    assert wire["tools"][0]["function"]["description"] == BRIEF_DESCRIPTIONS["terminal"]
    assert wire["tools"][0]["function"]["parameters"] is registered["parameters"]


# --- the wire middleware (lane MOVE-A, 2026-09-24) ---------------------------

import importlib.util
from pathlib import Path

from agent_runtime.chat_tools.downstream_schema import BRIEF_DESCRIPTIONS, brief_request_tools

_PARAMS = {"type": "object", "properties": {"questions": {"type": "array"}}}
_FULL = "Upstream's full clarify documentation."


def _plugin():
    path = Path(__file__).resolve().parents[3] / "plugins" / "eternia-harness" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_eternia_harness_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_chat_completions_shape_gets_the_brief_and_keeps_parameters():
    request = {"model": "m", "tools": [
        {"type": "function", "function": {"name": "clarify", "description": _FULL, "parameters": _PARAMS}},
        {"type": "function", "function": {"name": "custom_plugin", "description": "keep", "parameters": {}}},
    ]}
    out = brief_request_tools(request)
    assert out["tools"][0]["function"]["description"] == BRIEF_DESCRIPTIONS["clarify"]
    assert out["tools"][0]["function"]["parameters"] is _PARAMS
    assert out["tools"][1]["function"]["description"] == "keep"
    assert request["tools"][0]["function"]["description"] == _FULL  # input not mutated
    assert out["model"] == "m"


def test_a_provider_that_renames_a_tool_changes_neither_its_brief_nor_its_block():
    """What a Claude sign-in's request really carries, built by upstream; OpenAI's own spelling beside it."""
    from agent.transports.anthropic import AnthropicTransport
    from agent_runtime.chat_tools.tool_blocks import bound_tool_block, drop_blocked_request_tools

    listing = "Search 7 additional tools that are loaded on demand. More.\n\nweather_lookup: the forecast."
    tools = [{"type": "function", "function": {"name": name, "description": text, "parameters": _PARAMS}} for name, text in (
        ("tool_search", listing), ("tool_call", listing), ("clarify", _FULL), ("session_search", "Search every earlier conversation by its words. More."),
        ("web_search", _FULL))]
    request = AnthropicTransport().build_kwargs(
        model="claude-opus-5-6", messages=[{"role": "user", "content": "hi"}], tools=tools, is_oauth=True)
    with bound_tool_block({"web_search", "session_search"}):
        # MUTATION: compare the wire's own name and the blocked tools are offered to the agent.
        left = [tool["name"] for tool in drop_blocked_request_tools(request)["tools"]]
    assert left == ["mcp__tool_search", "mcp__tool_call", "mcp__clarify"]
    told = {tool["name"]: tool["description"] for tool in brief_request_tools(request)["tools"]}
    assert told["mcp__tool_search"] == told["mcp__tool_call"] == listing
    assert told["mcp__clarify"] == BRIEF_DESCRIPTIONS["clarify"]
    assert told["mcp__chat_history_lookup"] == "Search every earlier conversation by its words."  # renamed for Anthropic's billing check: upstream's text stays

    assert brief_request_tools({"tools": [{"name": "hermes_tool_search", "description": listing, "parameters": {}}]}) is None


def test_responses_shape_gets_the_brief():
    request = {"tools": [{"type": "function", "name": "session_search", "description": _FULL,
                          "parameters": _PARAMS, "strict": False}]}
    tool = brief_request_tools(request)["tools"][0]
    assert tool["description"] == BRIEF_DESCRIPTIONS["session_search"]
    assert tool["strict"] is False and tool["parameters"] is _PARAMS


def test_anthropic_shape_gets_the_brief_and_keeps_cache_control():
    request = {"tools": [{"name": "write_file", "description": _FULL, "input_schema": _PARAMS,
                          "cache_control": {"type": "ephemeral"}}]}
    tool = brief_request_tools(request)["tools"][0]
    assert tool["description"] == BRIEF_DESCRIPTIONS["write_file"]
    assert tool["cache_control"] == {"type": "ephemeral"}


def test_no_rewrite_returns_none():
    assert brief_request_tools({"messages": []}) is None
    already = {"tools": [{"name": "clarify", "description": BRIEF_DESCRIPTIONS["clarify"]}]}
    assert brief_request_tools(already) is None


def test_clarify_brief_follows_the_question_cap():
    from tools.clarify_tool import MAX_QUESTIONS

    assert f"1-{MAX_QUESTIONS}" in BRIEF_DESCRIPTIONS["clarify"]


def test_execute_code_brief_keeps_limits_and_defers_helpers():
    brief = BRIEF_DESCRIPTIONS["execute_code"]
    for needle in ("5-min", "50KB", "50-call", "from hermes_tools import", "tool_describe"):
        assert needle in brief
    assert "json_parse" not in brief
    from tools.code_execution_tool import build_execute_code_schema

    full = build_execute_code_schema()["description"]
    for helper in ("json_parse", "shell_quote", "retry"):
        assert helper in full


def test_plugin_registers_the_middleware_and_returns_the_rewrite():
    plugin = _plugin()
    registered = []

    class _Ctx:
        def __getattr__(self, name):
            return lambda *a, **k: None

        def register_middleware(self, kind, callback):
            registered.append((kind, callback))

    plugin.register(_Ctx())
    assert [kind for kind, _ in registered].count("llm_request") == 1
    callback = dict(registered)["llm_request"]
    request = {"tools": [{"name": "clarify", "description": _FULL, "input_schema": _PARAMS}]}
    result = callback(request=request, session_id="s", api_mode="anthropic_messages")
    assert result["request"]["tools"][0]["description"] == BRIEF_DESCRIPTIONS["clarify"]
    assert callback(request={"messages": []}) is None


def test_final_wire_tool_metrics_survive_post_turn_agent_refresh():
    import json
    from types import SimpleNamespace
    from agent_runtime.vocabulary import bind_persona_turn_agent
    from agent_runtime.chat_turn.engine.profile_runner.prompt_surface_accounting import _agent_tool_names, _agent_tools_json_bytes, _agent_wire_tool_chars
    agent = SimpleNamespace(tools=[])
    request = {"model": "m", "tools": [
        {"type": "function", "function": {"name": "clarify", "description": _FULL, "parameters": _PARAMS}},
        {"type": "function", "function": {"name": "tool_search", "description": "Search.\n\nActual listing"}},
    ]}
    with bind_persona_turn_agent(agent):
        changed = _plugin().brief_tool_descriptions(request=request)
        wire = changed["request"] if changed else request
        agent.tools = [{"type": "function", "function": {"name": "post_turn_only"}}]
        assert _agent_tool_names(agent) == ["clarify", "tool_search"]
        assert _agent_tools_json_bytes(agent) == len(json.dumps(wire["tools"], ensure_ascii=False, default=str).encode("utf-8"))
        expected = {tool["function"]["name"]: len(json.dumps(tool, ensure_ascii=False, separators=(",", ":"), default=str)) for tool in wire["tools"]}
        assert _agent_wire_tool_chars(agent) == expected
        _plugin().brief_tool_descriptions(request={"tools": []})
        assert _agent_tool_names(agent) == ["clarify", "tool_search"]
    with bind_persona_turn_agent(agent):
        assert _agent_tool_names(agent) == ["post_turn_only"]

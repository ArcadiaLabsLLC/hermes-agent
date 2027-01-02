"""Every request carries short tool texts with the parameters whole, and a renamed tool keeps its block."""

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
    from tools.registry import discover_builtin_tools

    discover_builtin_tools()  # upstream reads a wire name back only for a registered tool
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


def test_an_effort_that_needs_the_clock_goes_with_it():
    """OpenAI's own API refuses the one without the other, and the clock is a tool nobody allowed."""
    from agent_runtime.chat_tools.tool_blocks import AllToolsBut, bound_tool_block, drop_blocked_request_tools

    lasting = {"effort": "persistent", "experimental": {"persistent": {}}}
    request = {"tools": [{"type": "clock"}, {"type": "function", "name": "memory"}], "reasoning": lasting}
    with bound_tool_block(frozenset({"memory"})):
        assert drop_blocked_request_tools(request)["reasoning"] == lasting
    for allowed in ({"memory"}, ()):
        with bound_tool_block(AllToolsBut(allowed)):
            assert drop_blocked_request_tools(request)["reasoning"] == {"effort": "max"}
    assert request["reasoning"] == lasting

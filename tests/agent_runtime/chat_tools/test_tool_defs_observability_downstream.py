"""Fork-owned: ``tools.schemas.get_tool_definitions`` carries the standalone
``tool_describe`` whenever the tool-search assembly runs (``agent_runtime/chat_tools/tool_defs_observability.py``,
lane FOOTPRINT-DROP 2026-09-27)."""

from __future__ import annotations

from tools import schemas


def _names(**kwargs) -> list[str]:
    tools = schemas.get_tool_definitions(enabled_toolsets=["file"], quiet_mode=True, **kwargs)
    return [tool["function"]["name"] for tool in tools]


def test_tool_describe_is_injected_when_the_assembly_runs():
    assert "tool_describe" in _names(skip_tool_search_assembly=False)


def test_positive_control_a_skipped_assembly_gets_no_injection():
    assert "tool_describe" not in _names(skip_tool_search_assembly=True)


def test_discovery_reports_a_change_only_when_the_public_generation_moves(monkeypatch):
    from agent_runtime import chat_tools
    from hermes_cli import plugins
    from tools.registry import ToolRegistry

    generation = 51

    def discover():
        nonlocal generation
        generation += 1

    monkeypatch.setattr(ToolRegistry, "generation", property(lambda self: generation))
    monkeypatch.setattr(chat_tools.plugin_uses, "admit_for_toolsets", lambda enabled: None)
    monkeypatch.setattr(plugins, "discover_plugins", discover)
    assert chat_tools.ensure_plugin_tools_discovered(["file"]) is True
    monkeypatch.setattr(plugins, "discover_plugins", lambda: None)
    assert chat_tools.ensure_plugin_tools_discovered(["file"]) is False

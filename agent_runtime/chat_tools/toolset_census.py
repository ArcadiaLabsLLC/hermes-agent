"""The census: toolsets a loaded PLUGIN registered that no persona's declaration names.

Slice 2 of the tool-visibility split
(``docs/agent-runtime-harness/archive/tool-visibility-authority-split-2026-10-08.md`` §3).
A plugin that registers tools into a toolset nobody declares reaches no persona —
``unbounded`` no longer widens the declaration (S0a A1) — and before this module
nothing said so: a teammate's Lens-as-a-tool plugin never surfaced and no row told
anyone why. The census is that row. Its one reader is ``persona tool-diff`` (one
persona's declaration). A serve does not compute it at its start: the plugin discovery it needs held up
the first lists Eternia asked for by about a second.

What counts as "registered" is deliberately the PLUGIN population: the registry after
``hermes_cli.plugins.discover_plugins()``, minus the builtin toolsets the committed
manifest names (``agent_runtime.chat_tools.toolset_manifest``), minus ``mcp-*`` (admission's domain) and
minus upstream's include-only composites. The registry also holds builtin toolsets in
any process that imported ``model_tools``; subtracting them keeps the answer the same
in ``tool-diff`` (which never imports it) and in a warm serve (which has), and keeps
the line about what a plugin brought rather than about upstream's own opt-in surface.
Never ``import model_tools`` here (S0a A6a).
"""

from __future__ import annotations

from collections.abc import Iterable

from agent_runtime.chat_tools.personas import ToolsetDeclaration
from agent_runtime.chat_tools.toolset_names import MCP_TOOLSET_PREFIX

__layer__ = "stores"


def _plugin_registered_toolsets() -> set[str]:
    from hermes_cli.plugins import discover_plugins
    from tools.registry import registry
    from agent_runtime.chat_tools.toolset_manifest import builtin_toolset_names
    from tools.toolsets import TOOLSETS
    from agent_runtime.chat_tools.plugin_uses import held_toolsets

    discover_plugins()
    builtin = set(builtin_toolset_names())
    composites = {
        name
        for name, definition in TOOLSETS.items()
        if definition.get("includes") and not definition.get("tools")
    }
    return {
        str(name)
        # A plugin this process held back (``plugin_uses``) registers its toolsets when loaded.
        for name in {*registry.get_registered_toolset_names(), *held_toolsets()}
        if str(name) not in builtin
        and str(name) not in composites
        and not str(name).startswith(MCP_TOOLSET_PREFIX)
    }


def undeclared_registered_toolsets(declarations: Iterable[ToolsetDeclaration]) -> tuple[str, ...]:
    """Plugin-registered toolsets none of ``declarations`` names, sorted."""

    declared = {name for declaration in declarations for name in declaration.toolsets}
    return tuple(sorted(_plugin_registered_toolsets() - declared))

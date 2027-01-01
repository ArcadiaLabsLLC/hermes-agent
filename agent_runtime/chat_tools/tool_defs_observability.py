"""Fork-owned half of ``model_tools.get_tool_definitions``: plugin discovery before a memo
miss, and the standalone ``tool_describe`` injection (CARRY per PAR-DESIGN 7b: bridge dispatch
precedes every hook). The memo's per-thread hit and miss counters are the init-phase receipts'
own (``agent_runtime/observability/agent_init.py``).

Moved out of ``model_tools.py`` by lane FOOTPRINT-DROP (2026-09-27); the upstream module
keeps its imports, two counter bumps and one injection call. The injection retires with a
tool-filter/injection hook PR.
"""

from __future__ import annotations

import logging

__layer__ = "stores"

logger = logging.getLogger("model_tools")

def ensure_plugin_tools_discovered(enabled_toolsets=None) -> bool:
    """Discover plugins for the ACTIVE home before a schema recomputation walks the registry.

    ``model_tools`` discovers once at import, but plugin managers are per resolved home: a
    process that later serves another profile (or re-homes) found its plugin tools only when
    something inside the walk lazily discovered them, so the first tool list of that home
    lacked ``skill_search`` and the second had it (h10b-fix, owner 2026-09-29). Idempotent;
    runs only on a memo miss (never on the hit path: an idempotent call still resolves the home).

    Returns True when this call changed the registry generation — a first discovery registers
    the plugin's tools — so the caller re-keys its memo AFTER it; keyed before, the first list
    of a home was stored under a generation that no longer exists and built a second time.

    In a process that loads only the plugins its agents use (``agent_runtime.chat_tools.plugin_uses``:
    the serve), ``enabled_toolsets`` are admitted first (``None`` =
    every toolset), so the list never misses a plugin it asks for; elsewhere a no-op.
    """
    try:
        from agent_runtime.chat_tools.browser_to_open import ask_for_a_browser_to_open
        from agent_runtime.chat_tools.plugin_uses import admit_for_toolsets
        from agent_runtime.upstream_doors import tool_registry_generation
        from hermes_cli.plugins import discover_plugins

        # MUTATION: drop it and test_a_browser_tool_is_ready_only_with_a_browser_to_open has it ready with none.
        ask_for_a_browser_to_open()
        before = tool_registry_generation()
        # MUTATION: drop this admission and test_plugin_uses' "a tool list
        # admits the plugins of the toolsets it asks for" reddens.
        admit_for_toolsets(enabled_toolsets)
        discover_plugins()
        return tool_registry_generation() != before
    except Exception as exc:  # pragma: no cover — never break tool loading
        logger.debug("plugin discovery before tool definitions failed: %s", exc)
        return False


def with_tool_describe(filtered_tools, skip_tool_search_assembly: bool):
    """``filtered_tools`` with the standalone ``tool_describe`` present, unless the
    tool-search assembly is skipped or the list is empty; a failure leaves it as it was.
    Also surfaces every never-defer name that matches no registered tool (lane h-defer)."""
    try:
        from agent_runtime.chat_tools.never_defer import warn_unmatched_never_defer

        warn_unmatched_never_defer()
    except Exception as exc:  # pragma: no cover — a diagnostic never breaks tool loading
        logger.debug("never_defer check skipped: %s", exc)
    if skip_tool_search_assembly or not filtered_tools:
        return filtered_tools
    try:
        from agent_runtime.chat_tools.tool_describe import ensure_tool_describe_present

        return ensure_tool_describe_present(filtered_tools)
    except Exception as exc:
        logger.warning("tool_describe injection skipped: %s", exc)
        return filtered_tools

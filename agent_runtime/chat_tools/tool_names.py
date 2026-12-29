"""The tools of a set of toolsets, which tools may change something, and the schema token estimate.

Name questions only: which tools a toolset holds (the committed manifest plus the plugin and MCP tools in the
live registry), which of them may change something, and what their schemas cost on the wire.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Iterable

from tools.registry import registry

from agent_runtime.chat_tools.registry_population import (
    ensure_plugin_tools_registered,
    ensure_tool_registry_populated,
)
from agent_runtime.chat_tools.toolset_manifest import builtin_tool_names_for_toolsets

__layer__ = "stores"


#: The tools that write a file: Lens can undo exactly these, and a turn holding one can mutate files.
FILE_WRITE_TOOLS = frozenset({"apply_patch", "edit_file", "file.edit", "file.write", "patch", "write_file"})
#: The tools that only read, look or ask: the ONE place a built-in tool says so. Whatever is not named here counts as
#: one that can change something (:func:`may_change`), so a tool added later does until somebody names it.
#: ``todo_list`` keeps the agent's own plan of the chat; the two ``lens_propose`` tools write a draft that does nothing
#: until the person confirms it, as ``clarify`` asks them.
READING_TOOLS = frozenset({
    "agent_chat_dispatches", "agent_chat_installs", "agent_chat_threads", "clarify", "harness_query", "lens_propose",
    "lens_propose_repair", "lens_read", "read_file", "read_terminal", "read_window_below", "search_files",
    "session_search", "skill_search", "skill_view", "skills_list", "todo_list", "video_analyze", "vision_analyze",
    "web_extract", "web_search",
})


def tool_names_for_toolsets(toolsets: list[str], *, blocked_tool_names: list[str]) -> list[str]:
    """The tools of ``toolsets`` minus ``blocked_tool_names``, sorted."""

    return list(cached_tool_names_for_toolsets(tuple(toolsets), tuple(blocked_tool_names)))


@lru_cache(maxsize=128)
def cached_tool_names_for_toolsets(toolsets: tuple[str, ...], blocked_tool_names: tuple[str, ...]) -> tuple[str, ...]:
    """The tools of these toolsets, minus the blocked ones — a NAME question.

    ``manifest ∪ (registry after an explicit ``discover_plugins()``)``, ruled
    2026-09-04 (R135.4). The manifest half answers every BUILTIN for one JSON
    parse where this used to import ``model_tools``, whose module scope imports
    all 38 registrar modules under ``tools/`` — 3.1 s, paid on the first
    visibility resolve of every process, which on a create is inline on the
    critical path. The registry half is what keeps the answer COMPLETE: plugin
    and MCP tools register into the same singleton and are not in this tree, and
    a manifest-only answer would quietly lose them.

    The union is taken over NAMES and cannot double-count: a builtin present in
    both halves resolves to the same toolset in both, because the manifest is
    gated against the live registry in ``tests/agent_runtime/chat_tools/test_toolset_manifest.py``.

    Not a runnability answer: "can this tool run on this box" is a different
    question with a different door (:func:`ensure_tool_registry_populated`).
    """

    wanted = set(toolsets)
    blocked = set(blocked_tool_names)
    names = set(builtin_tool_names_for_toolsets(toolsets))
    # The plugin half. Explicit and idempotent since R135.4 — it used to ride in
    # on the ``model_tools`` import this function no longer performs, and a
    # reader that skipped it would answer with the builtins alone, memoised for
    # the process's lifetime, with no error anywhere.
    ensure_plugin_tools_registered()
    toolset_for = registry.get_toolset_for_tool
    names.update(
        name
        for name in registry.get_all_tool_names()
        if str(toolset_for(name) or "") in wanted
    )
    return tuple(sorted(name for name in names if name not in blocked))


def estimate_model_tool_tokens(tool_names: list[str]) -> int:
    """What the named tools cost together if every one were sent: the sum of :func:`registered_tool_tokens`."""

    return sum(registered_tool_tokens(tool_names).values())


def registered_tool_tokens(tool_names: Iterable[str]) -> dict[str, int]:
    """Each named tool's size in tokens, from its registered schema as the wire carries it
    (``downstream_schema.wire_tool_tokens``). A name the registry does not hold gets a size for its name alone,
    since no schema is there to measure."""

    from agent_runtime.chat_tools.downstream_schema import wire_tool_tokens

    ensure_tool_registry_populated()  # an unpopulated registry would measure nothing
    sizes: dict[str, int] = {}
    defs: list[dict[str, Any]] = []
    for name in tool_names:
        schema = getattr(registry.get_entry(name), "schema", None)
        if isinstance(schema, dict):
            defs.append({"type": "function", "function": {**schema, "name": name}})
        else:
            sizes[name] = max(8, (len(name) + 96) // 4)
    return {**sizes, **wire_tool_tokens(defs)}


def reading_tools() -> frozenset[str]:
    """Every tool that says it changes nothing: :data:`READING_TOOLS`, the tool-search bridge (the tool it calls is
    judged by its own name), the app functions Eternia marks ``read_only``, and the MCP tools a read-only chat is
    admitted (``mcp.reading_mcp_tools``). Never cached: the app functions are the live registration."""

    from agent_runtime.app_functions import reading_app_function_tools
    from agent_runtime.mcp import reading_mcp_tools
    from tools.tool_search_catalog import BRIDGE_TOOL_NAMES

    return READING_TOOLS | BRIDGE_TOOL_NAMES | reading_app_function_tools() | reading_mcp_tools()


def may_change(name: str) -> bool:
    """Whether a call of ``name`` may change something: True unless the tool says it only reads."""

    return name not in reading_tools()


def mutating_tools() -> frozenset[str]:
    """Every tool known here that may change something, to list or label them; ask :func:`may_change` to decide."""

    from agent_runtime.chat_tools.toolset_manifest import builtin_tool_names

    ensure_plugin_tools_registered()
    return FILE_WRITE_TOOLS.union(builtin_tool_names(), registry.get_all_tool_names()) - reading_tools()


def file_write_tools() -> frozenset[str]:
    """The tools that write files: :data:`FILE_WRITE_TOOLS`."""

    return FILE_WRITE_TOOLS

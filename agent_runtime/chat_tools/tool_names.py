"""The tools of a set of toolsets, the tools that cross the mutation boundary, and the schema token estimate.

Name questions only: which tools a toolset holds (the committed manifest plus the plugin and MCP tools in the
live registry), which of them mutate, and what their schemas cost on the wire.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

from tools.registry import registry

from agent_runtime.chat_tools.registry_population import (
    ensure_plugin_tools_registered,
    ensure_tool_registry_populated,
)
from agent_runtime.chat_tools.toolset_manifest import builtin_tool_names_for_toolsets

__layer__ = "stores"


#: The mutating-tool set. ONE definition: ``read_only`` blocks exactly the tools
#: that cross the mutation boundary, so ``tool_visibility``'s mutation labelling
#: reads this constant (via ``tool_names.read_only_blocks()``) instead of
#: maintaining a second copy of the same names — they drifted apart in two
#: files until 2026-08-09. The course tools joined 2026-10-27
#: (RT-COURSE-TOOLS-NOT-MUTATING): ``course_commit`` pushes to a git remote,
#: ``course_pull_request`` opens a PR, and ``course_checkout`` writes (and
#: fast-forwards) a local working tree — a write ``write_file`` would be blocked for.
#: ``agent_add_instance`` joined 2026-11-20 (RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE): it seats agents
#: on the level — an office write — so a read-only chat may not staff a workspace.
#: The tools that write a file: Lens can undo exactly these, and a turn holding one can mutate files.
FILE_WRITE_TOOLS = frozenset({"apply_patch", "edit_file", "file.edit", "file.write", "patch", "write_file"})
READ_ONLY_BLOCKS = FILE_WRITE_TOOLS | {
    "agent_add_instance", "course_checkout", "course_commit", "course_pull_request", "terminal",
}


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
    """Tokens of the named tools' schemas as the wire carries them, by the chars/4 rule.

    Measured from each tool's registered schema with the fork's wire brief applied
    (``downstream_schema.wire_tool_chars``) — the callable set BEFORE tool-search
    deferral, so it is the cost of shipping every one eager. It replaced a names-only
    envelope (``(len(name) + 96) // 4``, ~12 tokens a tool) that read 1,149 for a lane whose
    request carried ~16.6k (lane h-prompt-tools S0). A name the registry does not hold
    keeps that envelope, since no schema is there to measure.
    """

    from agent_runtime.chat_tools.downstream_schema import wire_tool_chars
    from tools.tool_search_catalog import CHARS_PER_TOKEN

    ensure_tool_registry_populated()  # an unpopulated registry would measure nothing
    defs: list[dict[str, Any]] = []
    unmeasured = 0
    for name in tool_names:
        schema = getattr(registry.get_entry(name), "schema", None)
        if isinstance(schema, dict):
            defs.append({"type": "function", "function": {**schema, "name": name}})
        else:
            unmeasured += max(8, (len(name) + 96) // 4)
    measured = sum(wire_tool_chars(defs).values())
    return math.ceil(measured / CHARS_PER_TOKEN) + unmeasured


def read_only_blocks() -> frozenset[str]:
    """The tools that cross the mutation boundary, built-in half: :data:`READ_ONLY_BLOCKS`."""

    return READ_ONLY_BLOCKS


def mutating_tools() -> frozenset[str]:
    """:func:`read_only_blocks` plus the Launcher app functions the Launcher marks
    mutating (``read_only is False``) — the same set ``read_only`` mode blocks. Never
    cached: the app-function half is the LIVE registration, which a Launcher
    connection changes at any time."""

    from agent_runtime.chat_tools.app_functions.launcher_app_functions import mutating_app_function_tools

    return read_only_blocks() | mutating_app_function_tools()


def file_write_tools() -> frozenset[str]:
    """The tools that write files: :data:`FILE_WRITE_TOOLS`."""

    return FILE_WRITE_TOOLS

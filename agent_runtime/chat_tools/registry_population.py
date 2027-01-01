"""The tool registry, populated on demand: the capability door, plugin discovery and the toolset of a tool.

Importing this module imports no registrar module and no ``tools.schemas``: the NAME questions are answered
off the committed manifest (``toolset_manifest``), and the live registry is reached only through the two
functions below, which say why they populate it.
"""

from __future__ import annotations

from tools.registry import registry

from agent_runtime.chat_tools.toolset_manifest import builtin_toolset_for_tool

__layer__ = "stores"


def ensure_tool_registry_populated():
    """Import ``tools.schemas`` on first use and hand back its toolset lookup.

    **BW-H3: this used to be a module-scope ``from tools.schemas import
    get_toolset_for_tool``, and that one line was the most expensive statement in
    a hermes boot.**

    ``tools.schemas`` is not a passive module. Its module scope runs
    ``discover_builtin_tools()`` — importing every module under ``tools/`` — and
    then ``discover_plugins()``, a walk over 54 plugin manifests. And the
    visibility resolve is reachable at import time from ``hermes_cli.harness_parts.entry``,
    which ``hermes_cli.main`` imports while assembling the top-level argument
    parser. So EVERY ``hermes`` invocation paid a full builtin-tool import plus a
    full plugin discovery walk before it had even parsed its own argv: `hermes
    --version`, the launcher's health-probe child, and the serve child.

    Measured with BW-0's own instrument, warm, matched A/B on this checkout —
    three samples per side, this line eager vs deferred, medians:

        interpreter_ms      2710 -> 1378   (-1332 ms, -49%)
        harness_parser_ms   2110 ->  593

    Paid by every hermes child in the system, not just boot. On the 2026-08-17
    cold boot the log shows two children each running the 54-plugin walk before
    either emitted its ``booting`` frame.

    **Why an accessor and not a function-local import at each call site.**
    Importing ``tools.schemas`` is also what POPULATES the ``registry`` singleton.
    A reader that touched ``registry.get_all_tool_names()`` without going through
    here first would read an EMPTY registry and answer "this persona has no
    tools" — a silent wrong answer, not an error.

    Deferring is safe because ``discover_plugins()`` is idempotent and every other
    consumer in the tree already calls it defensively (``tools_config.py``,
    ``plugins_cmd.py``, ``cli.py``, the gateway).

    **What it is FOR since R135.4 (ruled 2026-09-04).** It is the CAPABILITY
    door and only that: "can this tool actually run in this process" has no
    static substitute, because a handler is a live callable and 11 of the 38
    registrar modules fail to import under some environments and are logged and
    skipped. The NAME questions — which toolset is this tool in, what tools does
    this toolset hold — left this accessor for the committed manifest, which is
    where the 3.1 s is saved. Nothing that decides runnability may read that
    manifest, and nothing that only needs a name should come back here.
    """

    from tools.schemas import get_toolset_for_tool as _lookup

    return _lookup


def plugin_tools() -> dict[str, str]:
    """``{tool: its toolset}`` of everything registered here and of the plugins this process held back: the half of a
    NAME question the builtin manifest does not answer.

    Plugin discovery runs EXPLICITLY (ruled 2026-09-04, R135.4): a reader that skipped it would silently drop every
    plugin tool. Idempotent, and it imports no registrar module under ``tools/``.
    """

    from agent_runtime.chat_tools.plugin_uses import held_tools, record_unloaded_platforms
    from hermes_cli.plugins import discover_plugins

    discover_plugins()
    record_unloaded_platforms()
    return {**held_tools(), **{entry.name: entry.toolset for entry in registry.get_all_entries()}}


def get_toolset_for_tool(name: str) -> str | None:
    """The toolset a tool belongs to — a NAME question, answered off the manifest.

    Since R135.4 the answer is ``manifest ∪ plugin_tools()``: the committed artifact answers every BUILTIN
    without importing a single registrar module, and only a name the manifest
    does not carry — a plugin or MCP tool — is looked up there.

    It does NOT decide runnability. A manifest hit means "this name is a builtin
    registered into that toolset in this tree", which stays true of a module
    whose import fails; asking whether the handler can be looked up is
    :func:`ensure_tool_registry_populated`'s question and must go there.
    """

    toolset = builtin_toolset_for_tool(name)
    if toolset is not None:
        return toolset
    return plugin_tools().get(name)

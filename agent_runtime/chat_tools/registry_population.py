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
    --version`, the launcher's health-probe child, and the serve child — which
    then pays the same tool warmup AGAIN, deliberately, on a background thread
    after ``ready`` (``serve.py``'s ``_prewarm_provider_runtime``), which is where
    the cost is supposed to live.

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


def ensure_plugin_tools_registered() -> None:
    """Run plugin discovery EXPLICITLY, because nothing on this path will now.

    Plugin tools register into the SAME ``tools.registry`` singleton as the
    builtins, and until R135.4 they were present in ``get_all_tool_names()``
    only as a SIDE EFFECT of importing ``tools.schemas``. The manifest is
    builtin-only, so a reader that stops importing ``tools.schemas`` and does
    nothing else would silently drop every plugin tool from a persona's visible
    set — the same class of wrong-and-quiet answer that
    :func:`ensure_tool_registry_populated` exists to prevent.

    Ruled 2026-09-04: plugin discovery becomes a thing this reader DOES rather
    than a thing it inherits. Cheap and idempotent by contract —
    ``discover_plugins()`` without ``force`` re-uses the loaded manager — and it
    imports ``hermes_cli.plugins`` only, never ``tools.schemas``, so no registrar
    module under ``tools/`` is imported by coming through here.
    """

    from hermes_cli.plugins import discover_plugins

    discover_plugins()


def get_toolset_for_tool(name: str) -> str | None:
    """The toolset a tool belongs to — a NAME question, answered off the manifest.

    Since R135.4 the answer is ``manifest ∪ (registry after an explicit
    ``discover_plugins()``)``: the committed artifact answers every BUILTIN
    without importing a single registrar module, and only a name the manifest
    does not carry — a plugin or MCP tool — reaches the live registry.

    It does NOT decide runnability. A manifest hit means "this name is a builtin
    registered into that toolset in this tree", which stays true of a module
    whose import fails; asking whether the handler can be looked up is
    :func:`ensure_tool_registry_populated`'s question and must go there.
    """

    toolset = builtin_toolset_for_tool(name)
    if toolset is not None:
        return toolset
    ensure_plugin_tools_registered()
    return registry.get_toolset_for_tool(name)

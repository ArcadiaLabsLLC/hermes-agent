"""The fork's own self-registering tool modules, loaded by the harness plugin.

Since v0.23.6 upstream's ``tools.registry.discover_builtin_tools`` imports a fixed
``_TOOL_MODULES`` list (upstream 3bb8a40b45) instead of scanning ``tools/``, so a
fork module under ``tools/`` that registers at import is no longer loaded by it.
The plugin imports them instead (``plugins/eternia-harness`` ``register``), which
keeps ``tools/registry.py`` free of a fork edit. ``tools.schemas`` runs plugin
discovery right after builtin discovery, so the tools are in the registry before
the first tool list is built.

``tests/agent_runtime/test_fork_tool_modules.py`` holds this list equal to what
upstream's own ``scripts/check_tool_discovery.py`` reports as unlisted.
"""

from __future__ import annotations

import importlib
import logging

__layer__ = "wiring"

logger = logging.getLogger(__name__)

FORK_TOOL_MODULES: tuple[str, ...] = (
    "tools.agent_chat_tool",
    "tools.course_tool",
)


def import_fork_tool_modules() -> list[str]:
    """Import every fork tool module this install runs; one that fails is logged and skipped, as upstream does."""
    from agent_runtime.install_roots import runs_here

    imported: list[str] = []
    for name in filter(runs_here, FORK_TOOL_MODULES):
        try:
            importlib.import_module(name)
            imported.append(name)
        except Exception as exc:  # the same skip-and-log rule as discover_builtin_tools
            logger.warning("Could not import fork tool module %s: %s", name, exc)
    return imported

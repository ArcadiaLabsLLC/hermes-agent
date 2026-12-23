"""Eternia Lens, registered as a Hermes plugin (manual ``docs/agent-runtime-harness/lens.md``).

The plugin is the packaging switch: a bundle ships Lens by listing this directory.
Lens's method lane (``runtime.lens.*``) registers through the fork-owned
``agent_runtime/rpc_methods/lens.py`` seam, and its poller runs under ``harness
serve`` (stage L1). On a session it registers the PULL DOOR (manual
``docs/agent-runtime-harness/lens.md#agent-tools``): the persona tools, in the opt-in ``lens``
toolset — a persona reaches them only when its profile declares ``lens``.
"""

from __future__ import annotations

__layer__ = "wiring"


def register(ctx) -> None:
    """The pull-door tools, in the opt-in ``lens`` toolset (never ``harness_core``)."""

    from agent_runtime.plugin_doors.lens import (
        LENS_PROPOSE_REPAIR_SCHEMA, LENS_PROPOSE_SCHEMA, LENS_READ_SCHEMA, LENS_TOOLSET, handle_lens_propose,
        handle_lens_propose_repair, handle_lens_read,
    )

    ctx.register_tool("lens_read", toolset=LENS_TOOLSET, schema=LENS_READ_SCHEMA, handler=handle_lens_read)
    ctx.register_tool("lens_propose", toolset=LENS_TOOLSET, schema=LENS_PROPOSE_SCHEMA, handler=handle_lens_propose)
    ctx.register_tool("lens_propose_repair", toolset=LENS_TOOLSET, schema=LENS_PROPOSE_REPAIR_SCHEMA,
                      handler=handle_lens_propose_repair)

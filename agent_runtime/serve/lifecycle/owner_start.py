"""What the chat owner's start does twice or for nothing, taken out from the eternia-harness plugin's registration.

A start loads every profile's plugins in turn, so what one profile costs is paid once for each agent. Nothing an agent
needs before its first turn is put off or skipped here: its secrets, hooks and policy are in place as before.
"""

from __future__ import annotations

import functools
import sys

__layer__ = "lanes"
__all__ = ["quicken_owner_start"]


def quicken_owner_start() -> None:
    """Called at each profile's registration; each half takes hold once a process."""
    from hermes_cli import plugins_manifest

    # Upstream parses all its manifests a second time for their version alone, again for each profile. Kept by the
    # text, so a changed file is read anew.
    if not hasattr(plugins_manifest.declared_version, "cache_info"):
        plugins_manifest.declared_version = functools.lru_cache(maxsize=256)(plugins_manifest.declared_version)
    # Only a gateway has the module; the first profile registers before it does, the agents' own after.
    if platforms := sys.modules.get("gateway.run_platform_reconcile"):
        _leave_messaging_platforms_unread(platforms.GatewayPlatformReconcileMixin)


def _leave_messaging_platforms_unread(gateway) -> None:
    """A sessions-only owner connects no messaging platform and refuses to reconcile one, yet its watcher's start loads
    every platform plugin on the loop that should be answering Eternia by then. A full gateway's starts as before."""
    from gateway.run_sessions_only import runner_sessions_only

    start = getattr(gateway, "_start_primary_platform_watch", None)
    if start is None or hasattr(start, "__wrapped__"):
        return

    @functools.wraps(start)
    async def unless_sessions_only(self) -> None:
        # MUTATION: drop the check and a full gateway in test_owner_start starts no platform watch.
        if not runner_sessions_only(self):
            await start(self)

    gateway._start_primary_platform_watch = unless_sessions_only

"""A chat owner takes chats first and looks for its agents' tool servers beside that.

Upstream's gateway asks every profile's servers in turn before it starts, a minute for one that never answers: a
messaging bot has nobody waiting. An owner of chats has, and each turn looks after its own servers
(``agent_runtime.mcp``). The search begins once the chats are open (``chats_first``). Upstream's two functions are wrapped where its bootstrap reads them.
"""

from __future__ import annotations

import asyncio
import functools
from pathlib import Path

from agent_runtime.serve.lifecycle.chats_first import CHATS

__layer__ = "lanes"
__all__ = ["take_chats_before_tool_servers"]


def take_chats_before_tool_servers(gateway) -> None:
    """*gateway* is ``gateway.run``. A full gateway's start and stop stay as they are."""
    from gateway.run_sessions_only import sessions_only_active

    from agent_runtime.mcp import START_SEARCHES

    search, close = gateway._discover_gateway_mcp_tools, gateway._shutdown_mcp_servers_nonblocking
    if hasattr(search, "__wrapped__"):
        return

    @functools.wraps(search)
    async def beside_the_start(config) -> None:
        # MUTATION: drop the check and test_a_full_gateway_looks_for_its_tool_servers_first reddens.
        if not sessions_only_active():
            return await search(config)
        START_SEARCHES.begin(_a_look_for_each_profile(gateway, config), when=CHATS.when_open)

    @functools.wraps(close)
    async def after_the_search(*args, **kwargs) -> bool:
        START_SEARCHES.stop()
        closed = await close(*args, **kwargs)
        # A search between two steps while the servers were closed may have begun one more.
        # MUTATION: leave this out and test_a_stop_during_the_search_leaves_no_tool_server finds it.
        if not await asyncio.to_thread(START_SEARCHES.ended, 0.0):
            await asyncio.to_thread(START_SEARCHES.ended, 1.0)
            closed = await close(*args, **kwargs)
        return closed

    gateway._discover_gateway_mcp_tools, gateway._shutdown_mcp_servers_nonblocking = beside_the_start, after_the_search


def _a_look_for_each_profile(gateway, config) -> dict:
    """Upstream's search as it runs it, one call a profile, under the key a turn finds it by."""
    from hermes_constants import hermes_home_key

    def look(home: Path | None) -> None:
        from tools.mcp.auth import suppress_interactive_oauth  # at the look: the chats open before they are loaded
        from tools.mcp.manager import discover_mcp_tools

        with suppress_interactive_oauth():
            if home is None:
                discover_mcp_tools()
                return
            with gateway._profile_runtime_scope(home):
                discover_mcp_tools()

    if not getattr(config, "multiplex_profiles", False):
        return {hermes_home_key(): functools.partial(look, None)}
    return {hermes_home_key(home): functools.partial(look, Path(home))
            for _name, home in gateway._multiplex_profile_homes(config)}

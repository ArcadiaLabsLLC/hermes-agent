"""The MCP client's warm-transport reads: its server cache and lock, cache keys, session wait and tool re-registration (``tools.mcp.*``), read by the MCP admission. A missing seam raises at the call the caller already guards (fail closed).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-MCP-CLIENT-PUBLISHES-ITS-SERVER-CACHE-AND-RE-REGISTRATION``
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar

__layer__ = "models"
__all__ = [
    "mcp_key_name",
    "mcp_register_server_tools",
    "mcp_resolve_server_key",
    "mcp_sdk_available_flag",
    "mcp_server_map",
    "mcp_tell_starts",
    "mcp_wait_for_session",
]


def mcp_sdk_available_flag() -> bool:
    """``tools.mcp.connection._MCP_AVAILABLE`` — is the optional ``mcp`` client importable.
    Held widening row: publish ``mcp_sdk_available()``."""
    from tools.mcp.connection import _MCP_AVAILABLE

    return bool(_MCP_AVAILABLE)


def mcp_server_map() -> tuple[dict, object]:
    """``tools.mcp.models.get_runtime_store()`` ``.servers`` and ``.lock`` — the process's
    server cache and the lock it is read under, as a PAIR: they are only ever read together.
    Held widening rows: publish ``current_servers()``."""
    from tools.mcp.models import get_runtime_store

    store = get_runtime_store()
    return store.servers, store.lock


def mcp_tell_starts(heard: Callable[[str], None]) -> None:
    """``heard(name)`` as a server's process has started, or as a network server's first connection begins, in the
    profile it is for. A program is checked before it is run, so its task starts earlier. Once a process."""
    from tools.mcp import connection

    begin = connection.MCPServerTask.start
    if hasattr(begin, "__wrapped__"):
        return
    whose: ContextVar[str | None] = ContextVar("mcp_server_starting", default=None)

    def telling(open_program):
        @functools.wraps(open_program)
        @asynccontextmanager
        async def program(*args, **kwargs):
            async with open_program(*args, **kwargs) as streams:
                if (name := whose.get()) is not None:
                    heard(name)
                yield streams

        program.tells_starts = True
        return program

    @functools.wraps(begin)
    async def told(self, config):
        if "url" in config:
            heard(self.name)
        elif not hasattr(connection.stdio_client, "tells_starts"):  # it is there once the SDK is loaded
            connection.stdio_client = telling(connection.stdio_client)
        token = whose.set(self.name)  # the task it makes copies this
        try:
            return await begin(self, config)
        finally:
            whose.reset(token)

    connection.MCPServerTask.start = told


def mcp_key_name(key: object) -> str:
    """``tools.mcp.models._key_name`` — a cache key's server name. Held
    widening row: publish ``key_name``."""
    from tools.mcp.models import _key_name

    return _key_name(key)


def mcp_resolve_server_key(name: str) -> object:
    """``tools.mcp.models._resolve_server_key`` — the current profile's cache
    key for a server name. Held widening row: publish ``resolve_server_key``."""
    from tools.mcp.models import _resolve_server_key

    return _resolve_server_key(name)


def mcp_wait_for_session(server: object, timeout: float) -> object:
    """``tools.mcp.runtime._wait_for_server_session_ready`` — wait a bounded
    moment for a nudged server's session. Held widening row: publish
    ``wait_for_server_session_ready``."""
    from tools.mcp.runtime import _wait_for_server_session_ready

    return _wait_for_server_session_ready(server, timeout=timeout)


def mcp_register_server_tools(name: str, server: object, config: dict) -> object:
    """``tools.mcp.handlers._register_server_tools`` — re-register a
    connected server's tools under a run's filter (the ``tools/list_changed``
    nuke-and-repave). Held widening row: publish ``register_server_tools``."""
    from tools.mcp.handlers import _register_server_tools

    return _register_server_tools(name, server, config)

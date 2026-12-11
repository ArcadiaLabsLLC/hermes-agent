"""The MCP client's warm-transport reads: its server cache and lock, cache keys, session wait and tool re-registration (``tools.mcp.*``), read by the MCP admission. A missing seam raises at the call the caller already guards (fail closed).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-MCP-CLIENT-PUBLISHES-ITS-SERVER-CACHE-AND-RE-REGISTRATION``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "mcp_key_name",
    "mcp_register_server_tools",
    "mcp_resolve_server_key",
    "mcp_sdk_available_flag",
    "mcp_server_map",
    "mcp_wait_for_session",
]


def mcp_sdk_available_flag() -> bool:
    """``tools.mcp.client._MCP_AVAILABLE`` — is the optional ``mcp`` client importable.
    Held widening row: publish ``mcp_sdk_available()``."""
    from tools.mcp.client import _MCP_AVAILABLE

    return bool(_MCP_AVAILABLE)


def mcp_server_map() -> tuple[dict, object]:
    """``tools.mcp.client._servers`` and ``._lock`` — the process's server cache and
    the lock it is read under, as a PAIR: they are only ever read together. Held
    widening rows: publish ``current_servers()``."""
    from tools.mcp.client import _lock, _servers

    return _servers, _lock


def mcp_key_name(key: object) -> str:
    """``tools.mcp.scope._key_name`` — a cache key's server name. Held
    widening row: publish ``key_name``."""
    from tools.mcp.scope import _key_name

    return _key_name(key)


def mcp_resolve_server_key(name: str) -> object:
    """``tools.mcp.scope._resolve_server_key`` — the current profile's cache
    key for a server name. Held widening row: publish ``resolve_server_key``."""
    from tools.mcp.scope import _resolve_server_key

    return _resolve_server_key(name)


def mcp_wait_for_session(server: object, timeout: float) -> object:
    """``tools.mcp.loop._wait_for_server_session_ready`` — wait a bounded
    moment for a nudged server's session. Held widening row: publish
    ``wait_for_server_session_ready``."""
    from tools.mcp.loop import _wait_for_server_session_ready

    return _wait_for_server_session_ready(server, timeout=timeout)


def mcp_register_server_tools(name: str, server: object, config: dict) -> object:
    """``tools.mcp.registration._register_server_tools`` — re-register a
    connected server's tools under a run's filter (the ``tools/list_changed``
    nuke-and-repave). Held widening row: publish ``register_server_tools``."""
    from tools.mcp.registration import _register_server_tools

    return _register_server_tools(name, server, config)

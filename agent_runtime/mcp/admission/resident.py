"""The resident registry scope: an admitted server's registered tools, kept between runs.

A scope lives as long as its transport session and its admitted config; isolation between
personas is :func:`agent_runtime.mcp.admission.resolve.scope_toolsets_to_admission`, not a
teardown. A run's release keeps the scope unless it no longer stands.

Every read and write of :data:`RESIDENT_SCOPES` happens under the admission mutex
(``registration._ADMISSION_LOCK``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from agent_runtime.mcp.vocabulary import MCP_TOOLSET_PREFIX, logger

__layer__ = "stores"

@dataclass(slots=True)
class ResidentScope:
    """One admitted server's registered tools, kept between runs."""

    home_key: str
    server: str
    #: Digest of the admitted server config, ``tools`` filter included: a narrower admission
    #: of the same server must not inherit a wider registered surface.
    filter_revision: str
    tool_names: frozenset[str]
    #: The live session object the tools were registered off (compared by identity; ``None``
    #: when no transport holds the server, e.g. a caller-supplied registrar). A reconnect, a
    #: park or a disconnect replaces it, and the registered handlers may point at a dead one.
    session: Any = None
    #: The tool names the server task has listed. Upstream's ``list_changed`` refresh updates
    #: the list without reconnecting; the resident names are then stale.
    listed_names: tuple[str, ...] = ()


def _home_key() -> str:
    from hermes_constants import hermes_home_key

    return hermes_home_key()


def config_revision(config: Mapping[str, Any] | None) -> str:
    """Stable digest of one admitted server config (secrets never leave it: digest only)."""

    raw = json.dumps(dict(config or {}), sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _registry():
    from tools.registry import registry

    return registry


def registered_tool_names(server: str) -> frozenset[str]:
    """The tools of ``mcp-<server>`` the registry holds now, from the current scope."""

    try:
        return frozenset(_registry().get_tool_names_for_toolset(f"{MCP_TOOLSET_PREFIX}{server}") or ())
    except Exception:  # pragma: no cover - registry is always importable in-process
        logger.debug("MCP admission could not read %r's registered tools", server, exc_info=True)
        return frozenset()


def _live_identity(server: str) -> tuple[Any, tuple[str, ...]]:
    """``(session, listed tool names)`` of the server's live transport, ``(None, ())`` if none."""

    from agent_runtime.mcp.admission.transport import _current_mcp_servers

    try:
        task = _current_mcp_servers().get(server)
    except Exception:  # pragma: no cover - MCP SDK absent: no transport holds anything
        return None, ()
    if task is None:
        return None, ()
    listed = tuple(str(getattr(tool, "name", "")) for tool in (getattr(task, "_tools", None) or ()))
    return getattr(task, "session", None), listed


def _invalid_reason(scope: ResidentScope, config: Mapping[str, Any] | None) -> str | None:
    """Why ``scope`` no longer stands for ``config``'s admission; ``None`` when it does."""

    if config is not None and scope.filter_revision != config_revision(config):
        return "admission content changed"
    session, listed = _live_identity(scope.server)
    if session is not scope.session:
        return "transport session replaced or gone"
    if listed != scope.listed_names:
        return "server re-listed its tools"
    names = registered_tool_names(scope.server)
    if names != scope.tool_names:
        return "registered tools changed"
    return None


class ResidentScopes:
    """The resident scopes of this process, keyed ``(hermes_home_key(), server)``.

    Keyed by home because MCP tools may live in a profile overlay of the registry and two
    profiles may declare the same server name.
    """

    __slots__ = ("_scopes",)

    def __init__(self) -> None:
        self._scopes: dict[tuple[str, str], ResidentScope] = {}

    def partition(
        self,
        servers: Mapping[str, Mapping[str, Any]],
    ) -> tuple[dict[str, ResidentScope], dict[str, Mapping[str, Any]]]:
        """Split an admitted set into ``(reused, to_register)``.

        A server with a stale resident scope has that scope's tools deregistered here, before
        the registrar runs: upstream's ``_register_server_tools`` registers on top of what is
        there, so a narrower filter would otherwise keep the wider surface.
        """

        reused: dict[str, ResidentScope] = {}
        fresh: dict[str, Mapping[str, Any]] = {}
        home = _home_key()
        for name, config in servers.items():
            scope = self._scopes.get((home, name))
            reason = None if scope is None else _invalid_reason(scope, config)
            if scope is not None and reason is None:
                reused[name] = scope
                continue
            if scope is not None:
                logger.info("MCP admission re-registers %r: %s", name, reason)
                self._scopes.pop((home, name), None)
                deregister_server_tools(name)
            fresh[name] = config
        return reused, fresh

    def record(self, server: str, config: Mapping[str, Any] | None) -> None:
        """Remember the scope this admission registered; an empty one is not remembered."""

        names = registered_tool_names(server)
        key = (_home_key(), server)
        if not names:
            self._scopes.pop(key, None)
            return
        session, listed = _live_identity(server)
        self._scopes[key] = ResidentScope(
            home_key=key[0],
            server=server,
            filter_revision=config_revision(config),
            tool_names=names,
            session=session,
            listed_names=listed,
        )

    def release_slots(self, servers: Iterable[str]) -> list[str]:
        """Drop the resident scopes of ``servers`` in the current home that no longer stand.

        A scope that no longer stands (its session went away or was replaced during the run, a
        tool was deregistered by a failed meter) is removed here rather than kept: its handlers
        may point at a dead session, and the next admission re-registers it whole. Returns the
        tool names removed that way; raises on a registry fault (the caller types it).
        """

        home = _home_key()
        removed: list[str] = []
        for name in servers:
            scope = self._scopes.get((home, name))
            if scope is None:
                continue
            reason = _invalid_reason(scope, None)
            if reason is None:
                continue
            logger.info("MCP admission drops %r's resident scope at release: %s", name, reason)
            self._scopes.pop((home, name), None)
            removed.extend(deregister_server_tools(name))
        return removed

    def server_names(self) -> tuple[str, ...]:
        """Servers holding a resident scope in the current home."""

        home = _home_key()
        return tuple(sorted(server for key_home, server in self._scopes if key_home == home))

    def forget(self, servers: Iterable[str]) -> None:
        """Drop the scopes of ``servers`` in the current home (their tools are going)."""

        home = _home_key()
        for name in servers:
            self._scopes.pop((home, name), None)


#: One per process: it remembers what upstream's process-wide ``tools.registry`` holds, keyed
#: by home, and is read and written only under registration's admission mutex.
RESIDENT_SCOPES = ResidentScopes()


def deregister_server_tools(server: str, registry: Any = None) -> list[str]:
    """Deregister every tool of ``mcp-<server>`` visible from the current scope; raises on a
    registry fault (the callers type it)."""

    registry = registry if registry is not None else _registry()
    removed: list[str] = []
    for tool_name in list(registry.get_tool_names_for_toolset(f"{MCP_TOOLSET_PREFIX}{server}") or []):
        registry.deregister(tool_name)
        removed.append(tool_name)
    return removed

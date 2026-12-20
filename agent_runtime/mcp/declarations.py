"""The MCP servers a persona declares: its required list and the servers its bound profile's config names.

MCP's own reading of a persona's declarations (moved from ``agents.profiles.mcp_declarations``, lane
w1220k-hmdevices): admission, the lane accounting and agents' readiness all read them here.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.mcp.vocabulary import logger

__layer__ = "stores"

__all__ = [
    "configured_mcp_server_names",
    "configured_mcp_servers",
    "declared_mcp_server_names",
    "effective_required_mcp_servers",
    "persona_mcp_servers",
]

#: The three accepted spellings of a config's MCP server map, merged in this order.
_MCP_SERVER_KEY_PATHS = (("mcp", "servers"), ("mcp_servers",), ("mcpServers",))


def _config_node(raw: dict[str, Any], key_path: tuple[str, ...]) -> Any:
    node: Any = raw
    for key in key_path:
        node = node.get(key) if isinstance(node, dict) else None
    return node


def configured_mcp_servers(raw: dict[str, Any]) -> dict[str, Any]:
    """Merged ``mcp_servers`` map across the three accepted config spellings."""

    merged: dict[str, Any] = {}
    for key_path in _MCP_SERVER_KEY_PATHS:
        node = _config_node(raw, key_path)
        if isinstance(node, dict):
            merged.update((str(name), cfg) for name, cfg in node.items())
    return merged


def configured_mcp_server_names(raw: dict[str, Any]) -> set[str]:
    return set(configured_mcp_servers(raw))


def declared_mcp_server_names(persona) -> list[str]:
    """Every MCP server this persona DECLARES — required plus profile-configured.

    ``required_mcp_servers`` is the persona's explicit dependency; the profile's
    ``mcp_servers`` config block is the surface it would actually be handed on a
    lane that runs discovery. Both are declarations, and a lane that registers
    neither drops both, so the capability accounting in ``mcp_lane`` reads the
    union.

    A persona with no bound profile contributes only its ``required_mcp_servers``:
    it inherits whatever profile the process happens to be running under, and
    attributing the ambient operator config to it would make this probe answer
    differently depending on ``HERMES_HOME`` — the exact class of lie this
    module exists to retire.

    The profile's servers are MCP admission's own read (``mcp.persona_mcp_servers``):
    the binding is path arithmetic and the config read an mtime-cached parse. Never raises — a declaration probe must not be able to break a
    visibility resolve.
    """

    names = set(effective_required_mcp_servers(persona))
    names.update(persona_mcp_servers(persona))
    return sorted(names)


def effective_required_mcp_servers(persona) -> list[str]:
    """Return only servers declared by the persona/profile authority.

    S64 retired the role/work-description policy that once widened this set;
    S66 removed the ``task`` / ``stage`` parameters that were kept "for caller
    compatibility" behind it. Nothing passed them and nothing read them, so the
    signature now states the rule the body already enforced: **only a
    declaration can create an MCP requirement.**
    """

    return list(getattr(persona, "required_mcp_servers", []) or [])


def persona_mcp_servers(persona) -> dict[str, Any]:
    """The persona profile's own ``mcp_servers`` map (never the ambient one); empty for an unbound persona
    or an unreadable config. The one read of a persona's configured servers: admission spawns from it and
    :func:`declared_mcp_server_names` reads its keys."""

    from agent_runtime.vocabulary import cached_yaml_file
    from agent_runtime.install_roots import resolve_persona_profile

    try:
        binding = resolve_persona_profile(persona)
        if binding.profile_home is None:
            return {}
        raw = cached_yaml_file(binding.profile_home / "config.yaml", default={}) or {}
        return dict(configured_mcp_servers(raw))
    except Exception:  # pragma: no cover - defensive; a config fault must not open the gate
        logger.debug("MCP admission could not read the persona profile config", exc_info=True)
        return {}

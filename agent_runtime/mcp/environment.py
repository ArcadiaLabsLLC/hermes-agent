"""Downstream MCP machine-root and transient environment overlays, and the distribution switches that say whether
this Hermes runs the MCP client at all and may start stdio servers."""
import logging
import os
import re
from typing import Dict

__layer__ = "policy"

logger = logging.getLogger("tools.mcp.client")
ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MCP_ENV_OVERRIDE_PREFIX = "HERMES_MCP_ENV_"


def mcp_client_enabled() -> bool:
    """Config ``mcp.client`` (default on): does this Hermes run the MCP client at all — discover,
    connect to, authorise and run the configured ``mcp_servers``? A distribution that connects to
    no MCP server (one that does not package the client runtime) turns it off. Callers on a kept
    path ask this BEFORE importing the client runtime (``tools.mcp.connection`` / ``manager`` /
    ``runtime``). The per-turn tool snapshot (``agent.tool_snapshot``) is not the client and is
    unaffected. An unreadable config keeps today's behaviour (on)."""
    return _switch("mcp", "client")


def mcp_stdio_servers_allowed() -> bool:
    """Config ``mcp.stdio_servers`` (default on): may this Hermes start stdio MCP servers (local
    processes)? A distribution that starts none (an embedded desktop host) turns it off; HTTP
    servers are unaffected. An unreadable config keeps today's behaviour (on)."""
    return _switch("mcp", "stdio_servers")


def _switch(*keys: str) -> bool:
    """A distribution switch read off upstream's cached merged config, the bundled install's held
    switches included (``load_config_readonly`` applies them): absent or unreadable is on. Read here,
    not through ``hermes_cli.fork_install.config_switch``, so the L2 mcp feature takes no upward edge
    to install-and-update (L5); row RT-PKG-THE-DISTRIBUTION-SWITCH-READER-SITS-BELOW-THE-FEATURES-THAT-READ-IT
    moves that reader down for every feature."""
    try:
        from hermes_cli.config import cfg_get, load_config_readonly
        from utils import is_truthy_value

        return is_truthy_value(cfg_get(load_config_readonly(), *keys, default=True), default=True)
    except Exception:  # health: allow BLE001 -- a switch never raises; an unreadable config is on
        logger.debug("mcp switch %s: config unreadable; on", ".".join(keys), exc_info=True)
        return True


def mcp_server_allowed_here(cfg: dict) -> bool:
    """The fork's half of upstream's ``mcp_server_enabled``: every server is off while
    :func:`mcp_client_enabled` says no, and a stdio server (no ``url``) is off while
    :func:`mcp_stdio_servers_allowed` says no. One gate, so a server is never on for one surface
    (discovery, the toolset resolver, the profile editor, list/status) and off for another."""
    if not mcp_client_enabled():
        return False
    return "url" in cfg or mcp_stdio_servers_allowed()


def last_good_credential_sources(names):
    """Add the active in-memory snapshot's refs to the upstream credential policy."""
    from agent_runtime.upstream_doors import config_last_expanded, secret_profile_alias_target, secret_profile_name
    from hermes_cli.config import get_config_path
    from hermes_constants import get_hermes_home

    # The upstream policy just loaded the effective profile. Writers publish its
    # expanded data and reference paths together under the same lock.
    snapshot = config_last_expanded(get_config_path())
    refs = getattr(snapshot, "credential_source_refs", ())
    if not refs:
        return frozenset()
    profile = secret_profile_name(get_hermes_home())
    return frozenset(name for name in names if name in refs or secret_profile_alias_target(name, profile) in refs)


def _normalize_mcp_env_server_name(name: str) -> str:
    """Normalize a server name into an env-var-safe uppercase token.

    Non-alphanumeric runs collapse to single underscores so the
    ``HERMES_MCP_ENV_<NAME>_<KEY>`` shape is unambiguous shell syntax.
    Returns an empty string for empty/None input.
    """
    return re.sub(r"[^A-Za-z0-9]+", "_", str(name or "")).upper().strip("_")


def get_process_mcp_env_overrides(server_name: str) -> dict:
    """Extract ``HERMES_MCP_ENV_<SERVER>_<KEY>=VALUE`` entries for one server.

    Returns a mapping of child env names (the part after the prefix) to
    their string values. Names that fail ``ENV_VAR_NAME_RE`` are skipped
    with a WARNING log. The warning intentionally logs only the full
    process-env key name (which the user typed) and never the value.
    """
    normalized = _normalize_mcp_env_server_name(server_name)
    if not normalized:
        return {}
    prefix = f"{_MCP_ENV_OVERRIDE_PREFIX}{normalized}_"
    overrides: dict = {}
    for key, value in os.environ.items():
        if not key.startswith(prefix):
            continue
        child_key = key[len(prefix):]
        if not ENV_VAR_NAME_RE.match(child_key):
            logger.warning(
                "Ignoring MCP env override with invalid child name for "
                "server %r (process env key %r)",
                server_name,
                key,
            )
            continue
        overrides[child_key] = value
    return overrides


def resolve_machine_root_tokens(servers: dict[str, dict]) -> dict[str, dict]:
    """Apply the machine-root / platform-gate chokepoint to an mcp_servers map.

    Fails OPEN on import error only (a checkout without ``agent_runtime``
    behaves exactly as before); it never invents a path. Resolution itself
    fails LOUD — unresolvable servers are dropped and logged with a typed code.
    """
    try:
        from agent_runtime.install_roots import resolve_mcp_servers
    except Exception:  # pragma: no cover — agent_runtime is optional at this layer
        return servers
    return resolve_mcp_servers(servers)

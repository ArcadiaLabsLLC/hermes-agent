"""Subagents: the live registry, its transport match, the TUI server's steer authority and compute host, and the delegation knobs and managed keys the Agent Console shows.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-SUBAGENTS-PUBLISH-THEIR-REGISTRY-AND-DELEGATION-SETTINGS``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "delegation_knobs",
    "delegation_managed_keys",
    "subagent_compute_supervisor",
    "subagent_registry",
    "subagent_session_authority",
    "subagent_transport_matches",
    "subagent_uses_compute",
    "subagent_visible_records",
]


def subagent_registry():
    from agent.subagents.registry import _active_subagents, _active_subagents_lock

    return _active_subagents, _active_subagents_lock


def subagent_transport_matches(record, transport):
    from agent.subagents.registry import _subagent_transport_matches

    return _subagent_transport_matches(record, transport)


def subagent_session_authority(session_id):
    from tui_gateway.server import _current_session_steer_authority

    return _current_session_steer_authority(session_id)


def subagent_visible_records(session_id, transport, session):
    from tui_gateway.methods_subagents import _visible_subagent_records

    return _visible_subagent_records(session_id, transport, session)


def subagent_uses_compute(session):
    from tui_gateway.server import _session_uses_compute_host

    return _session_uses_compute_host(session)


def subagent_compute_supervisor():
    from tui_gateway import server

    return server.existing_compute_host_supervisor()


def delegation_knobs() -> dict:
    """``delegation.<key>`` -> zero-argument getter of the effective value under the current home."""
    from agent.subagents import spawn as delegate_tool
    from agent.subagents import config as knobs

    return {
        "max_concurrent_children": knobs._get_max_concurrent_children,
        "max_spawn_depth": knobs._get_max_spawn_depth,
        "orchestrator_enabled": knobs._get_orchestrator_enabled,
        "child_timeout_seconds": knobs._get_child_timeout,
        "worktree_isolation": knobs._get_worktree_isolation,
        "independent_completions": knobs._get_independent_completions,
        "oneshot_max_children": knobs._get_oneshot_max_children,
        "inherit_mcp_toolsets": knobs._get_inherit_mcp_toolsets,
        "compression_threshold_tokens": lambda: delegate_tool._child_compression_cap_tokens(
            knobs._load_config().get("compression_threshold_tokens")),
    }


def delegation_managed_keys() -> frozenset:
    """``delegation.<key>`` leaves the administrator's managed scope pins (read-only to a profile)."""
    from hermes_cli.managed_scope import managed_config_keys

    return frozenset(key.split(".", 1)[1] for key in managed_config_keys() if key.startswith("delegation."))

"""Which MCP servers an agent's run may use, their templates and environment.

The door of the fork feature ``mcp``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its modules and inner folder:

- ``admission/``: selective, declared, per-run MCP admission for harness-lane persona runs (its own ``__init__`` is an
  inner sub-facade over its parts: call_budget, outcomes, registration, release, resident, resolve, transport).
- ``environment``: downstream MCP machine-root and transient environment overlays, and the ``mcp.client`` /
  ``mcp.stdio_servers`` distribution switches.
- ``vocabulary``: names every admission word: the denial codes, the mission-chat lane, the ``mcp-`` toolset
  prefix, warm/cold transport, the parked-wake bound, the read-only tool tables, the operating skills and the two
  defaults; the lane and admission both read it.
- ``declarations``: the MCP servers a persona declares: its required list and its bound profile's configured servers.
- ``lane``: entry-point lane identity and typed accounting for MCP a lane never registers.
- ``server_templates``: the canonical MCP server templates, and the readiness scope that validates configured blocks.
- ``guardrail_names``: the filesystem MCP read tools, spelled as the registry spells them, in the guardrail's
  idempotent set.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "ENV_VAR_NAME_RE": "agent_runtime.mcp.environment",
    "get_process_mcp_env_overrides": "agent_runtime.mcp.environment",
    "MCP_TOOLSET_PREFIX": "agent_runtime.mcp.vocabulary",
    "MCP_DENIAL_CODES": "agent_runtime.mcp.vocabulary",
    "machine_root_issue_codes": "agent_runtime.mcp.vocabulary",
    "resolve_machine_root_tokens": "agent_runtime.mcp.environment",
    "add_registry_spelled_filesystem_reads": "agent_runtime.mcp.guardrail_names",
    "admission_enabled": "agent_runtime.mcp.admission.resolve",
    "admission_requirement_failures": "agent_runtime.mcp.admission.resolve",
    "admission_strips": "agent_runtime.mcp.admission.resolve",
    "admit_mcp_servers": "agent_runtime.mcp.admission.registration",
    "admitted_operating_skill_ids": "agent_runtime.mcp.admission.resolve",
    "current_entry_point_lane": "agent_runtime.mcp.lane",
    "HARNESS_LANE": "agent_runtime.mcp.lane",
    "LANE_MISSION_CHAT": "agent_runtime.mcp.vocabulary",
    "last_good_credential_sources": "agent_runtime.mcp.environment",
    "MCP_HERMES_HOME_VALUE": "agent_runtime.mcp.server_templates",
    "mcp_lane_requirement_failures": "agent_runtime.mcp.lane",
    "mcp_client_enabled": "agent_runtime.mcp.environment",
    "mcp_sdk_available": "agent_runtime.mcp.admission.transport",
    "MCP_SDK_UNAVAILABLE": "agent_runtime.mcp.vocabulary",
    "mcp_server_issues": "agent_runtime.mcp.server_templates",
    "mcp_server_allowed_here": "agent_runtime.mcp.environment",
    "mcp_stdio_servers_allowed": "agent_runtime.mcp.environment",
    "mission_chat_mcp_lane_line": "agent_runtime.mcp.lane",
    "configured_mcp_server_names": "agent_runtime.mcp.declarations",
    "configured_mcp_servers": "agent_runtime.mcp.declarations",
    "declared_mcp_server_names": "agent_runtime.mcp.declarations",
    "effective_required_mcp_servers": "agent_runtime.mcp.declarations",
    "persona_mcp_servers": "agent_runtime.mcp.declarations",
    "release_mcp_admission": "agent_runtime.mcp.admission.release",
    "render_mcp_admission_line": "agent_runtime.mcp.admission.outcomes",
    "render_stale_manual_clause": "agent_runtime.mcp.admission.outcomes",
    "resolve_mcp_admission": "agent_runtime.mcp.admission.resolve",
    "run_call_budget_scope": "agent_runtime.mcp.admission.resident",
    "scope_toolsets_to_admission": "agent_runtime.mcp.admission.resolve",
    "TRANSPORT_COLD": "agent_runtime.mcp.vocabulary",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

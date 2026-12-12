"""Which MCP servers an agent's run may use, their templates and environment, and the fork plugins' doors into the runtime.

The door of the fork feature ``mcp``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its modules and inner folder:

- ``admission/``: selective, declared, per-run MCP admission for harness-lane persona runs (its own ``__init__`` is an
  inner sub-facade over its parts: outcomes, registration, resident, resolve, transport, vocabulary).
- ``environment``: downstream MCP machine-root and transient environment overlays.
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
    "_admitted_clause": "agent_runtime.mcp.admission.outcomes",
    "_default_registrar": "agent_runtime.mcp.admission.transport",
    "_ENV_VAR_NAME_RE": "agent_runtime.mcp.environment",
    "_get_process_mcp_env_overrides": "agent_runtime.mcp.environment",
    "_lane_from_argv": "agent_runtime.mcp.lane",
    "_live_mcp_sessions": "agent_runtime.mcp.admission.transport",
    "_MCP_TOOLSET_PREFIX": "agent_runtime.mcp.admission.vocabulary",
    "_normalize_mcp_env_server_name": "agent_runtime.mcp.environment",
    "_resolve_machine_root_tokens": "agent_runtime.mcp.environment",
    "add_registry_spelled_filesystem_reads": "agent_runtime.mcp.guardrail_names",
    "admission": "agent_runtime.mcp.admission",
    "admission_enabled": "agent_runtime.mcp.admission.resolve",
    "admission_requirement_failures": "agent_runtime.mcp.admission.resolve",
    "admission_strips": "agent_runtime.mcp.admission.resolve",
    "admit_mcp_servers": "agent_runtime.mcp.admission.registration",
    "admitted_operating_skill_ids": "agent_runtime.mcp.admission.resolve",
    "BudgetSlot": "agent_runtime.mcp.admission.resident",
    "CANONICAL_LAUNCHER_QA_MCP_SERVER": "agent_runtime.mcp.server_templates",
    "canonical_mcp_server_template": "agent_runtime.mcp.server_templates",
    "canonical_mcp_server_yaml": "agent_runtime.mcp.server_templates",
    "classify_admission_transport": "agent_runtime.mcp.admission.transport",
    "current_entry_point_lane": "agent_runtime.mcp.lane",
    "drop_resident_scopes": "agent_runtime.mcp.admission.registration",
    "ENTRY_POINT_LANE_ENV": "agent_runtime.mcp.lane",
    "environment": "agent_runtime.mcp.environment",
    "HARNESS_LANE": "agent_runtime.mcp.lane",
    "lane": "agent_runtime.mcp.lane",
    "LANE_MISSION_CHAT": "agent_runtime.mcp.admission.vocabulary",
    "lane_registers_mcp": "agent_runtime.mcp.lane",
    "last_good_credential_sources": "agent_runtime.mcp.environment",
    "MCP_ADMISSION_BUDGET_EXHAUSTED": "agent_runtime.mcp.admission.vocabulary",
    "MCP_ADMISSION_DISABLED": "agent_runtime.mcp.admission.vocabulary",
    "MCP_ADMISSION_LANE_BUSY": "agent_runtime.mcp.admission.vocabulary",
    "MCP_ADMISSION_TEARDOWN_FAILED": "agent_runtime.mcp.admission.vocabulary",
    "MCP_ADMISSION_TIMEOUT": "agent_runtime.mcp.admission.vocabulary",
    "MCP_CLIENT_DISABLED": "agent_runtime.mcp.admission.vocabulary",
    "MCP_CONTEXT_LINE_PREFIX": "agent_runtime.mcp.lane",
    "MCP_CONTEXT_LINE_TAIL": "agent_runtime.mcp.lane",
    "MCP_HERMES_HOME_VALUE": "agent_runtime.mcp.server_templates",
    "mcp_lane_requirement_failures": "agent_runtime.mcp.lane",
    "MCP_NOT_REGISTERED_ON_LANE": "agent_runtime.mcp.admission.vocabulary",
    "MCP_OPERATING_SKILL_STALE": "agent_runtime.mcp.admission.vocabulary",
    "MCP_OPERATING_SKILLS": "agent_runtime.mcp.admission.vocabulary",
    "MCP_READ_ONLY_SUBSET_UNKNOWN": "agent_runtime.mcp.admission.vocabulary",
    "MCP_REGISTERING_LANES": "agent_runtime.mcp.lane",
    "mcp_sdk_available": "agent_runtime.mcp.admission.transport",
    "MCP_SDK_UNAVAILABLE": "agent_runtime.mcp.admission.vocabulary",
    "mcp_server_issues": "agent_runtime.mcp.server_templates",
    "MCP_SERVER_NOT_CONFIGURED": "agent_runtime.mcp.admission.vocabulary",
    "mcp_server_template_diffs": "agent_runtime.mcp.server_templates",
    "mcp_server_template_issues": "agent_runtime.mcp.server_templates",
    "mcp_servers_in_issue_scope": "agent_runtime.mcp.server_templates",
    "McpAdmission": "agent_runtime.mcp.admission.outcomes",
    "McpAdmissionDenial": "agent_runtime.mcp.admission.outcomes",
    "McpAdmissionOutcome": "agent_runtime.mcp.admission.outcomes",
    "McpCallBudget": "agent_runtime.mcp.admission.outcomes",
    "McpTeardownOutcome": "agent_runtime.mcp.admission.outcomes",
    "mission_chat_mcp_lane_line": "agent_runtime.mcp.lane",
    "READ_ONLY_EXCLUDED_TOOLS": "agent_runtime.mcp.admission.vocabulary",
    "READ_ONLY_INCLUDED_TOOLS": "agent_runtime.mcp.admission.vocabulary",
    "registration": "agent_runtime.mcp.admission.registration",
    "release_mcp_admission": "agent_runtime.mcp.admission.registration",
    "render_mcp_admission_line": "agent_runtime.mcp.admission.outcomes",
    "render_mcp_lane_line": "agent_runtime.mcp.lane",
    "render_stale_manual_clause": "agent_runtime.mcp.admission.outcomes",
    "resolve_mcp_admission": "agent_runtime.mcp.admission.resolve",
    "run_call_budget_scope": "agent_runtime.mcp.admission.resident",
    "scope_toolsets_to_admission": "agent_runtime.mcp.admission.resolve",
    "teardown_mcp_admission": "agent_runtime.mcp.admission.registration",
    "transport": "agent_runtime.mcp.admission.transport",
    "TRANSPORT_COLD": "agent_runtime.mcp.admission.vocabulary",
    "TRANSPORT_WARM": "agent_runtime.mcp.admission.vocabulary",
    "UNKNOWN_LANE": "agent_runtime.mcp.lane",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

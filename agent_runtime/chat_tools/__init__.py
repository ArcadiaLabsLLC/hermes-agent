"""What an agent's turn may use: its tools and toolsets, what it may run in its terminal, and what needs approval.

The door of the fork feature ``chat-tools``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Which tools ride a turn
- ``chat_lane_scope``: which toolsets a chat turn enables, which tools it blocks, and its MCP admission line.
- ``chat_lane_bundle``: one chat-lane visibility resolve per turn, reused across turns by identity.
- ``chat_lane_toolsets``: the toolset cost policy, which toolsets a conversational lane may ship.
- ``chat_lane_tool_form``: the one owner of a persona chat actor's ``tools``.
- ``chat_lane_defer``: tools a persona never calls ride the bridge listing instead of the turn.
- ``chat_lane_skill_index``: compacts the skills index lent to a worker down to its top-level categories.
- ``tool_visibility``: a persona's tool visibility resolve (options, callable and blocked tools, requirement
  failures), its turn tool context and its permission state.
- ``tool_names``: the tools of a set of toolsets, the tools that cross the mutation boundary, the token estimate.
- ``registry_population``: the tool registry populated on demand, plugin discovery and a tool's toolset.
- ``profile_readiness_memo``: a persona's profile readiness, computed once per 15 s for every reader of a build.
- ``tool_surface``: which schemas ride a turn, and for each that does not, the rule that moved it.
- ``downstream_schema``: the one-line wire descriptions; the full documentation stays in the registry.
- ``harness_toolset``: ``harness_core``, the one toolset an Eternia persona profile declares.
- ``bundled_toolsets``: the bundled edition's toolset refusal, the per-agent opt-in record and the packager's
  check that a bundle profile disables only real toolsets.
- ``toolset_names``: a declaration's toolset names, composites expanded, and every known toolset name.
- ``toolset_manifest``: answers which toolset a builtin tool is in, and which tools a toolset holds, from the
  committed manifest without importing tool code.
- ``toolset_manifest.json``: the generated manifest of every builtin tool name and its toolset
  (``scripts/dump_toolset_manifest.py``).
- ``toolset_scan``: reads ``tools/``' literal registration tables without importing tool code.
- ``toolset_census``: toolsets a loaded plugin registered that no persona's declaration names.
- ``loop_tool_lifecycles``: stand-ins for the loop's desktop tool lifecycles an install does not ship.
- ``generated_tree_teach``: a generated-document path handed to a host file tool is taught, never routed.
- ``registry_probe_accounting``: counts the registry's availability probes and rounds.
- ``tool_defs_observability``: plugin discovery before a tool-definition memo miss, and the ``tool_describe`` injection.
- ``never_defer``: the tools that never defer behind tool search, and the check that each matches a tool.
- ``turn_defer``: a turn's own defer set, read by the tool-search bridge.
- ``tool_describe``: the always-present ``tool_describe`` tool, the in-session describe index, top hits' parameters.
- ``bridge_rebinds``: the fork's rebinds of upstream's tool-search bridge functions.
- ``tool_full_descriptions``: the full descriptions ``tool_describe`` serves for fork tools whose wire text is
  a brief.

The agent's terminal
- ``terminal_policy``: the terminal tool's gate: the envelope decision, the interactive-CLI refusal and the chat's
  container scope.
- ``terminal_envelope/``: the governed lanes' command envelope (command classes, grants, the per-command
  decision, receipts and the run scope).
- ``terminal_envelope_explain``: the operator's read of why a command was allowed or refused.
- ``terminal_block_class``: classifies a terminal refusal into the guidance the model reads.
- ``terminal_timeout``: the Windows timeout result of a terminal command.
- ``terminal_wait_ceiling``: the longest ``process wait`` a lane may block for (the mission-chat floor).
- ``terminal_pinned_hermes``: puts the serving install's ``hermes`` first on an agent terminal's PATH.
- ``bash_resolution_memo``: remembers the resolved bash so a command does not probe for it again.
- ``flutter_build_guard``: refuses an agent's ``flutter build`` that would collide with the operator's running
  Eternia build.
- ``foreground_watch``: the read-only registry of the terminal tool's running foreground commands.

Tool permissions and approvals
- ``call_authorization``: who may call what: the front-door authorization arms for the method lane (the
  connection's caller, the method allowlists, ``authorize_call`` and the service backstop).
- ``tool_blocks``: a run's blocked tools, bound per session and enforced at construction, on the wire and at the call.
- ``tool_permissions``: a chat's permission mode, the tools each mode blocks, and the per-chat store.
- ``coordinator_permissions``: a coordinator persona's self-declared budget, advisory and never authorization.
- ``permission_operations``: an operator's permission verbs: the tool-diff preview and setting a chat's mode.
- ``approval_surface_policy``: the task-scoped approval policy of an interactive surface (Mission Chat's root).
- ``approval_read_only_code``: inline ``python -c`` / ``powershell -Command`` code that only reads or waits.
- ``self_repo_guard_vars``: ``$VAR`` targets of ``cd`` / ``-C`` / ``--work-tree`` for the self-repo guard.

Eternia's app functions as tools
- ``app_functions/``: Eternia's app functions offered to agents as tools (the catalog listed over the serve
  connection, one tool per entry), what an answer means to the model, and who is calling (the invocation placement).

The file and MCP tools' helpers
- ``path_identity``: whether two path spellings (Windows, MSYS, WSL, POSIX) name the same file.
- ``file_version_clocks``: decides whether a file read is still current by comparing each stat clock with
  itself, so Windows ``ctime`` quirks do not break the check.
- ``long_tool_calls``: moves a serve turn's tool call to the background past its threshold, and its rows.
- ``fork_completion_events``: the fork's background-completion events, formatted and settled in one table.
- ``mcp_job_wake``: an MCP server's finished job wakes the turn that started it, and its running rows.
- ``mcp_progress_relay``: an MCP call's progress notifications, joined to the thread that dispatched it.

The surface is exported lazily (PEP 562): upstream's ``terminal_backends`` and ``tools`` modules import this door
while ``agent_runtime`` modules import them, so eager submodule imports here would close an import cycle.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (``module:attr`` when the door names it apart from a same-named function elsewhere):
# the single source of truth for __all__ and __getattr__. A name equal to its module's last segment exports the
# module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_augment_chat_capabilities": "agent_runtime.chat_tools.chat_lane_scope",
    "_note_check_fn_probe": "agent_runtime.chat_tools.registry_probe_accounting",
    "_probe_round": "agent_runtime.chat_tools.registry_probe_accounting",
    "admit_direct_in_resolve": "agent_runtime.chat_tools.bridge_rebinds",
    "admit_direct_in_scope": "agent_runtime.chat_tools.bridge_rebinds",
    "AGENT_SURFACE_ATTR": "agent_runtime.chat_tools.tool_surface",
    "always_loaded_app_function_tools": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "answers_launcher_requests": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "app_function_guidance_lines": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "app_function_tool_scope": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "app_function_tools_registered": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "APP_FUNCTIONS_TOOLSET": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "AppFunctionEntry": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "apply_chat_lane_defer": "agent_runtime.chat_tools.chat_lane_tool_form",
    "apply_chat_lane_tool_scope": "agent_runtime.chat_tools.chat_lane_scope",
    "approval_policy_mode": "agent_runtime.chat_tools.approval_surface_policy",
    "approval_policy_modes": "agent_runtime.chat_tools.approval_surface_policy",
    "approve_persona_toolset": "agent_runtime.chat_tools.bundled_toolsets",
    "attach_hit_parameters": "agent_runtime.chat_tools.tool_describe",
    "authorize_call": "agent_runtime.chat_tools.call_authorization",
    "bind_launcher_link": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "blocked_call_message": "agent_runtime.chat_tools.tool_blocks",
    "blocked_tools_for": "agent_runtime.chat_tools.tool_blocks",
    "bound_tool_block": "agent_runtime.chat_tools.tool_blocks",
    "brief_request_tools": "agent_runtime.chat_tools.downstream_schema",
    "builtin_tool_names_for_toolsets": "agent_runtime.chat_tools.toolset_manifest",
    "builtin_toolset_names": "agent_runtime.chat_tools.toolset_manifest",
    "bump_check_fn_epoch": "agent_runtime.chat_tools.registry_probe_accounting",
    "bundle_builds_this_thread": "agent_runtime.chat_tools.chat_lane_bundle",
    "bundled_profile": "agent_runtime.chat_tools.bundled_toolsets",
    "CallAuthorization": "agent_runtime.chat_tools.call_authorization",
    "caller_for_connection": "agent_runtime.chat_tools.call_authorization",
    "chat_container_scope": "agent_runtime.chat_tools.terminal_policy",
    "chat_lane_capability_drops": "agent_runtime.chat_tools.chat_lane_bundle",
    "chat_lane_tool_drops": "agent_runtime.chat_tools.chat_lane_toolsets",
    "ChatLaneBundle": "agent_runtime.chat_tools.chat_lane_bundle",
    "ChatToolPermissionStore": "agent_runtime.chat_tools.tool_permissions",
    "check_fn_epoch": "agent_runtime.chat_tools.registry_probe_accounting",
    "classify_terminal_block": "agent_runtime.chat_tools.terminal_block_class",
    "COMPACT_ATTR": "agent_runtime.chat_tools.chat_lane_skill_index",
    "compact_skill_categories": "agent_runtime.chat_tools.chat_lane_skill_index",
    "compute_tool_surface": "agent_runtime.chat_tools.tool_surface",
    "coordinator_scope_for_persona": "agent_runtime.chat_tools.coordinator_permissions:scope_for_persona",
    "CoordinatorPermissionScope": "agent_runtime.chat_tools.coordinator_permissions",
    "current_invocation": "agent_runtime.chat_tools.app_functions.launcher_invocation",
    "current_launcher_link": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "current_terminal_envelope_scope": "agent_runtime.chat_tools.terminal_envelope",
    "declare_answerer": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "default_permission_mode": "agent_runtime.chat_tools.tool_permissions",
    "denotes_same_file": "agent_runtime.chat_tools.path_identity",
    "device_local_launcher_link": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "direct_describe_defs": "agent_runtime.chat_tools.tool_describe",
    "drop_blocked_request_tools": "agent_runtime.chat_tools.tool_blocks",
    "DROP_KIND_SKILL": "agent_runtime.chat_tools.chat_lane_toolsets",
    "DROP_KIND_TOOL": "agent_runtime.chat_tools.chat_lane_toolsets",
    "DROP_KIND_TOOLSET": "agent_runtime.chat_tools.chat_lane_toolsets",
    "EARLY": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "ensure_harness_core": "agent_runtime.chat_tools.harness_toolset",
    "ensure_lifecycle_placeholders": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "ensure_plugin_tools_discovered": "agent_runtime.chat_tools.tool_defs_observability",
    "ensure_plugin_tools_registered": "agent_runtime.chat_tools.registry_population",
    "ensure_tool_describe_present": "agent_runtime.chat_tools.tool_describe",
    "ENVELOPE_DECISION_LOG": "agent_runtime.chat_tools.terminal_envelope.records",
    "estimate_model_tool_tokens": "agent_runtime.chat_tools.tool_names",
    "expand_target": "agent_runtime.chat_tools.self_repo_guard_vars",
    "expand_toolset_names": "agent_runtime.chat_tools.toolset_names",
    "known_toolset_names": "agent_runtime.chat_tools.toolset_names",
    "refuse_unknown_profile_toolsets": "agent_runtime.chat_tools.bundled_toolsets",
    "explain_persona_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope_explain",
    "explain_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope.decision",
    "extra_blocked_tools_for_permission_mode": "agent_runtime.chat_tools.tool_permissions",
    "FILE_WRITE_TOOLS": "agent_runtime.chat_tools.tool_permissions",
    "flutter_build_refusal": "agent_runtime.chat_tools.flutter_build_guard",
    "foreground_watch": "agent_runtime.chat_tools.foreground_watch",
    "forget_launcher_connection": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "FORK_COMPLETION_EVENTS": "agent_runtime.chat_tools.fork_completion_events",
    "format_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "front_move_line": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "full_tool_description": "agent_runtime.chat_tools.tool_full_descriptions",
    "gated_terminal_call": "agent_runtime.chat_tools.terminal_policy",
    "generated_tree_read_result": "agent_runtime.chat_tools.generated_tree_teach",
    "generated_tree_write_refusal": "agent_runtime.chat_tools.generated_tree_teach",
    "is_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "is_lifecycle_placeholder": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "is_machine_owner": "agent_runtime.chat_tools.call_authorization",
    "is_profile_subject": "agent_runtime.chat_tools.tool_permissions",
    "is_unresolved": "agent_runtime.chat_tools.self_repo_guard_vars",
    "key_material_moves_since": "agent_runtime.chat_tools.chat_lane_bundle",
    "key_material_moves_this_thread": "agent_runtime.chat_tools.chat_lane_bundle",
    "LANE_MISSION_CHAT": "agent_runtime.chat_tools.terminal_envelope.classes",
    "latest_answerer": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "launcher_app_function_answers": "agent_runtime.chat_tools.app_functions.launcher_app_function_answers",
    "launcher_app_functions": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "launcher_invocation": "agent_runtime.chat_tools.app_functions.launcher_invocation:launcher_invocation",
    "launcher_link_of": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "LauncherLink": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "LOCAL_CONSOLE_METHODS": "agent_runtime.chat_tools.call_authorization",
    "log_serve_toolset_census": "agent_runtime.chat_tools.toolset_census",
    "long_tool_calls": "agent_runtime.chat_tools.long_tool_calls",
    "mark_direct_hits": "agent_runtime.chat_tools.bridge_rebinds",
    "mcp_job_wake": "agent_runtime.chat_tools.mcp_job_wake",
    "mcp_progress_relay": "agent_runtime.chat_tools.mcp_progress_relay",
    "memoize_find_bash": "agent_runtime.chat_tools.bash_resolution_memo",
    "METHOD_PREFIX": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "mutating_app_function_tools": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "mutating_tools": "agent_runtime.chat_tools.tool_names",
    "never_defer_tool_names": "agent_runtime.chat_tools.never_defer",
    "not_computed": "agent_runtime.chat_tools.tool_surface",
    "not_shipped": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "offered_to_bound_link": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "OFFICE_ACTOR_REMOVE_ACTION": "agent_runtime.chat_tools.coordinator_permissions",
    "OPERATOR_ACTORS": "agent_runtime.chat_tools.coordinator_permissions",
    "ORIGIN_LOCAL": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "ORIGIN_PAIRED_DEVICE": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "parse_never_defer": "agent_runtime.chat_tools.never_defer",
    "path_clock_before": "agent_runtime.chat_tools.file_version_clocks",
    "path_identity": "agent_runtime.chat_tools.path_identity",
    "PEER_METHOD_ALLOWLIST": "agent_runtime.chat_tools.call_authorization",
    "permission_mode_is_unbounded": "agent_runtime.chat_tools.tool_permissions",
    "PERMISSION_MODE_READ_ONLY": "agent_runtime.chat_tools.tool_permissions",
    "permission_options_for_chat": "agent_runtime.chat_tools.tool_permissions",
    "permission_options_for_subject": "agent_runtime.chat_tools.tool_permissions",
    "permission_state_for_chat": "agent_runtime.chat_tools.tool_permissions",
    "permission_state_for_persona": "agent_runtime.chat_tools.tool_visibility",
    "permission_state_for_subject": "agent_runtime.chat_tools.tool_permissions",
    "persona_tool_diff": "agent_runtime.chat_tools.permission_operations",
    "persona_toolset_offers": "agent_runtime.chat_tools.bundled_toolsets",
    "pinned_launcher_dir": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "posix_match_forms": "agent_runtime.chat_tools.path_identity",
    "probe_rounds_this_thread": "agent_runtime.chat_tools.registry_probe_accounting",
    "profile_permission_preview": "agent_runtime.chat_tools.permission_operations",
    "profile_readiness_for_visibility": "agent_runtime.chat_tools.profile_readiness_memo",
    "profile_subject_name": "agent_runtime.chat_tools.tool_permissions",
    "PROMOTED_MCP_TOOLS": "agent_runtime.chat_tools.never_defer",
    "prune_agent_tools": "agent_runtime.chat_tools.tool_blocks",
    "read_only_code": "agent_runtime.chat_tools.approval_read_only_code",
    "REASON_SCOPE_DENIED": "agent_runtime.chat_tools.call_authorization",
    "REASON_UNKNOWN_TIER": "agent_runtime.chat_tools.call_authorization",
    "refresh_app_function_tools": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "render_terminal_envelope_explanation": "agent_runtime.chat_tools.terminal_envelope_explain",
    "reprune_turn_agent": "agent_runtime.chat_tools.tool_blocks",
    "request_promotion": "agent_runtime.chat_tools.long_tool_calls",
    "reset_launcher_link": "agent_runtime.chat_tools.app_functions.launcher_app_functions",
    "resolve_chat_lane_bundle": "agent_runtime.chat_tools.chat_lane_bundle:chat_lane_bundle",
    "resolve_tool_visibility": "agent_runtime.chat_tools.tool_visibility",
    "review_coordinator_budget": "agent_runtime.chat_tools.coordinator_permissions",
    "route_deferred_name": "agent_runtime.chat_tools.bridge_rebinds",
    "RUN_TOOL_BLOCKS": "agent_runtime.chat_tools.tool_blocks",
    "SAFETY_BLOCK_GUIDANCE": "agent_runtime.chat_tools.terminal_block_class",
    "scan_registered_tools": "agent_runtime.chat_tools.toolset_scan",
    "scope_chat_lane_toolsets": "agent_runtime.chat_tools.chat_lane_toolsets",
    "scoped_approval_policy": "agent_runtime.chat_tools.approval_surface_policy",
    "scoped_turn_defer": "agent_runtime.chat_tools.turn_defer",
    "service_backstop": "agent_runtime.chat_tools.call_authorization",
    "SERVICE_DEFAULT_CALLER": "agent_runtime.chat_tools.call_authorization",
    "set_chat_permission": "agent_runtime.chat_tools.permission_operations",
    "settle_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "settle_turn_tool_form": "agent_runtime.chat_tools.chat_lane_tool_form",
    "settled_surface_receipt": "agent_runtime.chat_tools.chat_lane_tool_form",
    "shell_path_operand": "agent_runtime.chat_tools.path_identity",
    "ShellVars": "agent_runtime.chat_tools.self_repo_guard_vars",
    "shipped": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "surface_gateway_session": "agent_runtime.chat_tools.approval_surface_policy",
    "surface_mode": "agent_runtime.chat_tools.approval_surface_policy",
    "sweep_orphaned_rows": "agent_runtime.chat_tools.long_tool_calls",
    "terminal_envelope_scope": "agent_runtime.chat_tools.terminal_envelope.records",
    "terminal_envelope_scope_for_persona": "agent_runtime.chat_tools.terminal_envelope:scope_for_persona",
    "TerminalEnvelopeScope": "agent_runtime.chat_tools.terminal_envelope",
    "tool_definition_name": "agent_runtime.chat_tools.tool_blocks",
    "tool_describe_schema": "agent_runtime.chat_tools.tool_describe",
    "TOOLSET_APPROVAL_MODES": "agent_runtime.chat_tools.bundled_toolsets:APPROVAL_MODES",
    "ToolVisibilityOptions": "agent_runtime.chat_tools.tool_visibility",
    "turn_defer_tools": "agent_runtime.chat_tools.chat_lane_defer",
    "turn_tool_context_for_persona": "agent_runtime.chat_tools.tool_visibility",
    "undeclared_registered_toolsets": "agent_runtime.chat_tools.toolset_census",
    "unknown_toolset_names": "agent_runtime.chat_tools.toolset_names",
    "unresolved_message": "agent_runtime.chat_tools.self_repo_guard_vars",
    "unresolved_operation": "agent_runtime.chat_tools.self_repo_guard_vars",
    "windows_timeout_result": "agent_runtime.chat_tools.terminal_timeout",
    "MISSION_CHAT_WAIT_MAX_SECONDS": "agent_runtime.chat_tools.terminal_wait_ceiling",
    "wait_ceiling_seconds": "agent_runtime.chat_tools.terminal_wait_ceiling",
    "wire_tool_chars": "agent_runtime.chat_tools.downstream_schema",
    "with_tool_describe": "agent_runtime.chat_tools.tool_defs_observability",
    "with_turn_defer": "agent_runtime.chat_tools.turn_defer",
}

__all__ = sorted(_LAZY_EXPORTS)

__layer__ = "models"


__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

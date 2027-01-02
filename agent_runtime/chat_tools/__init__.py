"""What an agent's turn may use: its tools and toolsets, and what needs approval.

The door of the fork feature ``chat-tools``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Which tools ride a turn
- ``chat_lane_scope``: which toolsets a chat turn enables, which tools it blocks, and its MCP admission line.
- ``chat_lane_bundle``: one chat-lane visibility resolve per turn, reused across turns by identity.
- ``capability_block``: what a lane's capability account says, assembled from facts already resolved.
- ``capability_account``: one persona's capability account, from its permission posture, chat-lane drops and envelope view.
- ``chat_lane_toolsets``: the toolset cost policy, which toolsets a conversational lane may ship.
- ``chat_lane_tool_form``: the one owner of a persona chat actor's ``tools``.
- ``chat_lane_defer``: tools a persona never calls ride the bridge listing instead of the turn.
- ``tool_visibility``: a persona's tool visibility resolve (options, callable and blocked tools, requirement
  failures), its turn tool context and its permission state.
- ``tool_names``: the tools of a set of toolsets, the tools that cross the mutation boundary, the token estimate.
- ``registry_population``: the tool registry populated on demand, plugin discovery and a tool's toolset.
- ``tool_surface``: which schemas ride a turn, and for each that does not, the rule that moved it.
- ``downstream_schema``: the one-line wire descriptions; the full documentation stays in the registry.
- ``bundled_toolsets``: the bundled edition's toolset refusal, the per-agent opt-in record and the packager's
  check that a bundle profile disables only real toolsets.
- ``personas``: the toolset words of a persona's declaration: the lane default, the tools a persona is blocked from
  and what a declaration read found.
- ``persona_profiles``: the bound profile's toolset declaration.
- ``harness_toolset``: ``harness_core``, the one toolset an Eternia persona profile declares.
- ``toolset_names``: a declaration's toolset names, composites expanded, and every known toolset name.
- ``toolset_manifest``: answers which toolset a builtin tool is in, and which tools a toolset holds, from the
  committed manifest without importing tool code; ``toolset_manifest.json`` is that generated manifest
  (``scripts/dump_toolset_manifest.py``).
- ``toolset_census``: toolsets a loaded plugin registered that no persona's declaration names.
- ``plugin_uses``: each plugin once for each agent, a provider's when somebody asks for one.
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
- ``terminal_envelope_explain``: the operator's read of why a command was allowed or refused.

Tool permissions and approvals
- ``turn_permission``: the chat permission that counts turns, spent around one turn.
- ``tool_blocks``: a run's blocked tools, bound per session and enforced at construction, on the wire and at the call.
- ``refused_calls``: why a call did not run, said to the agent, the live chat and the stored chat alike.
- ``tool_needs``: what a tool that cannot run here needs.
- ``browser_to_open``: the browser tool is ready only where there is a browser it can open.
- ``document_helper``: a document ``read_file`` turns into text is read by a short-lived helper program.
- ``program_surroundings``: an agent's code and tool servers start with that agent's own temp folder and settings.
- ``chat_chrome``: one chat's own Chrome, started when a person asks and reached by that chat's own turns alone.
- ``tool_permissions``: a chat's permission mode, the tools each mode blocks, and the per-chat store.
- ``permission_default``: the runtime-wide default chat permission mode, the one reader of its root-config knob.
- ``permission_operations``: an operator's permission verbs: the tool-diff preview and setting a chat's mode.
- ``other_shells``: refuses Codex's own shell, and a project's own code in a language server, to an agent the shell is
  withheld from, and any program with tools of its own to a read-only chat.
- ``approval_surface_policy``: the task-scoped approval policy of an interactive surface (Mission Chat's root).
- ``approval_read_only_code``: inline ``python -c`` / ``powershell -Command`` code that only reads or waits.

The surface is exported lazily (PEP 562): upstream's ``terminal_backends`` and ``tools`` modules import this door
while ``agent_runtime`` modules import them, so eager submodule imports here would close an import cycle.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (``module:attr`` when the door names it apart from a same-named function elsewhere):
# the single source of truth for __all__ and __getattr__. A name equal to its module's last segment exports the
# module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "read_documents_in_a_helper": "agent_runtime.chat_tools.document_helper",
    "start_programs_in_their_agents_place": "agent_runtime.chat_tools.program_surroundings",
    "blocked_tool_names": "agent_runtime.chat_tools.personas",
    "blocked_tool_names_with_registry_hygiene": "agent_runtime.chat_tools.personas",
    "DeclarationIssueKind": "agent_runtime.chat_tools.personas",
    "declared_lane_toolsets": "agent_runtime.chat_tools.persona_profiles",
    "effective_toolsets": "agent_runtime.chat_tools.persona_profiles",
    "ensure_harness_core": "agent_runtime.chat_tools.harness_toolset",
    "expand_toolset_names": "agent_runtime.chat_tools.toolset_names",
    "HARNESS_LANE_DEFAULT_TOOLSETS": "agent_runtime.chat_tools.personas",
    "known_toolset_names": "agent_runtime.chat_tools.toolset_names",
    "PERSONA_BLOCKED_TOOLS": "agent_runtime.chat_tools.personas",
    "personas": "agent_runtime.chat_tools.personas",
    "REGISTRY_HYGIENE_BLOCKED_TOOLS": "agent_runtime.chat_tools.personas",
    "TOOLSET_SOURCE_LANE_DEFAULT": "agent_runtime.chat_tools.personas",
    "TOOLSET_SOURCE_PROFILE_CONFIG": "agent_runtime.chat_tools.personas",
    "TOOLSET_SOURCE_PROFILE_CONFIG_UNREADABLE": "agent_runtime.chat_tools.personas",
    "TOOLSET_SOURCE_PROFILE_UNRESOLVED": "agent_runtime.chat_tools.personas",
    "ToolsetDeclaration": "agent_runtime.chat_tools.personas",
    "validate_toolsets": "agent_runtime.chat_tools.personas",
    "enable_selective_load": "agent_runtime.chat_tools.plugin_uses",
    "plugin_uses": "agent_runtime.chat_tools.plugin_uses",
    "registered_tool_tokens": "agent_runtime.chat_tools.tool_names",
    "_augment_chat_capabilities": "agent_runtime.chat_tools.chat_lane_scope",
    "_note_check_fn_probe": "agent_runtime.chat_tools.registry_probe_accounting",
    "_probe_round": "agent_runtime.chat_tools.registry_probe_accounting",
    "admit_direct_in_resolve": "agent_runtime.chat_tools.bridge_rebinds",
    "admit_direct_in_scope": "agent_runtime.chat_tools.bridge_rebinds",
    "AGENT_SURFACE_ATTR": "agent_runtime.chat_tools.tool_surface",
    "apply_chat_lane_defer": "agent_runtime.chat_tools.chat_lane_tool_form",
    "apply_chat_lane_tool_scope": "agent_runtime.chat_tools.chat_lane_scope",
    "approval_policy_mode": "agent_runtime.chat_tools.approval_surface_policy",
    "approval_policy_modes": "agent_runtime.chat_tools.approval_surface_policy",
    "approve_persona_toolset": "agent_runtime.chat_tools.bundled_toolsets",
    "attach_hit_parameters": "agent_runtime.chat_tools.tool_describe",
    "AllToolsBut": "agent_runtime.chat_tools.tool_blocks",
    "as_block": "agent_runtime.chat_tools.tool_blocks",
    "blocked_call_message": "agent_runtime.chat_tools.refused_calls",
    "blocked_tools_for": "agent_runtime.chat_tools.tool_blocks",
    "bound_tool_block": "agent_runtime.chat_tools.tool_blocks",
    "brief_request_tools": "agent_runtime.chat_tools.downstream_schema",
    "bundled_profile": "agent_runtime.chat_tools.bundled_toolsets",
    "capability_account": "agent_runtime.chat_tools.capability_account",
    "capability_block_for_persona": "agent_runtime.chat_tools.capability_account",
    "chrome_connect_rpc": "agent_runtime.chat_tools.chat_chrome",
    "chrome_scope": "agent_runtime.chat_tools.chat_chrome",
    "hide_chrome_address": "agent_runtime.chat_tools.chat_chrome",
    "note_chats_chrome": "agent_runtime.chat_tools.chat_chrome",
    "refused_chrome": "agent_runtime.chat_tools.chat_chrome",
    "chat_lane_capability_drops": "agent_runtime.chat_tools.chat_lane_bundle",
    "chat_lane_tool_drops": "agent_runtime.chat_tools.chat_lane_toolsets",
    "ChatLaneBundle": "agent_runtime.chat_tools.chat_lane_bundle",
    "ChatToolPermissionStore": "agent_runtime.chat_tools.tool_permissions",
    "compute_tool_surface": "agent_runtime.chat_tools.tool_surface",
    "default_permission_mode": "agent_runtime.chat_tools.permission_default",
    "direct_describe_defs": "agent_runtime.chat_tools.tool_describe",
    "drop_blocked_request_tools": "agent_runtime.chat_tools.tool_blocks",
    "DROP_KIND_SKILL": "agent_runtime.chat_tools.chat_lane_toolsets",
    "DROP_KIND_TOOL": "agent_runtime.chat_tools.chat_lane_toolsets",
    "DROP_KIND_TOOLSET": "agent_runtime.chat_tools.chat_lane_toolsets",
    "EARLY": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "ensure_lifecycle_placeholders": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "ensure_plugin_tools_discovered": "agent_runtime.chat_tools.tool_defs_observability",
    "plugin_tools": "agent_runtime.chat_tools.registry_population",
    "ensure_tool_describe_present": "agent_runtime.chat_tools.tool_describe",
    "refuse_unknown_profile_toolsets": "agent_runtime.chat_tools.bundled_toolsets",
    "explain_persona_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope_explain",
    "extra_blocked_tools_for_permission_mode": "agent_runtime.chat_tools.tool_permissions",
    "FILE_WRITE_TOOLS": "agent_runtime.chat_tools.tool_names",
    "full_tool_description": "agent_runtime.chat_tools.tool_full_descriptions",
    "generated_tree_read_result": "agent_runtime.chat_tools.generated_tree_teach",
    "generated_tree_write_refusal": "agent_runtime.chat_tools.generated_tree_teach",
    "is_lifecycle_placeholder": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "is_profile_subject": "agent_runtime.chat_tools.tool_permissions",
    "mark_direct_hits": "agent_runtime.chat_tools.bridge_rebinds",
    "look_back_asks": "agent_runtime.chat_tools.tool_blocks",
    "may_change": "agent_runtime.chat_tools.tool_names",
    "MEMORY_TOOLS": "agent_runtime.chat_tools.tool_names",
    "mode_block": "agent_runtime.chat_tools.tool_names",
    "mutating_tools": "agent_runtime.chat_tools.tool_names",
    "reading_tools": "agent_runtime.chat_tools.tool_names",
    "never_defer_tool_names": "agent_runtime.chat_tools.never_defer",
    "OWN_TOOLS_REFUSED": "agent_runtime.chat_tools.other_shells",
    "brings_tools_of_its_own": "agent_runtime.chat_tools.other_shells",
    "hold_other_shells": "agent_runtime.chat_tools.other_shells",
    "hold_programs_with_own_tools": "agent_runtime.chat_tools.other_shells",
    "not_computed": "agent_runtime.chat_tools.tool_surface",
    "not_shipped": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "parse_never_defer": "agent_runtime.chat_tools.never_defer",
    "PERMISSION_SOURCE_LENS": "agent_runtime.chat_tools.permission_default",
    "permission_mode_is_unbounded": "agent_runtime.chat_tools.tool_permissions",
    "PERMISSION_MODE_READ_ONLY": "agent_runtime.chat_tools.tool_permissions",
    "chat_names_its_tools": "agent_runtime.chat_tools.other_shells",
    "chat_default_mode": "agent_runtime.chat_tools.tool_permissions",
    "permission_options_for_chat": "agent_runtime.chat_tools.tool_permissions",
    "permission_options_for_subject": "agent_runtime.chat_tools.tool_permissions",
    "permission_state_for_chat": "agent_runtime.chat_tools.tool_permissions",
    "PermissionsUnreadable": "agent_runtime.chat_tools.tool_permissions",
    "permission_state_for_persona": "agent_runtime.chat_tools.tool_visibility",
    "persona_tool_diff": "agent_runtime.chat_tools.permission_operations",
    "say_why_a_call_is_refused": "agent_runtime.chat_tools.refused_calls",
    "show_refused_call": "agent_runtime.chat_tools.refused_calls",
    "why_refused": "agent_runtime.chat_tools.refused_calls",
    "personas_sharing_switches": "agent_runtime.chat_tools.bundled_toolsets",
    "persona_toolset_offers": "agent_runtime.chat_tools.bundled_toolsets",
    "probe_rounds_this_thread": "agent_runtime.chat_tools.registry_probe_accounting",
    "preview_tool_surface": "agent_runtime.chat_tools.permission_operations",
    "profile_permission_preview": "agent_runtime.chat_tools.permission_operations",
    "profile_subject_name": "agent_runtime.chat_tools.tool_permissions",
    "PROMOTED_MCP_TOOLS": "agent_runtime.chat_tools.never_defer",
    "prune_agent_tools": "agent_runtime.chat_tools.tool_blocks",
    "read_only_code": "agent_runtime.chat_tools.approval_read_only_code",
    "render_terminal_envelope_explanation": "agent_runtime.chat_tools.terminal_envelope_explain",
    "reprune_turn_agent": "agent_runtime.chat_tools.tool_blocks",
    "resolve_capability_block": "agent_runtime.chat_tools.capability_block",
    "resolve_chat_lane_bundle": "agent_runtime.chat_tools.chat_lane_bundle:chat_lane_bundle",
    "resolve_tool_visibility": "agent_runtime.chat_tools.tool_visibility",
    "scope_chat_lane_toolsets": "agent_runtime.chat_tools.chat_lane_toolsets",
    "scoped_approval_policy": "agent_runtime.chat_tools.approval_surface_policy",
    "scoped_turn_defer": "agent_runtime.chat_tools.turn_defer",
    "set_chat_permission": "agent_runtime.chat_tools.permission_operations",
    "settle_turn_tool_form": "agent_runtime.chat_tools.chat_lane_tool_form",
    "settled_surface_receipt": "agent_runtime.chat_tools.chat_lane_tool_form",
    "shipped": "agent_runtime.chat_tools.loop_tool_lifecycles",
    "surface_buckets": "agent_runtime.chat_tools.capability_block",
    "surface_answers_since": "agent_runtime.chat_tools.approval_surface_policy",
    "surface_gateway_session": "agent_runtime.chat_tools.approval_surface_policy",
    "surface_mode": "agent_runtime.chat_tools.approval_surface_policy",
    "tool_describe_schema": "agent_runtime.chat_tools.tool_describe",
    "TOOLSET_APPROVAL_MODES": "agent_runtime.chat_tools.bundled_toolsets:APPROVAL_MODES",
    "ToolVisibilityOptions": "agent_runtime.chat_tools.tool_visibility",
    "turn_defer_tools": "agent_runtime.chat_tools.chat_lane_defer",
    "story_in_hand": "agent_runtime.chat_tools.tool_permissions",
    "turn_permission_scope": "agent_runtime.chat_tools.turn_permission",
    "turn_tool_context_for_persona": "agent_runtime.chat_tools.tool_visibility",
    "undeclared_registered_toolsets": "agent_runtime.chat_tools.toolset_census",
    "wire_tool_chars": "agent_runtime.chat_tools.downstream_schema",
    "with_tool_describe": "agent_runtime.chat_tools.tool_defs_observability",
    "with_turn_defer": "agent_runtime.chat_tools.turn_defer",
}

__all__ = sorted(_LAZY_EXPORTS)

__layer__ = "models"


__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

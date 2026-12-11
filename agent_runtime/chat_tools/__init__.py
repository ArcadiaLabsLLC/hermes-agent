"""What an agent's turn may use: its tools and toolsets, what it may run in its terminal, and what needs approval.

The door of the fork feature ``chat-tools``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

The agent's terminal
- ``terminal_envelope/``: the governed lanes' command envelope (command classes, grants, the per-command
  decision, receipts and the run scope).
- ``terminal_envelope_explain``: the operator's read of why a command was allowed or refused.
- ``terminal_block_class``: classifies a terminal refusal into the guidance the model reads.
- ``terminal_timeout``: the Windows timeout result of a terminal command.
- ``terminal_pinned_hermes``: puts the serving install's ``hermes`` first on an agent terminal's PATH.
- ``bash_resolution_memo``: remembers the resolved bash so a command does not probe for it again.
- ``flutter_build_guard``: refuses a Flutter build an agent's terminal must not start.
- ``foreground_watch``: the read-only registry of the terminal tool's running foreground commands.

Tool permissions and approvals
- ``tool_permissions``: a chat's permission mode, the tools each mode blocks, and the per-chat store.
- ``coordinator_permissions``: a coordinator persona's self-declared budget, advisory and never authorization.
- ``approval_surface_policy``: the task-scoped approval policy of an interactive surface (Mission Chat's root).
- ``approval_read_only_code``: inline ``python -c`` / ``powershell -Command`` code that only reads or waits.
- ``self_repo_guard_vars``: ``$VAR`` targets of ``cd`` / ``-C`` / ``--work-tree`` for the self-repo guard.

The file and MCP tools' helpers
- ``path_identity``: whether two path spellings (Windows, MSYS, WSL, POSIX) name the same file.
- ``file_version_clocks``: compares a file's version clocks each against itself.
- ``long_tool_calls``: moves a serve turn's tool call to the background past its threshold, and its rows.
- ``fork_completion_events``: the fork's background-completion events, formatted and settled in one table.

The surface is exported lazily (PEP 562): upstream's ``terminal_backends`` and ``tools`` modules import this door
while ``agent_runtime`` modules import them, so eager submodule imports here would close an import cycle.
"""

import importlib

# name -> module owning it (``module:attr`` when the door names it apart from a same-named function elsewhere):
# the single source of truth for __all__ and __getattr__. A name equal to its module's last segment exports the
# module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "ChatToolPermissionStore": "agent_runtime.chat_tools.tool_permissions",
    "CoordinatorPermissionScope": "agent_runtime.chat_tools.coordinator_permissions",
    "ENVELOPE_DECISION_LOG": "agent_runtime.chat_tools.terminal_envelope.records",
    "FILE_WRITE_TOOLS": "agent_runtime.chat_tools.tool_permissions",
    "FORK_COMPLETION_EVENTS": "agent_runtime.chat_tools.fork_completion_events",
    "LANE_MISSION_CHAT": "agent_runtime.chat_tools.terminal_envelope.classes",
    "OFFICE_ACTOR_REMOVE_ACTION": "agent_runtime.chat_tools.coordinator_permissions",
    "OPERATOR_ACTORS": "agent_runtime.chat_tools.coordinator_permissions",
    "PERMISSION_MODE_READ_ONLY": "agent_runtime.chat_tools.tool_permissions",
    "SAFETY_BLOCK_GUIDANCE": "agent_runtime.chat_tools.terminal_block_class",
    "ShellVars": "agent_runtime.chat_tools.self_repo_guard_vars",
    "TerminalEnvelopeScope": "agent_runtime.chat_tools.terminal_envelope",
    "approval_policy_mode": "agent_runtime.chat_tools.approval_surface_policy",
    "approval_policy_modes": "agent_runtime.chat_tools.approval_surface_policy",
    "classify_terminal_block": "agent_runtime.chat_tools.terminal_block_class",
    "coordinator_scope_for_persona": "agent_runtime.chat_tools.coordinator_permissions:scope_for_persona",
    "current_terminal_envelope_scope": "agent_runtime.chat_tools.terminal_envelope",
    "default_permission_mode": "agent_runtime.chat_tools.tool_permissions",
    "denotes_same_file": "agent_runtime.chat_tools.path_identity",
    "expand_target": "agent_runtime.chat_tools.self_repo_guard_vars",
    "explain_persona_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope_explain",
    "explain_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope.decision",
    "extra_blocked_tools_for_permission_mode": "agent_runtime.chat_tools.tool_permissions",
    "flutter_build_refusal": "agent_runtime.chat_tools.flutter_build_guard",
    "foreground_watch": "agent_runtime.chat_tools.foreground_watch",
    "format_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "front_move_line": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "is_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "is_profile_subject": "agent_runtime.chat_tools.tool_permissions",
    "is_unresolved": "agent_runtime.chat_tools.self_repo_guard_vars",
    "long_tool_calls": "agent_runtime.chat_tools.long_tool_calls",
    "memoize_find_bash": "agent_runtime.chat_tools.bash_resolution_memo",
    "path_clock_before": "agent_runtime.chat_tools.file_version_clocks",
    "path_identity": "agent_runtime.chat_tools.path_identity",
    "permission_mode_is_unbounded": "agent_runtime.chat_tools.tool_permissions",
    "permission_options_for_chat": "agent_runtime.chat_tools.tool_permissions",
    "permission_state_for_chat": "agent_runtime.chat_tools.tool_permissions",
    "permission_state_for_subject": "agent_runtime.chat_tools.tool_permissions",
    "pinned_launcher_dir": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "posix_match_forms": "agent_runtime.chat_tools.path_identity",
    "profile_subject_name": "agent_runtime.chat_tools.tool_permissions",
    "read_only_code": "agent_runtime.chat_tools.approval_read_only_code",
    "render_terminal_envelope_explanation": "agent_runtime.chat_tools.terminal_envelope_explain",
    "request_promotion": "agent_runtime.chat_tools.long_tool_calls",
    "review_coordinator_budget": "agent_runtime.chat_tools.coordinator_permissions",
    "scoped_approval_policy": "agent_runtime.chat_tools.approval_surface_policy",
    "settle_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "shell_path_operand": "agent_runtime.chat_tools.path_identity",
    "surface_gateway_session": "agent_runtime.chat_tools.approval_surface_policy",
    "surface_mode": "agent_runtime.chat_tools.approval_surface_policy",
    "sweep_orphaned_rows": "agent_runtime.chat_tools.long_tool_calls",
    "terminal_envelope_scope": "agent_runtime.chat_tools.terminal_envelope.records",
    "terminal_envelope_scope_for_persona": "agent_runtime.chat_tools.terminal_envelope:scope_for_persona",
    "unresolved_message": "agent_runtime.chat_tools.self_repo_guard_vars",
    "unresolved_operation": "agent_runtime.chat_tools.self_repo_guard_vars",
    "windows_timeout_result": "agent_runtime.chat_tools.terminal_timeout",
}

__all__ = sorted(_LAZY_EXPORTS)

__layer__ = "models"


def __getattr__(name: str):
    """Resolve a public name from its module on every read (PEP 562).

    Not cached here, so a test that replaces a name on its own module is what every caller of the door gets."""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, _, attr = module_name.partition(":")
    module = importlib.import_module(module_name)
    return module if module_name == f"{__name__}.{name}" else getattr(module, attr or name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

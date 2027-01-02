"""Decides which terminal and file calls of an agent must not run, and helps the ones that may.

The door of the fork feature ``tool-guards``: upstream code, chat-tools and every other fork feature import only the
names in ``__all__``; the modules here import one another, never this door. Upstream's ``terminal_backends`` and ``tools``
modules read it at their top, so it loads nothing until a name is read. Its modules:

- ``bash_resolution_memo``: remembers the resolved bash so a command does not probe for it again.
- ``config_address``: which ``hermes config`` commands ask the person because they change where a model is asked.
- ``saved_keys``: which commands and scripts open the keys and sign-ins that Hermes keeps, and so ask the person.
- ``settings_reading``: how a command changes Hermes' settings, however it is started and whichever path it takes; for ``config_address``.
- ``execution_scope``: the chat a running turn's tools work for, and the folders its terminal may stand in.
- ``file_version_clocks``: decides whether a file read is still current by comparing each stat clock with
  itself, so Windows ``ctime`` quirks do not break the check.
- ``flutter_argv``: which ``flutter`` command a shell line runs, and where (``cd`` segments move the directory).
- ``flutter_build_guard``: refuses an agent's ``flutter build`` that would collide with the operator's running
  Eternia build.
- ``foreground_watch``: the read-only registry of the terminal tool's running foreground commands.
- ``long_folder``: says at once that Windows starts no program in a folder with so long a path.
- ``path_identity``: whether two path spellings (Windows, MSYS, WSL, POSIX) name the same file, and which
  are compared as written because a guard looks only at this computer's folders.
- ``self_repo_guard_vars``: ``$VAR`` targets of ``cd`` / ``-C`` / ``--work-tree`` for the self-repo guard.
- ``terminal_block_class``: classifies a terminal refusal into the guidance the model reads.
- ``terminal_envelope/``: the governed lanes' command envelope (command classes, grants, the per-command
  decision, receipts and the run scope).
- ``terminal_pinned_hermes``: puts the serving install's ``hermes`` first on an agent terminal's PATH.
- ``terminal_policy``: the terminal tool's gate: the envelope decision, the interactive-CLI refusal and the chat's
  container scope.
- ``terminal_timeout``: the Windows timeout result of a terminal command.
- ``terminal_wait_ceiling``: the longest ``process wait`` a lane may block for (the mission-chat floor).
- ``turn_grants``: what the running turn holds of such a permission, and what a helper that outlives the turn has left.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "chat_container_scope": "agent_runtime.tool_guards.terminal_policy",
    "classify_terminal_block": "agent_runtime.tool_guards.terminal_block_class",
    "config_address_rule": "agent_runtime.tool_guards.config_address",
    "fold_shared_settings": "agent_runtime.tool_guards.config_address",
    "SAVED_KEYS_DESCRIPTION": "agent_runtime.tool_guards.saved_keys",
    "script_opens_saved_keys": "agent_runtime.tool_guards.saved_keys",
    "saved_keys_rule": "agent_runtime.tool_guards.saved_keys",
    "is_shared_settings": "agent_runtime.tool_guards.config_address",
    "current_tool_execution_scope": "agent_runtime.tool_guards.execution_scope",
    "denotes_same_file": "agent_runtime.tool_guards.path_identity",
    "current_terminal_envelope_scope": "agent_runtime.tool_guards.terminal_envelope.records",
    "ended_grant": "agent_runtime.tool_guards.turn_grants",
    "ENVELOPE_DECISION_LOG": "agent_runtime.tool_guards.terminal_envelope.records",
    "expand_target": "agent_runtime.tool_guards.self_repo_guard_vars",
    "explain_terminal_envelope": "agent_runtime.tool_guards.terminal_envelope.decision",
    "flutter_build_refusal": "agent_runtime.tool_guards.flutter_build_guard",
    "long_folder_refusal": "agent_runtime.tool_guards.long_folder",
    "foreground_watch": "agent_runtime.tool_guards.foreground_watch",
    "front_move_line": "agent_runtime.tool_guards.terminal_pinned_hermes",
    "gated_terminal_call": "agent_runtime.tool_guards.terminal_policy",
    "GOVERNED_LANES": "agent_runtime.tool_guards.terminal_envelope",
    "hard_floor_command_classes": "agent_runtime.tool_guards.terminal_envelope",
    "hold_turn_grant": "agent_runtime.tool_guards.turn_grants",
    "is_unresolved": "agent_runtime.tool_guards.self_repo_guard_vars",
    "LANE_MISSION_CHAT": "agent_runtime.tool_guards.terminal_envelope.classes",
    "memoize_find_bash": "agent_runtime.tool_guards.bash_resolution_memo",
    "MISSION_CHAT_WAIT_MAX_SECONDS": "agent_runtime.tool_guards.terminal_wait_ceiling",
    "only_as_written": "agent_runtime.tool_guards.path_identity",
    "path_clock_before": "agent_runtime.tool_guards.file_version_clocks",
    "path_identity": "agent_runtime.tool_guards.path_identity",
    "pinned_launcher_dir": "agent_runtime.tool_guards.terminal_pinned_hermes",
    "posix_match_forms": "agent_runtime.tool_guards.path_identity",
    "SAFETY_BLOCK_GUIDANCE": "agent_runtime.tool_guards.terminal_block_class",
    "scope_for_persona": "agent_runtime.tool_guards.terminal_envelope.records",
    "shell_path_operand": "agent_runtime.tool_guards.path_identity",
    "ShellVars": "agent_runtime.tool_guards.self_repo_guard_vars",
    "terminal_envelope": "agent_runtime.tool_guards.terminal_envelope",
    "terminal_envelope_scope": "agent_runtime.tool_guards.terminal_envelope.records",
    "terminal_envelope_scope_for_persona": "agent_runtime.tool_guards.terminal_envelope:scope_for_persona",
    "terminal_policy": "agent_runtime.tool_guards.terminal_policy",
    "TerminalEnvelopeScope": "agent_runtime.tool_guards.terminal_envelope",
    "tool_execution_scope": "agent_runtime.tool_guards.execution_scope",
    "turn_grant": "agent_runtime.tool_guards.turn_grants",
    "TurnGrant": "agent_runtime.tool_guards.turn_grants",
    "unresolved_message": "agent_runtime.tool_guards.self_repo_guard_vars",
    "unresolved_operation": "agent_runtime.tool_guards.self_repo_guard_vars",
    "wait_ceiling_seconds": "agent_runtime.tool_guards.terminal_wait_ceiling",
    "windows_timeout_result": "agent_runtime.tool_guards.terminal_timeout",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

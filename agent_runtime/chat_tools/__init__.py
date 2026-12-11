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

The file and MCP tools' helpers
- ``path_identity``: whether two path spellings (Windows, MSYS, WSL, POSIX) name the same file.
- ``file_version_clocks``: compares a file's version clocks each against itself.
- ``long_tool_calls``: moves a serve turn's tool call to the background past its threshold, and its rows.
- ``fork_completion_events``: the fork's background-completion events, formatted and settled in one table.

The surface is exported lazily (PEP 562): upstream's ``terminal_backends`` and ``tools`` modules import this door
while ``agent_runtime`` modules import them, so eager submodule imports here would close an import cycle.
"""

import importlib

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "ENVELOPE_DECISION_LOG": "agent_runtime.chat_tools.terminal_envelope.records",
    "FORK_COMPLETION_EVENTS": "agent_runtime.chat_tools.fork_completion_events",
    "LANE_MISSION_CHAT": "agent_runtime.chat_tools.terminal_envelope.classes",
    "SAFETY_BLOCK_GUIDANCE": "agent_runtime.chat_tools.terminal_block_class",
    "TerminalEnvelopeScope": "agent_runtime.chat_tools.terminal_envelope",
    "classify_terminal_block": "agent_runtime.chat_tools.terminal_block_class",
    "current_terminal_envelope_scope": "agent_runtime.chat_tools.terminal_envelope",
    "denotes_same_file": "agent_runtime.chat_tools.path_identity",
    "explain_persona_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope_explain",
    "explain_terminal_envelope": "agent_runtime.chat_tools.terminal_envelope.decision",
    "flutter_build_refusal": "agent_runtime.chat_tools.flutter_build_guard",
    "foreground_watch": "agent_runtime.chat_tools.foreground_watch",
    "format_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "front_move_line": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "is_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "long_tool_calls": "agent_runtime.chat_tools.long_tool_calls",
    "memoize_find_bash": "agent_runtime.chat_tools.bash_resolution_memo",
    "path_clock_before": "agent_runtime.chat_tools.file_version_clocks",
    "path_identity": "agent_runtime.chat_tools.path_identity",
    "pinned_launcher_dir": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "posix_match_forms": "agent_runtime.chat_tools.path_identity",
    "render_terminal_envelope_explanation": "agent_runtime.chat_tools.terminal_envelope_explain",
    "request_promotion": "agent_runtime.chat_tools.long_tool_calls",
    "scope_for_persona": "agent_runtime.chat_tools.terminal_envelope",
    "settle_fork_completion_event": "agent_runtime.chat_tools.fork_completion_events",
    "shell_path_operand": "agent_runtime.chat_tools.path_identity",
    "sweep_orphaned_rows": "agent_runtime.chat_tools.long_tool_calls",
    "terminal_envelope_scope": "agent_runtime.chat_tools.terminal_envelope.records",
    "windows_timeout_result": "agent_runtime.chat_tools.terminal_timeout",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name: str):
    """Resolve a public name from its module on every read (PEP 562).

    Not cached here, so a test that replaces a name on its own module is what every caller of the door gets."""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(module_name)
    return module if module_name == f"{__name__}.{name}" else getattr(module, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

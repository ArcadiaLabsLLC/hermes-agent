"""What an agent's turn may use: its tools and toolsets, what it may run in its terminal, and what needs approval.

The door of the fork feature ``chat-tools``: upstream code and the serve's RPC methods import only the names in
``__all__``. Its modules, by part:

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

The surface is exported lazily (PEP 562): upstream's ``terminal_backends`` and ``tools`` modules import this door
while ``agent_runtime`` modules import them, so eager submodule imports here would close an import cycle.
"""

import importlib

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "foreground_watch": "agent_runtime.chat_tools.foreground_watch",
    "front_move_line": "agent_runtime.chat_tools.terminal_pinned_hermes",
    "memoize_find_bash": "agent_runtime.chat_tools.bash_resolution_memo",
    "pinned_launcher_dir": "agent_runtime.chat_tools.terminal_pinned_hermes",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name: str):
    """Resolve and cache a public name on first access (PEP 562)."""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(module_name)
    value = module if module_name == f"{__name__}.{name}" else getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

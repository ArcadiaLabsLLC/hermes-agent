"""Tool calls that outlive their turn: a long call moves to the background, and its finish wakes the chat.

The door of the fork feature ``long-tool-calls``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``long_tool_calls.py``: moves a serve turn's tool call to the background past its threshold, and its rows.
- ``mcp_job_wake.py``: an MCP server's finished job wakes the turn that started it, and the one wake writer
  (``WakeRowStore``: rows, checkpoint, queue step, settle) both kinds of wake share.
- ``owner_wake.py``: the finish of one in a chat on the session owner, told to that chat.
- ``fork_completion_events.py``: the fork's wake events on upstream's completion queue, formatted and settled in
  one table.

The surface is served lazily (PEP 562, ``lazy_door``): upstream's ``tools`` modules import this door while the
modules here import upstream's, so the door loads nothing until a name is read. A name equal to a module's last
segment is that module.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "cancel": "agent_runtime.long_tool_calls.long_tool_calls",
    "chat_key_of_handle": "agent_runtime.long_tool_calls.long_tool_calls",
    "format_fork_completion_event": "agent_runtime.long_tool_calls.fork_completion_events",
    "is_fork_completion_event": "agent_runtime.long_tool_calls.fork_completion_events",
    "long_tool_calls": "agent_runtime.long_tool_calls.long_tool_calls",
    "mcp_job_wake": "agent_runtime.long_tool_calls.mcp_job_wake",
    "promotable_handle": "agent_runtime.long_tool_calls.long_tool_calls",
    "request_promotion": "agent_runtime.long_tool_calls.long_tool_calls",
    "settle_fork_completion_event": "agent_runtime.long_tool_calls.fork_completion_events",
    "sweep_orphaned_rows": "agent_runtime.long_tool_calls.long_tool_calls",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

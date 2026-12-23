"""What runs in the background: what is running now, and cancelling it.

The door of the fork feature ``running-work``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``running/``: what is running now: running work of every kind (the lanes, the rows, the projection, scoped and
  settled reads, approval and process presence, with the chat-approval push feed), and cancelling it.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "APPROVAL_PRESENCE_EVENT_TYPES": "agent_runtime.running_work.running.approval_presence",
    "collect_pending_approvals": "agent_runtime.running_work.running.approval_presence",
    "approval_raised": "agent_runtime.running_work.running.approval_presence",
    "build_running_work": "agent_runtime.running_work.running.surface",
    "cancel_turn_dispatches": "agent_runtime.running_work.running.cancel",
    "cancel_work": "agent_runtime.running_work.running.cancel",
    "CHAT_APPROVAL_SUBSCRIPTIONS": "agent_runtime.running_work.running.approval_presence",
    "CHAT_APPROVALS_CHANGED_METHOD": "agent_runtime.running_work.running.approval_presence",
    "DispatchLane": "agent_runtime.running_work.running.lanes_dispatch",
    "ended_on_the_owner": "agent_runtime.running_work.running.cancel",
    "ran_on_the_owner": "agent_runtime.running_work.running.owner_calls",
    "stop_on_the_owner": "agent_runtime.running_work.running.owner_calls",
    "ended": "agent_runtime.running_work.running.ended",
    "EVENT_APPROVAL_RAISED": "agent_runtime.running_work.running.approval_presence",
    "EVENT_APPROVAL_SETTLED": "agent_runtime.running_work.running.approval_presence",
    "EVENT_PROCESS_ENDED": "agent_runtime.running_work.running.process_presence",
    "EVENT_PROCESS_STARTED": "agent_runtime.running_work.running.process_presence",
    "find_work_row": "agent_runtime.running_work.running.surface",
    "install_process_presence": "agent_runtime.running_work.running.process_presence",
    "KIND_CHAT_TURN": "agent_runtime.running_work.running.vocabulary",
    "KIND_DELEGATION": "agent_runtime.running_work.running.vocabulary",
    "KIND_DISPATCH": "agent_runtime.running_work.running.vocabulary",
    "KIND_MESSAGING_TURN": "agent_runtime.running_work.running.vocabulary",
    "KIND_SCHEDULED_TURN": "agent_runtime.running_work.running.vocabulary",
    "KIND_TERMINAL": "agent_runtime.running_work.running.vocabulary",
    "KIND_TOOL_CALL": "agent_runtime.running_work.running.vocabulary",
    "lanes_chat_turn": "agent_runtime.running_work.running.lanes_chat_turn",
    "lanes_delegation": "agent_runtime.running_work.running.lanes_delegation",
    "lanes_dispatch": "agent_runtime.running_work.running.lanes_dispatch",
    "lanes_process": "agent_runtime.running_work.running.lanes_process",
    "owner_turns": "agent_runtime.running_work.running.owner_running",
    "ownership": "agent_runtime.running_work.running.ownership",
    "PEEK_TAIL_LIMIT": "agent_runtime.running_work.running.vocabulary",
    "peek_work": "agent_runtime.running_work.running.peek",
    "process_presence": "agent_runtime.running_work.running.process_presence",
    "PROCESS_PRESENCE_EVENT_TYPES": "agent_runtime.running_work.running.process_presence",
    "promote_to_background": "agent_runtime.running_work.running.promote",
    "RowContext": "agent_runtime.running_work.running.row_context",
    "rows": "agent_runtime.running_work.running.rows",
    "running_work_in_scope": "agent_runtime.running_work.running.scoped",
    "running_work_listing": "agent_runtime.running_work.running.surface",
    "RUNNING_WORK_SOURCES": "agent_runtime.running_work.running.vocabulary",
    "running_work_store_paths": "agent_runtime.running_work.running.ownership",
    "SCOPE_KEYS": "agent_runtime.running_work.running.scoped",
    "SOURCE_OK": "agent_runtime.running_work.running.vocabulary",
    "SOURCE_UNAVAILABLE": "agent_runtime.running_work.running.vocabulary",
    "split_work_id": "agent_runtime.running_work.running.surface",
    "STATE_DB_FILENAME": "agent_runtime.running_work.running.vocabulary",
    "STATUS_RUNNING": "agent_runtime.running_work.running.vocabulary",
    "STATUS_STALLED": "agent_runtime.running_work.running.vocabulary",
    "STATUS_STALLING": "agent_runtime.running_work.running.vocabulary",
    "STATUS_UNKNOWN": "agent_runtime.running_work.running.vocabulary",
    "stop_running": "agent_runtime.running_work.running.stop_restart",
    "surface": "agent_runtime.running_work.running.surface",
    "TAIL_PREVIEW_LIMIT": "agent_runtime.running_work.running.vocabulary",
    "TARGET_NOT_FOUND": "agent_runtime.running_work.running.stop_restart",
    "TARGET_SUPERSEDED": "agent_runtime.running_work.running.stop_restart",
    "target_work_row": "agent_runtime.running_work.running.stop_restart",
    "TerminalLane": "agent_runtime.running_work.running.lanes_process",
    "UnknownWorkKind": "agent_runtime.running_work.running.surface",
    "work_row": "agent_runtime.running_work.running.rows",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

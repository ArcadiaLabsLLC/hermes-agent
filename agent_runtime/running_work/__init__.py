"""Work agents hand each other and what runs in the background: dispatched tasks and their delivery, what is running
now, and cancelling it.

The door of the fork feature ``running-work``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``running/``: what is running now: running work of every kind (the lanes, the rows, the projection, scoped and
  settled reads, approval and process presence, with the chat-approval push feed), and cancelling it.
- ``dispatch/``: work agents hand each other: the agent-chat tool's handlers and its dispatch execution, the
  dispatch store, the delivery drain that brings a reply back to the sender (with its push feed), and the routing, target, relay and
  session policies a dispatch follows, with the one peer-dialler slot every call to another install dials through
  (the process entry installs the transport's dialler there).

Its module outside the home:

- ``tools/agent_chat_tool.py``: registers the agent chat tools an agent uses to send another agent a task and
  read its threads, the handlers living in ``dispatch/agent_chat/``.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "cancel_turn_requests": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "dispatch_id_of_turn_request": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "in_flight_requests": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "SendRefused": "agent_runtime.running_work.dispatch.owner_route",
    "install_owner_route": "agent_runtime.running_work.dispatch.owner_route",
    "KILL_GRACE_SECONDS": "agent_runtime.running_work.dispatch.agent_chat_dispatch.outcome",
    "claim_far_call": "agent_runtime.running_work.dispatch.agent_chat_dispatch.remote",
    "release_far_call": "agent_runtime.running_work.dispatch.agent_chat_dispatch.remote",
    "far_result": "agent_runtime.running_work.dispatch.agent_chat_dispatch.remote",
    "request_remote_cancel": "agent_runtime.running_work.dispatch.agent_chat_dispatch.remote",
    "REMOTE_UNREACHABLE_REASON": "agent_runtime.running_work.dispatch.agent_chat_dispatch.remote",
    "reply_to_sender": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "request_of": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "REQUEST_ORIGIN_KEY": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "delivery_turn": "agent_runtime.running_work.dispatch.delivery_turn",
    "addressing": "agent_runtime.running_work.dispatch.agent_chat.addressing",
    "agent_add_instance": "agent_runtime.running_work.dispatch.agent_chat.instances",
    "agent_chat_dispatch": "agent_runtime.running_work.dispatch.agent_chat_dispatch",
    "AGENT_CHAT_SEND_SCHEMA": "agent_runtime.running_work.dispatch.agent_chat.schemas",
    "agent_chat_threads": "agent_runtime.running_work.dispatch.agent_chat.threads",
    "APPROVAL_PRESENCE_EVENT_TYPES": "agent_runtime.running_work.running.approval_presence",
    "collect_pending_approvals": "agent_runtime.running_work.running.approval_presence",
    "approval_raised": "agent_runtime.running_work.running.approval_presence",
    "background_work_homes": "agent_runtime.running_work.running.ownership",
    "bounded_operator_text": "agent_runtime.running_work.running.rows",
    "build_harness_delivery_marker": "agent_runtime.running_work.dispatch.relay_policy",
    "build_lens_episode_marker": "agent_runtime.running_work.dispatch.relay_policy",
    "build_relay_sender_marker": "agent_runtime.running_work.dispatch.relay_policy",
    "root_work": "agent_runtime.running_work.running.lanes_chat_turn",
    "build_running_work": "agent_runtime.running_work.running.surface",
    "cancel_turn_dispatches": "agent_runtime.running_work.running.cancel",
    "cancel_work": "agent_runtime.running_work.running.cancel",
    "CHAT_APPROVAL_SUBSCRIPTIONS": "agent_runtime.running_work.running.approval_presence",
    "CHAT_APPROVALS_CHANGED_METHOD": "agent_runtime.running_work.running.approval_presence",
    "coerce_optional_flag": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "DEFAULT_MAX_RELAY_DEPTH": "agent_runtime.running_work.dispatch.relay_policy",
    "delivery_client_message_id": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "delivery_reader_parts": "agent_runtime.running_work.dispatch.relay_policy",
    "DELIVERY_REQUESTED_BY": "agent_runtime.running_work.dispatch.relay_policy",
    "derive_dispatch_title": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "dispatch_target_name": "agent_runtime.running_work.dispatch.delivery_turn",
    "dispatch_turn_request_id": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "DispatchLane": "agent_runtime.running_work.running.lanes_dispatch",
    "ended_on_the_owner": "agent_runtime.running_work.running.cancel",
    "ran_on_the_owner": "agent_runtime.running_work.running.owner_calls",
    "stop_on_the_owner": "agent_runtime.running_work.running.owner_calls",
    "ended": "agent_runtime.running_work.running.ended",
    "evaluate_relay": "agent_runtime.running_work.dispatch.relay_policy",
    "evaluate_target": "agent_runtime.running_work.dispatch.target_policy",
    "EVENT_APPROVAL_RAISED": "agent_runtime.running_work.running.approval_presence",
    "EVENT_APPROVAL_SETTLED": "agent_runtime.running_work.running.approval_presence",
    "EVENT_PROCESS_ENDED": "agent_runtime.running_work.running.process_presence",
    "EVENT_PROCESS_STARTED": "agent_runtime.running_work.running.process_presence",
    "find_work_row": "agent_runtime.running_work.running.surface",
    "forge_delivery_turn": "agent_runtime.running_work.dispatch.delivery_turn",
    "format_dispatch_delivery": "agent_runtime.running_work.dispatch.delivery_turn",
    "HARNESS_DELIVERY_FINISH_REASON_PREFIX": "agent_runtime.running_work.dispatch.relay_policy",
    "HARNESS_DELIVERY_UNKNOWN_STATE": "agent_runtime.running_work.dispatch.relay_policy",
    "HARNESS_QUERY_SCHEMA": "agent_runtime.running_work.dispatch.agent_chat.query",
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
    "local": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "max_relay_depth": "agent_runtime.running_work.dispatch.relay_policy",
    "MIN_RELAY_BUDGET_SECONDS": "agent_runtime.running_work.dispatch.relay_policy",
    "mint_dispatch_id": "agent_runtime.running_work.dispatch.agent_chat_dispatch.local",
    "NO_INSTANCE_IN_SCOPE": "agent_runtime.running_work.dispatch.target_policy",
    "normalize_chain": "agent_runtime.running_work.dispatch.relay_policy",
    "observe_turn_approvals": "agent_runtime.running_work.running.approval_presence",
    "owner_turns": "agent_runtime.running_work.running.owner_running",
    "ownership": "agent_runtime.running_work.running.ownership",
    "rows_seen_by": "agent_runtime.running_work.running.ownership",
    "parse_deadline_epoch": "agent_runtime.running_work.dispatch.relay_policy",
    "parse_delivery_requested_by": "agent_runtime.running_work.dispatch.relay_policy",
    "parse_harness_delivery_marker": "agent_runtime.running_work.dispatch.relay_policy",
    "parse_lens_episode_marker": "agent_runtime.running_work.dispatch.relay_policy",
    "parse_relay_sender_marker": "agent_runtime.running_work.dispatch.relay_policy",
    "PEEK_TAIL_LIMIT": "agent_runtime.running_work.running.vocabulary",
    "peek_work": "agent_runtime.running_work.running.peek",
    "PEER_DIAL_TIMEOUT_SECONDS": "agent_runtime.running_work.dispatch.agent_chat_dispatch.remote",
    "process_presence": "agent_runtime.running_work.running.process_presence",
    "PROCESS_PRESENCE_EVENT_TYPES": "agent_runtime.running_work.running.process_presence",
    "promote_to_background": "agent_runtime.running_work.running.promote",
    "REASON_CLARIFY_TOKEN": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "REASON_EXPLICIT_NEW_SESSION": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "REASON_EXPLICIT_SESSION_ID": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "REASON_POLICY_NEW_PER_DISPATCH": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "REASON_POLICY_STICKY": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "REASON_STICKY_DEFAULT": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "RELAY_CHAIN": "agent_runtime.running_work.dispatch.relay_policy",
    "RELAY_DEADLINE": "agent_runtime.running_work.dispatch.relay_policy",
    "RELAY_PARENT_TURN": "agent_runtime.running_work.dispatch.relay_policy",
    "relay_policy": "agent_runtime.running_work.dispatch.relay_policy",
    "RELAY_SENDER_FINISH_REASON_PREFIX": "agent_runtime.running_work.dispatch.relay_policy",
    "RelaySender": "agent_runtime.running_work.dispatch.relay_policy",
    "remaining_budget_seconds": "agent_runtime.running_work.dispatch.relay_policy",
    "REPLY_LIMIT": "agent_runtime.running_work.dispatch.relay_policy",
    "resolve_chat_lane_target": "agent_runtime.running_work.dispatch.agent_chat.threads",
    "resolve_dispatch_session_decision": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "resolve_send_target": "agent_runtime.running_work.dispatch.agent_chat.addressing",
    "RowContext": "agent_runtime.running_work.running.row_context",
    "rows": "agent_runtime.running_work.running.rows",
    "running_work_in_scope": "agent_runtime.running_work.running.scoped",
    "running_work_listing": "agent_runtime.running_work.running.surface",
    "RUNNING_WORK_SOURCES": "agent_runtime.running_work.running.vocabulary",
    "running_work_store_paths": "agent_runtime.running_work.running.ownership",
    "SCOPE_KEYS": "agent_runtime.running_work.running.scoped",
    "sender_persona": "agent_runtime.running_work.dispatch.delivery_turn",
    "session_established_payload": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "SOURCE_OK": "agent_runtime.running_work.running.vocabulary",
    "SOURCE_UNAVAILABLE": "agent_runtime.running_work.running.vocabulary",
    "split_work_id": "agent_runtime.running_work.running.surface",
    "STATE_DB_FILENAME": "agent_runtime.running_work.running.vocabulary",
    "STATUS_RUNNING": "agent_runtime.running_work.running.vocabulary",
    "STATUS_STALLED": "agent_runtime.running_work.running.vocabulary",
    "STATUS_STALLING": "agent_runtime.running_work.running.vocabulary",
    "STATUS_UNKNOWN": "agent_runtime.running_work.running.vocabulary",
    "stop_running": "agent_runtime.running_work.running.stop_restart",
    "superseded_session_id": "agent_runtime.running_work.dispatch.dispatch_session_policy",
    "surface": "agent_runtime.running_work.running.surface",
    "TAIL_PREVIEW_LIMIT": "agent_runtime.running_work.running.vocabulary",
    "TARGET_NOT_FOUND": "agent_runtime.running_work.running.stop_restart",
    "target_policy": "agent_runtime.running_work.dispatch.target_policy",
    "TARGET_SUPERSEDED": "agent_runtime.running_work.running.stop_restart",
    "target_work_row": "agent_runtime.running_work.running.stop_restart",
    "TargetCandidate": "agent_runtime.running_work.dispatch.target_policy",
    "TerminalLane": "agent_runtime.running_work.running.lanes_process",
    "UnknownWorkKind": "agent_runtime.running_work.running.surface",
    "work_row": "agent_runtime.running_work.running.rows",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

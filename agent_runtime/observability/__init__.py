"""Where time and work go: the door of the fork feature ``observability`` (L1).

Upstream code, the serve's RPC methods and every other fork feature import only the names in ``__all__``;
the modules here import one another, never this door. Its modules:

Receipts a turn writes
- ``receipts``: The one JSON log line each write emits (work, messaging, chats, course, git adoption); the serve log
  is the receipt log.
- ``receipt_sink``: The agent's ``status_callback`` with one calling convention, and the fork's receipts on their
  own door.
- ``agent_init``: Fork construction timing, and the tool-schema memo's per-thread counters with their receipt.
- ``conversation``: Fork turn timing and dispatch receipts, shared by upstream turn phases.
- ``codex_stream``: Provider stream timing receipts, read off upstream's stream observer hooks.
- ``turn_context_timing``: Exclusive turn-context laps, logged once without consuming durable timing keys.
- ``send_window_receipt``: Where a request's send -> first-event time goes.
- ``stream_gap_receipt``: Where the first-event -> first-text gap goes.

Transport traces
- ``transport_phase_trace``: Transport stamps for a chat turn's provider request.

Checks over the logs
- ``correlation_acceptance``: One gesture's correlation token, read in order across the two processes' logs.

The surface is served lazily (PEP 562): upstream's turn path imports this door at module load, and an eager load
would pull every receipt, trace and census module into it; a name is imported on first read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_emit_conversation_timing": "agent_runtime.observability.conversation",
    "_emit_phase_marker": "agent_runtime.observability.conversation",
    "_emit_tool_defs_receipt": "agent_runtime.observability.agent_init",
    "agent_receipt_callback": "agent_runtime.observability.receipt_sink",
    "bind_turn_reasoning": "agent_runtime.observability.stream_gap_receipt",
    "bump_tool_defs_counter": "agent_runtime.observability.agent_init",
    "COMPACTION_PHASE": "agent_runtime.observability.conversation",
    "compaction_progress_payload": "agent_runtime.observability.conversation",
    "compaction_state": "agent_runtime.observability.conversation",
    "CONVERSATION_MARKER_STEPS": "agent_runtime.observability.conversation",
    "CONVERSATION_PREFLIGHT_DONE_STEP": "agent_runtime.observability.conversation",
    "CONVERSATION_PROVIDER_RETURNED_STEP": "agent_runtime.observability.conversation",
    "CONVERSATION_REQUEST_ASSEMBLED_STEP": "agent_runtime.observability.conversation",
    "CONVERSATION_REQUEST_BUILT_STEP": "agent_runtime.observability.conversation",
    "CONVERSATION_STARTED_STEP": "agent_runtime.observability.conversation",
    "CONVERSATION_TURN_CONTEXT_BUILT_STEP": "agent_runtime.observability.conversation",
    "emit_turn_context_timing": "agent_runtime.observability.conversation",
    "init_timing_callback": "agent_runtime.observability.agent_init",
    "install_stream_observers": "agent_runtime.observability.codex_stream",
    "on_stream_delta": "agent_runtime.observability.codex_stream",
    "install_request_client_trace": "agent_runtime.observability.transport_phase_trace",
    "install_transport_phase_trace": "agent_runtime.observability.transport_phase_trace",
    "join_token": "agent_runtime.observability.correlation_acceptance",
    "note_turn_context_part": "agent_runtime.observability.turn_context_timing",
    "observe_stream_event": "agent_runtime.observability.stream_gap_receipt",
    "on_client_traced": "agent_runtime.observability.transport_phase_trace",
    "on_request_sent": "agent_runtime.observability.transport_phase_trace",
    "phase_trace_for": "agent_runtime.observability.transport_phase_trace",
    "read_hops": "agent_runtime.observability.correlation_acceptance",
    "REASONING_USAGE_STEP": "agent_runtime.observability.stream_gap_receipt",
    "receipt_callback": "agent_runtime.observability.receipt_sink",
    "remember_stream_agent": "agent_runtime.observability.codex_stream",
    "ReceiptSink": "agent_runtime.observability.receipt_sink",
    "SEND_WINDOW_RECEIPT": "agent_runtime.observability.send_window_receipt",
    "SendWindow": "agent_runtime.observability.send_window_receipt",
    "STREAM_GAP_RECEIPT": "agent_runtime.observability.stream_gap_receipt",
    "stream_observers_armed": "agent_runtime.observability.codex_stream",
    "StreamGapReceipt": "agent_runtime.observability.stream_gap_receipt",
    "time_provider_dispatch": "agent_runtime.observability.conversation",
    "tool_defs_cache_hits_this_thread": "agent_runtime.observability.agent_init",
    "tool_defs_cache_misses_this_thread": "agent_runtime.observability.agent_init",
    "trace_turn_context": "agent_runtime.observability.turn_context_timing",
    "TRANSPORT_REQUEST_SENT_STEP": "agent_runtime.observability.conversation",
    "TurnReasoning": "agent_runtime.observability.stream_gap_receipt",
    "VERDICT_JOINED": "agent_runtime.observability.correlation_acceptance",
    "VERDICT_MISSING": "agent_runtime.observability.correlation_acceptance",
    "VERDICT_OUT_OF_ORDER": "agent_runtime.observability.correlation_acceptance",
    "emit": "agent_runtime.observability.receipts",
    "receipts": "agent_runtime.observability.receipts",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

"""Where time and work go: the door of the fork feature ``observability`` (L1).

Upstream code, the serve's RPC methods and every other fork feature import only the names in ``__all__``;
the modules here import one another, never this door. Its modules:

Receipts a turn writes
- ``receipts``: The one JSON log line each write emits (work, messaging, chats, course, git adoption); the serve log
  is the receipt log.
- ``conversation``: One log line per provider dispatch: the effort the request carried.
- ``stream_observer``: The plugin's ``on_stream_delta`` observer, registered only while a persona turn runs.
- ``turn_context_timing``: Exclusive turn-context laps, logged once without consuming durable timing keys.
- ``send_window_receipt``: Where a request's send -> first-event time goes.
- ``stream_gap_receipt``: Where the first-event -> first-text gap goes.

Transport traces
- ``transport_phase_trace``: The hook on a chat turn's httpx client: when its request left, for the send window and its listeners.

Memory
- ``loaded_code``: what this process has loaded, per package and whose it is, read when asked.
- ``kept_memory``: what it keeps in memory by kind, read when asked, and what grew while Eternia's Insights records.

Work
- ``work_record``: what this process works on while Eternia's Insights records.
- ``work_looks``: while it records, what its steps wait for, what computes unnamed, held loops and memory sweeps.
- ``processor_time``: what a thread computed, exact on Windows too.
- ``start_record``: what it did while it started, kept whether or not anybody records.

The surface is served lazily (PEP 562): upstream's turn path imports this door at module load, and an eager load
would pull every receipt, trace and census module into it; a name is imported on first read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "install_stream_observer": "agent_runtime.observability.stream_observer",
    "install_request_client_trace": "agent_runtime.observability.transport_phase_trace",
    "install_transport_phase_trace": "agent_runtime.observability.transport_phase_trace",
    "log_call_effort": "agent_runtime.observability.conversation",
    "note_turn_context_part": "agent_runtime.observability.turn_context_timing",
    "observe_stream_event": "agent_runtime.observability.stream_gap_receipt",
    "on_client_traced": "agent_runtime.observability.transport_phase_trace",
    "on_request_sent": "agent_runtime.observability.transport_phase_trace",
    "phase_trace_for": "agent_runtime.observability.transport_phase_trace",
    "SEND_WINDOW_RECEIPT": "agent_runtime.observability.send_window_receipt",
    "SendWindow": "agent_runtime.observability.send_window_receipt",
    "STREAM_GAP_RECEIPT": "agent_runtime.observability.stream_gap_receipt",
    "StreamGapReceipt": "agent_runtime.observability.stream_gap_receipt",
    "stream_observer_armed": "agent_runtime.observability.stream_observer",
    "trace_turn_context": "agent_runtime.observability.turn_context_timing",
    "computed_by_all": "agent_runtime.observability.processor_time",
    "computed_here": "agent_runtime.observability.processor_time",
    "what_is_kept": "agent_runtime.observability.kept_memory",
    "what_is_loaded": "agent_runtime.observability.loaded_code",
    "package_and_owner": "agent_runtime.observability.loaded_code",
    **{name: "agent_runtime.observability.work_record" for name in (
        "A_CHATS", "BEHIND", "CANCELLED", "FAILED", "FEATURE", "FINISHED", "PERSON_WAITS", "REQUEST", "TURN",
        "call_ended", "helpers_turns_are_steps", "record_work", "work_inside", "work_opened", "work_passed",
        "work_step", "work_summed", "somebody_records", "FOLDERS")},
    "LIFE": "agent_runtime.observability.start_record",
    "command_began": "agent_runtime.observability.start_record",
    "import_marks_from": "agent_runtime.observability.start_record",
    "start_reached": "agent_runtime.observability.start_record",
    "first_reached": "agent_runtime.observability.start_record",
    "loads_from": "agent_runtime.observability.start_record",
    "what_loading_cost": "agent_runtime.observability.start_record",
    "when_reached": "agent_runtime.observability.start_record",
    "start_step": "agent_runtime.observability.start_record",
    "start_was": "agent_runtime.observability.start_record",
    "step_ended": "agent_runtime.observability.start_record",
    "looked_at": "agent_runtime.observability.start_record",
    "waits_from": "agent_runtime.observability.start_record",
    "what_it_waited_for": "agent_runtime.observability.start_record",
    "what_it_did_at_the_start": "agent_runtime.observability.start_record",
    "emit": "agent_runtime.observability.receipts",
    "receipts": "agent_runtime.observability.receipts",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

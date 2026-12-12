"""Durable store for DETACHED agent-to-agent dispatches (``wait: false``) — the package map, rule 16.

A dispatch is one ``agent_chat_send(wait=false)``: the sender's turn returns
immediately with a handle, the target's turn runs on a background executor, and
the reply is delivered back into the SENDER's chat session later as a forged
turn when that session is idle (see :mod:`agent_runtime.running_work.dispatch.dispatch_delivery`).

Entry points and the modules to open, at most three:

* ``record_dispatch`` / ``record_completion`` (``tools/agent_chat_*``) →
  ``writes`` → ``db``.
* ``record_completion`` arms a row and puts its delivery send in the sender's
  chat send queue (``writes.queue_delivery``); ``begin_delivery_attempt`` …
  ``mark_delivered`` (the queue's dispatch lane, ``dispatch_delivery.drain``) →
  ``delivery`` → ``db``; ``rearm_delivery`` (the CLI repair verb) re-queues it.
* ``restore_undelivered_dispatches`` (``serve/boot_phases``) → ``delivery`` →
  ``writes`` (the settle) → ``db``.
* ``running_dispatches`` / ``settled_dispatches`` / ``remote_media_completions`` (``running_work``,
  ``media_handles``) → ``db``; ``dispatch_that_asked`` (``agent_chat_send``'s clarify check) → ``db``.

Modules, lowest layer first (no module imports one above it — W0-G6):

===========  ======  ============================================================
module       layer   owns
===========  ======  ============================================================
models       models  the row vocabulary (states, delivery states, reasons, re-arm
                     outcomes, bounds), row ↔ dict, the media-map shape check
supervision  stores  which dispatch ids a live supervisor in THIS process still
                     answers for (the tools lane writes it, ``db`` reads it)
db           stores  the one database: path, connect, schema + migrations, the
                     always-close transaction, the read-only query and the six
                     projections, the owner identity, the event append
writes       lanes   ``record_dispatch`` / ``record_completion`` + ``_prune`` and
                     the throttled backlog report
delivery     lanes   the delivery-state machine and the boot sweep
===========  ======  ============================================================

No module here imports ``agent_runtime.running_work.dispatch.agent_chat_dispatch``: the supervisors'
process-local registry lives in ``supervision`` (they write it, ``db`` reads it),
so the store never reaches up into the tools lane (W0-G6); the tools lane calls
``record_completion`` downward.

Why a durable store and not an in-memory record map
---------------------------------------------------
The whole value of the lane is that the sender does not have to sit still. That
means the completion can land while the sender is mid-turn, and it means the
process can die between "the target answered" and "the sender was told". An
in-memory handle loses the answer in both cases, silently — the sender simply
never hears back and has no way to tell that from "they are still working".

So this reuses the ``async_delegation`` durable protocol WHOLESALE rather than
inventing a second one:

* ``delivery_state`` ∈ ``pending | delivered | dropped`` — the row's own record
  of whether the sender has actually been told.
* One send per row in the sender's chat send queue, keyed by
  :func:`delivery_client_message_id`, so the queue's one-turn-per-chat runner —
  and, after a crash, the next boot's — cannot double-deliver a completion.
* An attempt cap (:data:`MAX_DELIVERY_ATTEMPTS`) so an undeliverable row
  converges to a terminal ``dropped`` instead of replaying on every restart
  forever.
* Owner **PID + process start time**, because a bare PID is not identity: the
  kernel recycles numbers, and this repo has already been bitten by a recycled
  one landing on an unrelated process.
* Restore-on-boot stamps ``restored=True`` and requires POSITIVE ownership proof
  before delivery (#64484): a row restored from a previous process names the
  chat root it must be delivered into, and the delivery lane re-proves that root is a
  real, current chat session before forging anything into it. Absence of
  disproof is not proof.

Where the database lives — and why that is not ``get_hermes_home()``
--------------------------------------------------------------------
``persona_profile_context`` flips ``HERMES_HOME`` PROCESS-GLOBALLY for the
duration of a persona turn, and a dispatch is *made from inside* such a turn.
Resolving the database through the ambient home at write time would persist an
in-flight dispatch into the persona profile's database — which the serve drain,
the Activity projection and the operator never open. That is the exact failure
:func:`agent_runtime.install_roots.profile_home.get_hermes_background_work_home` was extracted to close,
so this module resolves through that ONE authority and never re-derives it.

Every mutation emits a registered EventLog event
-------------------------------------------------
``dispatch.recorded`` / ``dispatch.completed`` / ``dispatch.delivered`` /
``dispatch.dropped``. This is the standing store rule, not decoration: the
stream and read-model pipeline are watermark-gated on the EventLog, so a store
write with no event is invisible to every consumer until an unrelated event
happens to advance the offset. Payloads are bounded well inside the 4096-byte
cap — summaries, never transcripts.
"""

from __future__ import annotations

from agent_runtime.running_work.dispatch.dispatch_store.models import (  # the package's export floor
    ASK_LIMIT,
    DELIVERY_DELIVERED,
    DELIVERY_DROPPED,
    DELIVERY_PENDING,
    DROP_REASON_ATTEMPT_CAP,
    DROP_REASON_FORGE_REJECTED,
    ERROR_KIND_DISPATCH_STORE_UNAVAILABLE,
    MAX_DELIVERY_ATTEMPTS,
    MEDIA_HANDLE_LIMIT,
    MEDIA_MAP_LIMIT,
    MEDIA_REFERENCE_LIMIT,
    mint_dispatch_id,
    REARM_ALREADY_DELIVERED,
    REARM_ERROR_KINDS,
    REARM_NOT_DROPPED,
    REARM_NOT_FOUND,
    REARM_OUTCOME_BY_STATE,
    REARM_REARMED,
    REARM_REQUEUED,
    REMOTE_UNREACHABLE_REASON,
    REPLY_LIMIT,
    STATE_CANCELLED,
    STATE_COMPLETED,
    STATE_ERROR,
    STATE_RUNNING,
    STATE_UNKNOWN,
    TERMINAL_STATES,
    _MAX_RETAINED_TERMINAL,
    _media_rows,
    delivery_client_message_id,
    _RETENTION_SECONDS,
    _row_to_dict,
    _SELECT,
    _TABLE,
)
from agent_runtime.running_work.dispatch.dispatch_store.db import (  # the package's export floor
    cancel_requested_dispatches,
    dispatch_db_path,
    dispatch_that_asked,
    get_dispatch,
    list_dispatches,
    pending_deliveries,
    remote_media_completions,
    running_dispatches,
    running_dispatches_owned_by_turn,
    settled_dispatches,
    undeliverable_dispatches,
    _add_missing_column,
    _connect,
    _DB_LOCK,
    _emit,
    _initialize_schema,
    _owner_identity,
    _query,
    _supervised_here,
    _transaction,
)
from agent_runtime.running_work.dispatch.dispatch_store.writes import (  # the package's export floor
    drop_delivery,
    queue_delivery,
    record_completion,
    record_dispatch,
    _backlog_report_due,
    _BACKLOG_REPORT_INTERVAL_SECONDS,
    _backlog_report_state,
    _completion_events,
    _completion_result,
    _completion_update,
    _prune,
)
from agent_runtime.running_work.dispatch.dispatch_store.delivery import (  # the package's export floor
    CANCEL_ANSWER_WINDOW_SECONDS,
    ack_dispatch_cancel,
    begin_delivery_attempt,
    mark_delivered,
    rearm_delivery,
    refund_delivery_attempt,
    request_dispatch_cancel,
    restore_undelivered_dispatches,
    set_dispatch_owner,
    settle_if_cancel_unanswered,
    settle_if_orphaned,
    settle_unanswered_cancels,
)
__all__ = [
    "CANCEL_ANSWER_WINDOW_SECONDS",
    "DELIVERY_DELIVERED",
    "DELIVERY_DROPPED",
    "DELIVERY_PENDING",
    "DROP_REASON_ATTEMPT_CAP",
    "DROP_REASON_FORGE_REJECTED",
    "MAX_DELIVERY_ATTEMPTS",
    "REARM_ALREADY_DELIVERED",
    "REARM_NOT_DROPPED",
    "REARM_NOT_FOUND",
    "REARM_REARMED",
    "REARM_REQUEUED",
    "REMOTE_UNREACHABLE_REASON",
    "STATE_CANCELLED",
    "STATE_ERROR",
    "STATE_RUNNING",
    "STATE_UNKNOWN",
    "TERMINAL_STATES",
    "ack_dispatch_cancel",
    "begin_delivery_attempt",
    "cancel_requested_dispatches",
    "dispatch_db_path",
    "delivery_client_message_id",
    "dispatch_that_asked",
    "drop_delivery",
    "list_dispatches",
    "mark_delivered",
    "mint_dispatch_id",
    "pending_deliveries",
    "queue_delivery",
    "rearm_delivery",
    "record_completion",
    "record_dispatch",
    "refund_delivery_attempt",
    "remote_media_completions",
    "request_dispatch_cancel",
    "restore_undelivered_dispatches",
    "running_dispatches",
    "running_dispatches_owned_by_turn",
    "set_dispatch_owner",
    "settle_if_cancel_unanswered",
    "settle_if_orphaned",
    "settle_unanswered_cancels",
    "settled_dispatches",
    "undeliverable_dispatches",
]

__layer__ = "lanes"

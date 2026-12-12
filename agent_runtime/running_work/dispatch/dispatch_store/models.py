"""The dispatch row's vocabulary and codec (a vocabulary/table module —
floor-exempt): states, delivery states, drop reasons, re-arm outcomes and their
wire error kinds, the text and media bounds, row ↔ dict, the media-map shape
check.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from typing import Any

from agent_runtime.vocabulary import bounded_text

__layer__ = "models"


_TABLE = "mission_chat_dispatches"


DELIVERY_PENDING = "pending"
DELIVERY_DELIVERED = "delivered"
DELIVERY_DROPPED = "dropped"

STATE_RUNNING = "running"
STATE_COMPLETED = "completed"
STATE_ERROR = "error"
STATE_UNKNOWN = "unknown"
#: Stopped on purpose — the operator's Stop on the turn that owned it, or a
#: direct ``cancel_work`` — before it produced a reply. Its own typed state,
#: not an ``error`` with a sentence inside, so a consumer can tell "it broke"
#: from "we stopped it" without parsing prose.
STATE_CANCELLED = "cancelled"

#: The states a dispatch can END in. ``running`` is the only non-terminal one;
#: everything else is a completion the sender is owed an answer about, including
#: ``error``, ``unknown`` and ``cancelled`` — "it failed", "nobody knows" and
#: "we stopped it" are results a waiting agent must receive, not rows to
#: quietly bury.
TERMINAL_STATES = (STATE_COMPLETED, STATE_ERROR, STATE_UNKNOWN, STATE_CANCELLED)

#: Terminal after this many delivery attempts. Counted when the chat send queue
#: STARTS the delivery's turn (:func:`~agent_runtime.running_work.dispatch.dispatch_store.delivery.begin_delivery_attempt`),
#: so a turn that kills the serve still burns one and the row converges instead
#: of being rerun at every boot.
MAX_DELIVERY_ATTEMPTS = 8


def delivery_client_message_id(dispatch_id: str) -> str:
    """The client message id of a dispatch's delivery send: its key in the chat send queue and
    in the turn journal, so a re-enqueued or rerun delivery converges on one turn."""

    return f"dispatch-delivery-{dispatch_id}"

#: Why the attempt cap gave up, recorded on the ROW and not only on the event.
#: One constant because the two must never drift: the Activity projection reads
#: the row and the operator reads the projection, so a reason that lives only in
#: the event log renders as the useless "undelivered".
DROP_REASON_ATTEMPT_CAP = "attempt_cap"

#: Gateway Stage 7 (R8). Why a cross-install dispatch gave up: every attempt to
#: reach the paired install was a TRANSPORT failure, so the target never
#: answered and never refused.
#:
#: **This is the one place Stage 7 knowingly departs from R8's wording, and the
#: departure is what makes the ruling keep its own promise.** R8 says an offline
#: target "converges to ``dropped``". ``dropped`` is a DELIVERY state and it
#: means *the sender was never told* — which is exactly backwards for this case,
#: because "the other machine is not answering" is the single most useful thing
#: the sending agent could be told, and a ``dropped`` row is indistinguishable
#: in the Activity panel from a dispatch that evaporated. So the attempts CAP is
#: R8's, unchanged and spelled from the same
#: :data:`MAX_DELIVERY_ATTEMPTS` constant rather than a second number, and what
#: it converges to is a terminal ``error`` completion carrying this reason —
#: which then travels the ordinary delivery lane and lands in the sender's chat.
#: R8's naming half is honoured on the row, in the ``dispatch.completed`` event
#: and in the sentence the sender reads.
REMOTE_UNREACHABLE_REASON = "peer_unreachable"

#: Prefix for the OTHER terminal give-up: the forge refused this row for a
#: DETERMINISTIC reason (a guard verdict — foreign root, unknown persona,
#: retired instance). Spelled ``forge_rejected:<error_kind>`` on the row, so the
#: Activity panel renders the actual verdict instead of ``attempt_cap`` — which
#: is what an operator saw for 40 seconds' worth of eight identical refusals.
DROP_REASON_FORGE_REJECTED = "forge_rejected"

#: Outcomes of :func:`rearm_delivery`. A verb refusing a row must be able to say
#: WHICH refusal it was, so these are values rather than a bare ``False``.
REARM_REARMED = "rearmed"
#: A PENDING row whose send was (re)put in its chat's send queue: a row armed
#: before deliveries rode the queue has no send there until an operator asks.
REARM_REQUEUED = "requeued"
REARM_NOT_FOUND = "not_found"
REARM_ALREADY_DELIVERED = "already_delivered"
REARM_NOT_DROPPED = "not_dropped"

#: The wire ``error_kind`` for each re-arm refusal, and for a store that could
#: not be read at all. Declared HERE, beside the outcomes they name, because
#: this module owns them — the CLI verb reads this table instead of re-spelling
#: the values, exactly as ``relay_policy`` and ``target_policy`` own theirs.
#: Registered for the record in
#: ``mission_chat_outcome.DELEGATED_ERROR_KIND_SOURCES``.
REARM_ERROR_KINDS = {
    REARM_NOT_FOUND: "dispatch_not_found",
    REARM_ALREADY_DELIVERED: "dispatch_already_delivered",
    REARM_NOT_DROPPED: "dispatch_not_dropped",
}
ERROR_KIND_DISPATCH_STORE_UNAVAILABLE = "dispatch_store_unavailable"

#: What :func:`~agent_runtime.running_work.dispatch.dispatch_store.delivery.rearm_delivery` answers for
#: each delivery state (rule 12: the three-arm ladder as a table). A DROPPED
#: row is re-armed and a PENDING one re-queued, both by putting its send in the
#: chat send queue; a delivered one refuses (the sender was told). A state not
#: listed answers :data:`REARM_NOT_DROPPED` — the refusal, never the write.
REARM_OUTCOME_BY_STATE: Mapping[str, str] = {
    DELIVERY_DELIVERED: REARM_ALREADY_DELIVERED,
    DELIVERY_PENDING: REARM_REQUEUED,
    DELIVERY_DROPPED: REARM_REARMED,
}

#: Bound on the stored ask/reply text. The reply bound matches the delivery lane's
#: ``dispatch_delivery.REPLY_LIMIT``; nothing downstream ever needs more, and the
#: store is not a transcript (the thread itself is, and the row points at it).
#: The two spellings are FENCED, not merely documented:
#: ``tests/agent_runtime/test_mirrored_constant_fences.py`` asserts they are
#: equal, because two bounds that disagree truncate one answer twice.
ASK_LIMIT = 4000
REPLY_LIMIT = 8000

_RETENTION_SECONDS = 7 * 24 * 60 * 60
_MAX_RETAINED_TERMINAL = 200


def mint_dispatch_id() -> str:
    """A dispatch handle. Short, opaque, and stable across processes."""

    return f"dispatch-{uuid.uuid4().hex[:12]}"


#: The ``turn_request_id`` a dispatch's turn carries: the sender stamps it on
#: the local child (``--client-message-id``) and on ``peer.agent_chat.execute``,
#: and the far install re-derives it from the dispatch id alone to answer
#: ``peer.agent_chat.cancel``. A wire contract between installs of different
#: builds, so the spelling never changes.
DISPATCH_TURN_REQUEST_PREFIX = "agent-dispatch-"


def dispatch_turn_request_id(dispatch_id: str) -> str:
    """The turn request id a dispatch's turn runs under — one derivation, three readers."""

    return f"{DISPATCH_TURN_REQUEST_PREFIX}{dispatch_id}"


def dispatch_id_of_turn_request(turn_request_id: Any) -> str:
    """The dispatch a turn runs for, from its ``turn_request_id`` — :func:`dispatch_turn_request_id`'s
    inverse, beside it so the spelling has one owner; ``""`` for any other turn.

    ``running_work`` stamps the request's turn row with ``parent_work_id: dispatch:<id>`` from this
    (RT-FU-AN-AGENT-REQUESTS-OWN-TURN-NAMES-ITS-REQUEST, review w1118a.58 D3), so no client parses
    the spelling."""

    text = str(turn_request_id or "").strip()
    if not text.startswith(DISPATCH_TURN_REQUEST_PREFIX):
        return ""
    return text[len(DISPATCH_TURN_REQUEST_PREFIX):].strip()


#: Bound on ONE completion's media map, and on the two strings each row carries.
#: The map arrives from ANOTHER INSTALL, so it is not merely large-by-accident
#: input, it is input a peer chooses — and this row is written into a database
#: this install reads on every media index. The mint on the far side is already
#: bounded (``media_handles.mint.MAX_REPLY_ARTIFACTS``); this is the same bound
#: enforced by the RECEIVER, because a bound only the sender applies is a bound.
MEDIA_MAP_LIMIT = 16
MEDIA_REFERENCE_LIMIT = 1024
MEDIA_HANDLE_LIMIT = 128


def _media_rows(media: Any) -> list[dict[str, Any]]:
    """Normalise a completion's media map into the four keys the row stores.

    Shape-checked and bounded HERE rather than trusted, because this is the
    door between a peer's answer and this install's durable store. Anything that
    is not a row of the right shape is dropped: a malformed entry is a picture
    that will not resolve, and keeping it would only move the failure to the
    fetch, where it reads as a server fault instead of as an absent handle.

    Semantic validation — is that handle well formed, is that extension in the
    image allowlist — is deliberately NOT here. ``media_handles`` owns those
    rules and re-applies them every time it folds a stored row into a scope
    (``remote_artifacts_from_completions``), so a store that learned them would
    be a second copy of a policy, free to disagree with the first.
    """

    if not isinstance(media, list):
        return []
    rows: list[dict[str, Any]] = []
    for entry in media:
        if len(rows) >= MEDIA_MAP_LIMIT:
            break
        if not isinstance(entry, dict):
            continue
        reference = bounded_text(entry.get("reference"), MEDIA_REFERENCE_LIMIT)
        handle = bounded_text(entry.get("handle"), MEDIA_HANDLE_LIMIT)
        if not reference or not handle:
            continue
        size = entry.get("size_bytes")
        rows.append(
            {
                "reference": reference,
                "handle": handle,
                "media_type": bounded_text(entry.get("media_type"), 120),
                "size_bytes": int(size)
                if isinstance(size, int) and not isinstance(size, bool)
                else 0,
            }
        )
    return rows


def _row_to_dict(row: tuple) -> dict[str, Any]:
    (
        dispatch_id,
        sender_session_id,
        sender_persona_id,
        target_persona,
        target_instance_id,
        target_session_id,
        title,
        ask,
        state,
        notify_operator,
        dispatched_at,
        completed_at,
        updated_at,
        result_json,
        delivery_state,
        delivery_attempts,
        delivered_at,
        owner_pid,
        owner_started_at,
        relay_chain_json,
        delivery_error,
        remote_install_id,
        parent_turn_id,
        started_at,
        cancel_requested,
        owner_group,
        cancel_requested_at,
        cancel_seen_at,
        supervisor_pid,
        supervisor_started_at,
        target_address,
        target_machine_name,
    ) = row
    try:
        result = json.loads(result_json) if result_json else None
    except Exception:
        result = None
    try:
        relay_chain = json.loads(relay_chain_json) if relay_chain_json else []
    except Exception:
        relay_chain = []
    return {
        "dispatch_id": dispatch_id,
        "sender_session_id": sender_session_id or "",
        "sender_persona_id": sender_persona_id or "",
        "target_persona": target_persona or "",
        "target_instance_id": target_instance_id or "",
        "target_session_id": target_session_id or "",
        "title": title or "",
        "ask": ask or "",
        "state": state or "",
        "notify_operator": bool(notify_operator),
        "dispatched_at": float(dispatched_at or 0.0),
        "completed_at": float(completed_at) if completed_at else None,
        "updated_at": float(updated_at or 0.0),
        # The turn that made this dispatch (its client message id), or "" for
        # a dispatch no turn owns; and when the child actually started, so the
        # wait behind the concurrency cap is visible as a wait.
        "parent_turn_id": parent_turn_id or "",
        "started_at": float(started_at) if started_at else None,
        "result": result,
        "delivery_state": delivery_state or DELIVERY_PENDING,
        "delivery_attempts": int(delivery_attempts or 0),
        "delivered_at": float(delivered_at) if delivered_at else None,
        "owner_pid": int(owner_pid) if owner_pid else None,
        "owner_started_at": int(owner_started_at) if owner_started_at else None,
        "relay_chain": relay_chain if isinstance(relay_chain, list) else [],
        "delivery_error": delivery_error or "",
        # Empty string, never None: "this dispatch is local" is a fact every row
        # carries, and a consumer that had to tell absent from empty would be
        # deciding what a row written before Stage 7 meant.
        "remote_install_id": remote_install_id or "",
        # D1.07 (owner ruling a). The durable cancel a process that does NOT
        # supervise this row leaves for the one that does: the reason, or "".
        "cancel_requested": cancel_requested or "",
        # D10 (review w1118a.55): the process group the child leads (its pid on POSIX),
        # or None for a child spawned without one; what a Stop after its supervisor is
        # gone may end. D11: when the cancel was asked, and when a supervisor took it.
        "owner_group": int(owner_group) if owner_group else None,
        "cancel_requested_at": float(cancel_requested_at) if cancel_requested_at else None,
        "cancel_seen_at": float(cancel_seen_at) if cancel_seen_at else None,
        # D12 (review w1118a.56): the serve supervising the child, or None (a row from
        # before the column, or one no supervisor has stamped yet).
        "supervisor_pid": int(supervisor_pid) if supervisor_pid else None,
        "supervisor_started_at": int(supervisor_started_at) if supervisor_started_at else None,
        # Where the request went, as of its send: the target instance's address ("" when the send named
        # no instance), and the paired machine's name ("" for a request on this machine).
        "target_address": target_address or "",
        "target_machine_name": target_machine_name or "",
    }


_SELECT = f"""SELECT dispatch_id, sender_session_id, sender_persona_id, target_persona,
                     target_instance_id, target_session_id, title, ask, state,
                     notify_operator, dispatched_at, completed_at, updated_at,
                     result_json, delivery_state, delivery_attempts, delivered_at,
                     owner_pid, owner_started_at, relay_chain_json, delivery_error,
                     remote_install_id, parent_turn_id, started_at, cancel_requested,
                     owner_group, cancel_requested_at, cancel_seen_at,
                     supervisor_pid, supervisor_started_at, target_address, target_machine_name
              FROM {_TABLE}"""

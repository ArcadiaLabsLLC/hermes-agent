"""The forge and the message it forges: provenance, the delivered block, idle gating, forge_delivery_turn, and the
dispatch-delivery push feed its ``announce_delivery`` publishes into (the serve subscribes connections to it)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Callable

from agent_runtime.chat_turn import run_mission_chat_turn
from agent_runtime.running_work.dispatch.dispatch_delivery.accounting import IdleProbe, _LAST_IDLE_PROBE
from agent_runtime.running_work.dispatch.dispatch_delivery.vocabulary import (
    IDLE_JOURNAL_INFLIGHT,
    IDLE_JOURNAL_UNREADABLE,
    IDLE_LEASE_BUSY_OWNED,
    IDLE_LEASE_BUSY_OWNERLESS,
    IDLE_LEASE_PROBE_ERROR,
    REPLY_LIMIT,
    DELIVERY_BLOCK_OPENER,
    DELIVERY_ERROR_HEADER,
    DELIVERY_NOTIFY_OPENER,
    DELIVERY_QUESTION_HEADER,
    DELIVERY_REPLY_HEADER,
    delivery_requested_by,
)
from agent_runtime.vocabulary import WorkspaceSubscriptions

__layer__ = "lanes"

DISPATCH_DELIVERIES_CHANGED_METHOD = "runtime.operator.channel.deliveries.changed"
DISPATCH_DELIVERY_WATCH_KEY = "operator_channels"
#: ``runtime.operator.channel.deliveries.changed`` (row
#: RT-PKG-ETERNIA-HEARS-WHEN-AN-OPERATOR-CHANNELS-DELIVERIES-CHANGE-WITHOUT-THE-FRAME): every agent's channel is
#: watched at once, under :data:`DISPATCH_DELIVERY_WATCH_KEY`; :func:`announce_delivery` is its one publisher.
DISPATCH_DELIVERY_SUBSCRIPTIONS = WorkspaceSubscriptions(DISPATCH_DELIVERIES_CHANGED_METHOD)


def format_elapsed(seconds: float) -> str:
    """Seconds as the delivered block's prose ("3m12s"); not :func:`clock.elapsed_ms`'s arithmetic."""

    seconds = int(max(0.0, seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m" if rest == 0 else f"{minutes}m{rest}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h" if minutes == 0 else f"{hours}h{minutes}m"


def dispatch_target_name(row: dict[str, Any]) -> str:
    """The name the dispatch's target is known by, or ``""`` when none resolves
    (fail-safe: see :func:`persona_assignments.persona_instance_display_name`).
    The typed delivery marker carries this beside the target thread."""

    from agent_runtime.agents import persona_instance_display_name

    return persona_instance_display_name(str(row.get("target_instance_id") or "")) or ""


def format_dispatch_delivery(row: dict[str, Any]) -> str:
    """The self-contained block a delivery turn carries.

    Modelled on ``process_registry._format_async_delegation`` and for the same
    reason: by the time this re-enters the conversation the sender may be deep
    in unrelated context and will not remember why the dispatch existed. So the
    block stands entirely on its own — who was asked, what they were asked, what
    came back, where the thread is, and how long it took — enough to either use
    the result or re-dispatch because the world moved on.
    """

    from agent_runtime.agents import persona_instance_display_name

    result = row.get("result") or {}
    status = str(row.get("state") or "unknown")
    reply = str(result.get("reply") or "")[:REPLY_LIMIT]
    error = str(result.get("error") or "")
    persona = str(row.get("target_persona") or "")
    instance = str(row.get("target_instance_id") or "")
    # WHO REPLIED, in the words an operator uses for them.
    #
    # The row records a persona id and an instance handle, and neither is what
    # anyone calls this agent: the block used to open with a bare dispatch id and
    # then say "You dispatched neko_supervisor_agent", so the sender's model and
    # the operator reading over its shoulder both had to map a handle back to a
    # teammate themselves (operator ruling, 2026-08-24).
    #
    # The resolution is fail-safe by construction — see
    # :func:`persona_assignments.persona_instance_display_name` — because THIS
    # function runs inside the forge, whose exceptions burn one of eight delivery
    # attempts. A name that will not resolve degrades to the id, never to a lost
    # delivery, and never to a guessed name.
    display_name = persona_instance_display_name(instance)
    # Most-to-least specific, and every tier is something the reader can act on:
    # the name they know, else the exact instance, else the persona, else the
    # honest placeholder the block has always used.
    target = display_name or persona or "the teammate"
    # The header's attribution segment. Omitted entirely when nothing identifies
    # the target, so a row that can name nobody keeps the exact header it has
    # always had rather than gaining an empty "reply from".
    attribution = ""
    if display_name:
        attribution = (
            f"reply from {display_name} ({instance})" if instance
            else f"reply from {display_name}"
        )
    elif instance or persona:
        attribution = f"reply from {instance or persona}"
    ask = str(row.get("ask") or "")
    dispatched_at = float(row.get("dispatched_at") or 0.0)
    completed_at = float(row.get("completed_at") or time.time())

    lines = [
        f"{DELIVERY_BLOCK_OPENER} — "
        + (f"{attribution} — " if attribution else "")
        + f"{row.get('dispatch_id')}]",
        (
            f"You dispatched {target} in the background earlier and kept working. "
            "They have finished; their answer is below. You may have moved on since "
            "then — use this, or re-dispatch if things have changed."
        ),
        "",
        # The name leads, but the persona id and the instance handle both stay:
        # a name is what a human reads and an id is what a tool call needs, and
        # the block is the sender's only copy of either. When no name resolved
        # this line is byte-identical to what it has always been.
        f"Dispatched to: {target}"
        + (f" — {persona}" if display_name and persona else "")
        + (f" ({instance})" if instance else ""),
    ]
    if dispatched_at:
        lines.append(
            "Dispatched: "
            + time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(dispatched_at))
            + f" ({format_elapsed(completed_at - dispatched_at)} ago)"
        )
    if ask:
        lines.append("")
        lines.append("What you asked them:")
        lines.append(ask[:2000])
    lines.append("")
    lines.append(f"Status: {status}")
    if row.get("target_session_id"):
        # Thread pointer, not a transcript: the full exchange lives there and
        # agent_chat_open / agent_chat_log_path can read it on demand.
        lines.append(
            f"Their thread: {row['target_session_id']} "
            "(agent_chat_open with this session_id to read the whole exchange)"
        )
    lines.append("")
    if reply:
        lines.append(DELIVERY_REPLY_HEADER)
        lines.append(reply)
    lines.extend(_clarify_lines(result.get("clarify_request"), target))
    lines.extend(_background_job_lines(result.get("background_jobs"), target))
    if error:
        lines.append(DELIVERY_ERROR_HEADER)
        lines.append(error[:600])
    if not reply and not error:
        # The generic line was the only one available before the supervisor
        # recorded WHY, and it left the sender to guess between two very
        # different situations: a teammate who answered with nothing, and an
        # answer that never made it back. Re-dispatching is right for one of
        # them and pointless for the other, so the block says which when it
        # knows and keeps the honest shrug when it does not.
        from agent_runtime.chat_turn import TurnVisibility

        visibility = TurnVisibility.from_dict((result or {}).get("visibility"))
        if visibility.is_silent:
            lines.append(f"No reply text — {visibility.describe()}.")
            lines.append(
                "Their turn ENDED IN SILENCE; the answer was not lost in transit, so "
                "re-dispatching runs the same turn again. Read the thread above."
            )
        else:
            lines.append(
                "They returned no reply text. Read the thread above, or re-dispatch."
            )
    if row.get("notify_operator"):
        lines.append("")
        lines.append(
            f"{DELIVERY_NOTIFY_OPENER} you flagged this dispatch to notify the operator. "
            "Tell them the result now, in this conversation, in your own words — what you "
            "asked for, what came back, and what you are doing about it."
        )
    return "\n".join(lines)


def _background_job_lines(jobs: Any, target: str) -> list[str]:
    """Background work the teammate's turn left running (RT-FU-A-HELPERS-BACKGROUND-JOB-DIES-WHEN-ITS-TURN-ENDS)."""

    rows = [job for job in (jobs or []) if isinstance(job, dict) and job.get("session_id")]
    if not rows:
        return []
    lines = ["", f"Still running after their turn ended ({len(rows)}):"]
    lines += [f"- {job['session_id']}: {str(job.get('command') or '')[:160]}" for job in rows]
    lines.append(
        f"It keeps running. When it finishes, {target} gets its result as a new message in their own "
        "thread and carries on from there; ask them for the outcome, or check it with agent_chat_open."
    )
    return lines


def _clarify_lines(clarify: Any, target: str) -> list[str]:
    """The teammate's structured question, the way a waited send returns it.

    A waited ``agent_chat_send`` hands the asker ``clarify_request`` with its
    ``clarify_token``; a background dispatch's delivery is the asker's only copy
    (RT-DISPATCH-DELIVERY-DROPS-CLARIFY), so the token, the choices and how to
    answer on it ride the block. No question → no lines.
    """

    if not isinstance(clarify, dict) or not clarify.get("question"):
        return []
    lines = ["", DELIVERY_QUESTION_HEADER, str(clarify["question"])]
    for choice in clarify.get("choices") or []:
        lines.append(f"  - {choice}")
    count = clarify.get("question_count")
    if isinstance(count, int) and count > 1:
        lines.append(f"({count} questions were asked; read their thread for the rest.)")
    token = clarify.get("clarify_token")
    if token:
        lines.append(f"clarify_token: {token}")
        lines.append(
            f"Answer {target} with agent_chat_send, passing clarify_token={token} and your "
            "answer as the message — the runtime puts it in the thread that asked."
        )
    else:
        lines.append(
            f"No clarify_token came back; answer {target} in their thread (the session_id above)."
        )
    return lines


# --------------------------------------------------------------------------
# idle gating
# --------------------------------------------------------------------------


def _probe_sender_idle(root_session_id: str) -> IdleProbe:
    """Whether the sender's chat root has a turn in flight, AND why not.

    Two independent signals, and BOTH are needed. The lease answers "is a turn
    holding this root right now" — but only while its holder is alive, so a
    turn whose executor died leaves the lease free while the journal still shows
    it in flight. The journal answers "does the record say a turn is running" —
    but it is written by whichever process ran the turn and lags a live
    acquisition. Trusting either one alone delivers into a thread that is mid-turn.

    Pure: it reads the same two sources in the same order and takes the same
    zero-timeout, release-immediately lease probe as before — no extra lock
    traffic. What is new is the typed reason on each way out, because four
    distinct causes collapsing into one silent ``False`` is exactly why the
    2026-08-11 stall could not be classified. The busy sub-reasons:

    * ``journal_inflight`` — a turn record says a turn is running.
    * ``journal_unreadable`` — the journal store itself could not be read
      (fail-closed: a delayed delivery costs nothing, a spliced one corrupts a
      conversation).
    * ``lease_busy_owned`` — the lease is held and the owner file names its
      holder. Normal contention.
    * ``lease_busy_ownerless`` — the lease is held and NO owner file is
      readable. Release order is unlink-owner-then-unlock, so one sample can be
      a releasing holder caught mid-window; REPEATS across consecutive passes
      are the stale-byte-range-lock fingerprint.
    * ``lease_probe_error`` — anything else the probe raised.
    """

    from agent_runtime.chat_turn import mission_chat_turn_records
    from agent_runtime.chat_turn import INFLIGHT_TURN_STATES
    from agent_runtime.persona_chat_continuity.lease import chat_root_lease_holder

    try:
        records = mission_chat_turn_records(session_id=root_session_id)
    except Exception as exc:
        # Cannot read the journal ⇒ cannot prove idle. Fail closed: a delayed
        # delivery costs nothing, a spliced one corrupts a conversation.
        return IdleProbe(False, IDLE_JOURNAL_UNREADABLE, repr(exc))
    for record in records or []:
        state = str((record or {}).get("state") or "")
        if state in INFLIGHT_TURN_STATES:
            return IdleProbe(
                False,
                IDLE_JOURNAL_INFLIGHT,
                f"client_message_id={(record or {}).get('client_message_id')!r} state={state}",
            )

    try:
        # The shared busy check: a zero-wait acquire, released at once. Holding it
        # across the forge would deadlock against the handler's own acquisition
        # of the same root.
        owner = chat_root_lease_holder(root_session_id, probe_owner="dispatch-delivery-probe")
    except Exception as exc:
        return IdleProbe(False, IDLE_LEASE_PROBE_ERROR, repr(exc))
    if owner is not None:
        # `owner` comes from `<stem>.owner.json`; empty means the lock is held
        # with no readable owner.
        if owner:
            return IdleProbe(False, IDLE_LEASE_BUSY_OWNED, f"owner={owner}")
        return IdleProbe(
            False, IDLE_LEASE_BUSY_OWNERLESS, "lease held with no readable owner file"
        )
    return IdleProbe.idle()


def _sender_is_idle(root_session_id: str) -> bool:
    """True when the sender's chat root has no turn in flight.

    THE DECISION — the default :attr:`DrainPolicy.sender_is_idle`, and the
    only idle answer a drain consults. Tests replace it by injecting a
    :class:`DrainPolicy`, never by patching this name. Accounting reads the
    stash below AFTER the fact; it never replaces this call (an injected
    decision leaves no stash, which accounting names ``unprobed``).
    """

    probe = _probe_sender_idle(root_session_id)
    _LAST_IDLE_PROBE.set(probe)  # A — accounting stash; see _record_sender_busy
    return probe.is_idle  # D — unchanged meaning, unchanged truth table


def _sender_persona(root_session_id: str) -> tuple[str, str] | None:
    """``(persona_id, persona_instance_id)`` that owns a chat root, or None.

    This is the POSITIVE OWNERSHIP proof a restored completion needs (#64484):
    a row recovered from a previous process names a chat root, and delivery only
    proceeds if that root still resolves to a real persona instance in THIS
    runtime. Absence of the instance is not "deliver anyway", it is "do not".

    The derivation itself lives in
    :func:`agent_runtime.agents.identity.persona_assignments.chat_session_owner_persona`, the
    runtime's ONE answer to "whose work is this" — shared with the running-work
    projection, which used to ship a null owner on every delegation row rather
    than reach for it. This name stays as the delivery lane's local vocabulary
    and must never grow a second derivation.
    """

    from agent_runtime.agents import chat_session_owner_persona

    return chat_session_owner_persona(root_session_id)


@dataclass(frozen=True)
class DrainPolicy:
    """The drain's two decision seams, injected — one object, not module globals.

    ``DispatchDeliveryLane`` and ``BackgroundDrain`` (and the ownership filter the
    background lane hands upstream) consult ONLY the policy they were built
    with, so a test passes a policy instead of patching a name in every module
    that happens to bind it (the retired ``patch_delivery_seam``, lane W3-B).
    The defaults are the real decisions.
    """

    sender_is_idle: Callable[[str], bool] = _sender_is_idle
    sender_persona: Callable[[str], tuple[str, str] | None] = _sender_persona


#: The production policy: the real idle probe and the real ownership proof.
DEFAULT_DRAIN_POLICY = DrainPolicy()


# --------------------------------------------------------------------------
# the forge
# --------------------------------------------------------------------------


def delivery_turn_args(
    *,
    root_session_id: str,
    persona_id: str,
    persona_instance_id: str,
    message: str,
    client_message_id: str,
    dispatch_id: str = "",
    notify_operator: bool = False,
    state: str | None = None,
    max_seconds: float | None = None,
    target_session_id: str | None = None,
    target_name: str | None = None,
) -> dict[str, Any]:
    """The mission-chat turn arguments one delivery runs with: the forge's, and the chat send
    queue's dispatch lane's (:class:`~agent_runtime.running_work.dispatch.dispatch_delivery.drain.DispatchDeliveryLane`)."""

    from agent_runtime.store import mission_chat_default_max_seconds

    return dict(
        persona_id=persona_id,
        persona_instance_id=persona_instance_id,
        session_id=root_session_id,
        clarify_token=None,
        # NEVER a fresh thread: the delivery belongs in the conversation the
        # dispatch was sent from, which is the whole point of delivering it.
        new_session=False,
        task_id=None,
        goal_id=None,
        title=None,
        message=message,
        provider=None,
        model=None,
        use_agent_default=False,
        surface_prompt="",
        intent_hint="chat",
        # Structured provenance: the handler decodes this into the typed marker
        # the persisted user row carries, which is the ONLY reason a consumer
        # can tell a delivered result from something the operator typed.
        requested_by=delivery_requested_by(
            dispatch_id,
            notify_operator=notify_operator,
            state=state,
            target_session_id=target_session_id,
            target_name=target_name,
        ),
        client_message_id=client_message_id,
        stream=False,
        max_seconds=float(max_seconds or mission_chat_default_max_seconds()),
        json=True,
        requested_by_session=root_session_id,
        # A delivery is a NEW CHAIN ROOT: it is not a hop of the original relay
        # (that chain ended when the target answered), and giving it the old
        # chain would make the sender's own follow-up sends look like depth-3
        # hops of a conversation that is already over.
        relay_chain=[],
        relay_deadline_epoch=None,
    )


def forge_delivery_turn(**fields: Any) -> tuple[bool, dict[str, Any] | None]:
    """Run one delivery as a real mission-chat turn. Returns ``(ok, payload)``.

    *fields* are :func:`delivery_turn_args`'s. Goes through the mission-chat turn door
    (:mod:`agent_runtime.chat_turn.engine.mission_chat_door`), which the CLI binds to the canonical handler at
    plugin registration and at serve boot; the door takes the payload off the handler's
    ``payload_sink`` seam, so nothing is printed into the serve frame protocol. An unbound door
    raises ``MissionChatDoorUnbound`` — a forge exception, which the caller records as
    ``forge_failed:exception`` and retries within its budget.
    """

    args = SimpleNamespace(**delivery_turn_args(**fields))
    try:
        exit_code, payload = run_mission_chat_turn(args)
    finally:
        # The delivery row is durable once the turn returns, failed or not; a refused turn may still
        # have written it, so the readers re-ask either way.
        announce_delivery(args.session_id, args.persona_instance_id, str(fields.get("dispatch_id") or ""))
    ok = exit_code == 0 and bool((payload or {}).get("ok"))
    return ok, payload


def announce_delivery(session_id: str, persona_instance_id: str, dispatch_id: str) -> int:
    """``runtime.operator.channel.deliveries.changed {session_id, persona_instance_id, dispatch_id}`` to the
    connections watching the operator channels: the chat's ``dispatch_deliveries`` (its rows' delivery
    markers, ``persona_chat_history.deliveries``) may have gained this one. Ids only; never raises.

    Here because every delivery row is written by a turn a delivery runs (the chat send queue's
    dispatch lane, the background drain and the gateway's answered-clarify lane, the last two through
    this forge); the dispatch store's own writes change no chat row, so they send nothing."""

    if not DISPATCH_DELIVERY_SUBSCRIPTIONS.has_subscribers():
        return 0
    # MUTATION: return 0 here and test_a_forged_delivery_pushes_one_notice_to_a_watcher reddens.
    return DISPATCH_DELIVERY_SUBSCRIPTIONS.publish(DISPATCH_DELIVERY_WATCH_KEY, {
        "session_id": _id_or_none(session_id),
        "persona_instance_id": _id_or_none(persona_instance_id),
        "dispatch_id": _id_or_none(dispatch_id),
    })


def _id_or_none(value: str | None) -> str | None:
    return str(value) if value else None

"""A delivery turn: a message the harness puts in an agent's own chat on its behalf, and how a reader finds it.

The delivery turn's arguments and the forge that runs one (a request's reply, a gateway-claimed completion, a
Lens episode), the reply block a request's answer is written as, the ``harness-delivery`` provenance marker and the
reader that splits the block for a person.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

from agent_runtime.running_work.dispatch.relay_policy import (
    DELIVERY_BLOCK_OPENER,
    DELIVERY_ERROR_HEADER,
    DELIVERY_NOTIFY_OPENER,
    DELIVERY_QUESTION_HEADER,
    DELIVERY_REPLY_HEADER,
    REPLY_LIMIT,
    delivery_requested_by,
)

__layer__ = "lanes"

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
    # function runs as a request settles. A name that will not resolve degrades to
    # the id, never to a lost delivery, and never to a guessed name.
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
        # agent_chat_open can read it on demand.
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

    rows = [job for job in (jobs if isinstance(jobs, list) else ()) if isinstance(job, dict) and job.get("session_id")]
    if not rows:
        return []
    lines = ["", f"Still running after their turn ended ({len(rows)}):"]
    lines += [f"- {job['session_id']}: {str(job.get('command') or '')[:160]}"
              # MUTATION: say it of no job and the asker waits for the end of one that reports to nobody.
              + ("" if job.get("reports", True) else " (nobody is told when it ends)") for job in rows]
    lines.append(
        f"When such work ends, {target} gets its result as a new message in their own thread, and you do not: ask them "
        "for the outcome, or read their thread. If Hermes stops or restarts first, it is stopped too and may never report."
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
        # Never as ``clarify_token: <id>``: the secret scrubbers cut a ``…_token`` assignment, and the asker needs it whole.
        # MUTATION: write it so and test_a_question_asked_back_is_answered_in_its_thread's asker reads ``dispat...1d03``.
        lines.append(f"The id of their question: {token}")
        lines.append(
            f"Answer {target} with agent_chat_send: give that id as clarify_token and your "
            "answer as the message — the runtime puts it in the thread that asked."
        )
    else:
        lines.append(
            f"No clarify_token came back; answer {target} in their thread (the session_id above)."
        )
    return lines


def sender_persona(root_session_id: str) -> tuple[str, str] | None:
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
    """The mission-chat turn arguments one delivery runs with: the forge's, and a request's queued reply
    (``agent_chat_dispatch.local.send_reply``)."""

    from agent_runtime.runtime_config import mission_chat_default_max_seconds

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
    (:mod:`agent_runtime.chat_turn.engine.mission_chat_door`), which runs the chat-turn pipeline's canonical
    handler; the door takes the payload off the handler's ``payload_sink`` seam, so nothing is printed
    into the serve frame protocol. A turn that raises raises to the caller.
    """

    from agent_runtime.chat_turn import TurnRequest, run_mission_chat_turn

    args = SimpleNamespace(**delivery_turn_args(**fields))
    # A forged delivery turn has no serve request of its own.
    exit_code, payload = run_mission_chat_turn(args, request=TurnRequest.unserved())
    ok = exit_code == 0 and bool((payload or {}).get("ok"))
    return ok, payload

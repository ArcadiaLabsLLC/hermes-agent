"""The ONE write path for a persona chat row: redaction, operator/assistant appends, mirror, token counts.

Separate because every chat message persists through ``_persist_persona_chat_row``
(rule 13: one write path per state).
"""

from __future__ import annotations

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.messages import NewMessage, TranscriptRead, TranscriptView

import json
import logging
import os
from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text
from agent_runtime.vocabulary import positive_int
from agent_runtime.vocabulary import PERSONA_INSTANCE_ID_PREFIX, safe_assignment_text, safe_assignment_token
from agent_runtime.agents import chat_session_held_by
from agent_runtime.chats import (
    persona_chat_persistence_failed as _persona_chat_persistence_failed,
)
from agent_runtime.chats import persona_chat_native_tip

__layer__ = "lanes"
__all__ = [
    "CUT_OFF_TOOL_RESULT",
    "_chat_turn_tool_names",
    "_mirror_persona_chat_message",
    "_persona_chat_existing_turn",
    "_persona_chat_fault_injection",
    "_resolve_relay_sender_marker",
    "close_cut_off_transcript",
    "stored_step_row_id",
    "stored_turn_row_ids",
]

logger = logging.getLogger(__name__)


def _persona_chat_fault_injection(boundary: str) -> None:
    """Named live-proof seam; inert unless the exact boundary is requested."""

    requested = str(os.environ.get("HERMES_PERSONA_CHAT_FAULT_INJECTION", "")).strip()
    if requested == boundary:
        raise RuntimeError(f"injected persona chat fault at {boundary}")


def _chat_turn_tool_names(elements) -> list[str]:
    """Tool names this turn actually ran, in emitter order.

    Feeds the synthesized budget-exhausted summary: when not even the final
    checkpoint call fits, the operator still gets an honest account of what DID
    execute instead of a blank blocked turn.
    """

    names: list[str] = []
    for element in elements or ():
        if not isinstance(element, dict) or element.get("kind") != "tool":
            continue
        name = safe_assignment_token(element.get("name"))
        if name:
            names.append(name)
    return names


def _persona_chat_existing_turn(
    *,
    session_db,
    session_id: str | None,
    client_message_id: str | None,
) -> dict[str, object]:
    """This id's operator row and its REPLY row, as SessionDB holds them.

    ``assistant`` is the turn's final answer only: an assistant row that asks
    for tools (``tool_calls``, ``finish_reason: tool_calls``) is a step of the
    turn, not its reply. Counting one made every reader of this answer treat a
    turn whose executor died between a tool result and the next model call as
    answered -- the resend recovery settled it ``projected`` with an empty reply
    and the operator got silence (2026-10-02, three QA turns that each ended in
    a serve restart after a launcher_qa launch tool). With no final row the
    journal keeps its in-flight state and the resend gets the typed
    outcome-unknown refusal instead.
    """

    if session_db is None or not session_id or not client_message_id:
        return {}
    try:
        active_session_id = persona_chat_native_tip(session_db, session_id)
        # Model replay repairs adjacent assistant rows. That can conceal a second
        # reply or collapse two requests. Read stored display identities instead.
        messages = transcript_rows(session_db, active_session_id,
                                   TranscriptRead(view=TranscriptView.DISPLAY, include_lineage=True))
    except Exception:
        return {}
    return _turn_rows_in(messages, client_message_id)


def _turn_rows_in(messages, client_message_id: str) -> dict[str, object]:
    """:func:`_persona_chat_existing_turn`'s answer over rows already read: ``operator`` and ``assistant``."""

    from agent_runtime.chats import logical_persona_chat_client_message_id

    result: dict[str, object] = {}
    for item in messages or []:
        if not isinstance(item, dict):
            continue
        message_id = item.get("platform_message_id") or item.get("message_id")
        role = str(item.get("role") or "").strip().lower()
        if role == "user" and message_id == client_message_id:
            result.setdefault("operator", item)
        elif (role == "assistant" and not _is_tool_step(item) and not _is_failed_turn_boundary(item)
              and logical_persona_chat_client_message_id(message_id) == client_message_id):
            if "assistant" in result:
                # Recovery must still see that the provider answered. Never infer placement by order.
                result["ambiguous"] = True
            result["assistant"] = item
    return result


def stored_turn_row_ids(messages, client_message_id: str | None, *, session_db=None, session_id=None) -> dict[str, str]:
    """The ids the history read gives this turn's stored rows (``curation_state.stored_row_id``), as
    ``{person_row_id, reply_row_id}``, each absent when its row is not stored
    (RT-FU-EVERY-LIVE-CHAT-EVENT-NAMES-THE-STORED-ROW-IT-BECOMES): the live frames name the rows a reload draws."""

    from agent_runtime.chats import stored_row_id

    if not client_message_id:
        return {}
    rows = (_persona_chat_existing_turn(session_db=session_db, session_id=session_id,
                                       client_message_id=client_message_id)
            if session_db is not None else _turn_rows_in(messages, client_message_id))
    reply = None if rows.get("ambiguous") else rows.get("assistant")
    named = (("person_row_id", rows.get("operator")), ("reply_row_id", reply))
    return {key: row_id for key, row in named if isinstance(row, dict) and (row_id := stored_row_id(row))}


#: How many of the session's newest rows the step lookup reads: the tool-call row is flushed just
#: before its tools start, so it is the newest assistant row then; parallel results follow it.
_STEP_ROW_WINDOW = 16


def stored_step_row_id(session_db, session_id: str | None, tool_call_id: str | None) -> str | None:
    """The id the history read gives the stored assistant row that asked for ``tool_call_id``
    (``curation_state.stored_row_id``), else ``None``.

    The core flushes a tool-call row before its tools run, so when a tool starts, the words the turn
    said before it are already that row (RT-FU-A-RUNNING-TURNS-STORED-SAID-THINGS-CARRY-THEIR-ELEMENT-ID):
    the live segment ending there names it, as ``turn.end`` names the reply's row."""

    from agent_runtime.chats import stored_row_id

    if session_db is None or not session_id or not tool_call_id:
        return None
    try:
        rows = transcript_rows(session_db, session_id, TranscriptRead(limit=_STEP_ROW_WINDOW, latest=True))
    except Exception:
        logger.debug("step row lookup failed for %s", session_id, exc_info=True)
        return None
    for row in reversed(rows or ()):
        if str(row.get("role") or "") != "assistant":
            continue
        calls = row.get("tool_calls")
        if isinstance(calls, str):
            try:
                calls = json.loads(calls)
            except ValueError:
                continue
        if any(isinstance(call, dict) and call.get("id") == tool_call_id for call in calls or ()):
            return stored_row_id(row)
    return None


def _is_failed_turn_boundary(message: dict) -> bool:
    """Is this the core's failed-turn boundary row ("Your request was not processed…"), not a reply?

    The core closes a failed turn's tail with a Hermes-authored notice (``display_kind: failed_turn``,
    ``agent.turn_failure_copy``) — a transcript boundary, never the model's answer. Counted as the reply,
    a resend of a provider-refused turn's id walked the journal ``provider_refused`` -> ``projected`` with
    that sentence as ``stored_reply``: the resend was answered "not processed" instead of its refusal, and
    the reopened chat lost the row's kind and ``error_surface``
    (RT-FAILED-TURN-ROW-LOSES-ITS-SURFACE-ONCE-THE-TURN-SETTLES).
    """

    from agent.turn_failure_copy import FAILED_TURN_DISPLAY_KIND, untyped_failed_turn_display_kind

    # MUTATION: return False here and test_a_refused_turns_resend_keeps_its_refusal reds.
    return message.get("display_kind") == FAILED_TURN_DISPLAY_KIND or (
        untyped_failed_turn_display_kind(message.get("role"), message.get("content")) is not None
    )


def _is_tool_step(message: dict) -> bool:
    """Does this assistant row ask for tools (a step of the turn, not its reply)?"""

    return bool(message.get("tool_calls")) or (
        str(message.get("finish_reason") or "").strip().lower() == "tool_calls"
    )


def _resolve_relay_sender_marker(
    requested_by,
    *,
    instance_store,
    relay_chain_in,
) -> str | None:
    """Resolve an incoming message's ORIGIN into a finish_reason marker.

    This is the one site that decides what the persisted user row is typed
    with, so both non-operator origins resolve here rather than in two places
    that could disagree about the same column:

    * ``requested_by = "harness-delivery:<dispatch>:<flag>"`` — a dispatch
      delivery the harness forged into the sender's own thread. Checked FIRST
      because it is an exact-prefix machine provenance, and because a delivery
      is not a relay: no agent sent it and there is no sending persona to name.
    * ``requested_by = "lens-episode:<episode_id>:<monitor_id>"`` — an Eternia
      Lens Episode's forged turn (``agent_runtime.lens.trigger``). Checked right
      after the delivery prefix, for the same reason: exact-prefix machine
      provenance, no sending persona.
    * ``requested_by = "agent:<caller session id>"`` — an ``agent_chat_send``
      relay (set by tools/agent_chat_tool.py from the CALLER's session).
      Resolution is tiered most-to-least specific; each tier is a deliberate
      source of truth and the bare ``relay_from::`` marker is the honest
      unknown, never a guessed operator.

    Operator / CLI / coordinator sends match neither, and must persist
    byte-identically to today (this returns ``None`` for them → no marker).

    The name is kept for the AST gate that pins ``_cmd_mission_chat_message``
    to this single call site.
    """
    from agent_runtime.running_work import (
        build_harness_delivery_marker,
        build_lens_episode_marker,
        parse_delivery_requested_by,
    )

    delivery = parse_delivery_requested_by(requested_by)
    if delivery is not None:
        return build_harness_delivery_marker(
            delivery.dispatch_id,
            delivery.notify_operator,
            delivery.state,
            delivery.target_session_id,
            delivery.target_name,
        )
    from agent_runtime.lens import parse_lens_requested_by

    lens = parse_lens_requested_by(requested_by)
    if lens is not None:
        return build_lens_episode_marker(lens.episode_id)
    if not isinstance(requested_by, str) or not requested_by.startswith("agent:"):
        return None
    token = requested_by[len("agent:"):].strip()
    if not token:
        return None

    from agent_runtime.running_work import relay_policy

    persona_id: str | None = None
    instance_id: str | None = None
    instances = instance_store.list_all()
    by_id = {instance.id: instance for instance in instances}

    # Tier 1 — the caller session is a minted chat session; its exact-mint owner
    # is the sending instance (sibling-safe: personainst_<p>_agent_2 survives).
    # Resolve the persona from the store row, never by string-parsing the
    # instance id (placement suffixes make that fragile).
    # The instance HOLDING the chat now: a chat moved to another instance of its
    # agent (``persona_chat_move``) speaks for the instance it moved to.
    owner = chat_session_held_by(token)
    if owner and owner in by_id:
        instance_id = owner
        persona_id = safe_assignment_token(by_id[owner].persona_id) or None
    elif owner and owner.startswith(PERSONA_INSTANCE_ID_PREFIX):
        # A real instance handle whose row is absent from this snapshot (e.g.
        # reaped): keep the instance identity, leave the persona honestly
        # unknown rather than guessing.
        instance_id = owner

    # Tier 2 — task-lane callers: the caller session is the instance's bound
    # session, not a chat-shaped id. S56 removed the ``active_worker_session_id``
    # candidate with the worker store that was its only writer.
    if instance_id is None and persona_id is None:
        for instance in instances:
            candidates = {
                safe_assignment_text(instance.default_chat_session_id, limit=200),
            }
            if token in candidates:
                instance_id = instance.id
                persona_id = safe_assignment_token(instance.persona_id) or None
                break

    # Tier 3 — persona-level fallback: the immediate caller is the LAST entry of
    # the pre-target-append relay chain (canonical persona id; no instance).
    if instance_id is None and persona_id is None and relay_chain_in:
        persona_id = relay_chain_in[-1] or None

    # Tier 4 — nothing resolved → the honest bare marker relay_from::.
    return relay_policy.build_relay_sender_marker(persona_id, instance_id)


def _append_persona_operator_turn(
    *,
    session_db,
    session_id: str,
    message: str,
    client_message_id: str | None = None,
    skip_if_present: bool = False,
    relay_marker: str | None = None,
    required: bool = False,
) -> bool:
    if session_db is None or not session_id:
        return _persona_chat_persistence_failed(
            "operator_append", None, required=required
        )
    if skip_if_present:
        return True
    safe_message = redact_persona_chat_text(message)
    if not safe_message:
        return True
    return _persist_persona_chat_row(
        session_db=session_db,
        session_id=session_id,
        role="user",
        text=safe_message,
        client_message_id=safe_assignment_text(client_message_id, limit=200) or None,
        # Relayed incoming rows carry the sending agent's identity here (the
        # pre_trace_ack typed-marker-in-finish_reason precedent); operator/CLI
        # sends pass relay_marker=None → finish_reason stays None, unchanged.
        relay_marker=relay_marker,
        step="operator_append",
        required=required,
    )


def _append_persona_assistant_text(
    *,
    session_db,
    session_id: str,
    text: str,
    client_message_id: str | None = None,
    required: bool = False,
) -> bool:
    # C8: the ONLY assistant rows this writes are real recorded replies. The
    # pre-trace ack lane that used to inject a canned assistant row here (with
    # a finish_reason marker the projections then had to suppress) is retired —
    # acks are a presentation-only `turn.ack` v2 stream frame now (see
    # ChatProtocolV2Emitter.ack). Pre-C8 ack rows persisted before this change
    # stay in SessionDB (archive-never-delete) and keep their typed kind on the
    # read side.
    if session_db is None or not session_id:
        return _persona_chat_persistence_failed(
            "assistant_append", None, required=required
        )
    safe = redact_persona_chat_text(text)
    if not safe:
        return True
    safe_client_message_id = safe_assignment_text(client_message_id, limit=200)
    if _persona_chat_existing_turn(
        session_db=session_db,
        session_id=session_id,
        client_message_id=safe_client_message_id,
    ).get("assistant"):
        return True
    return _persist_persona_chat_row(
        session_db=session_db,
        session_id=session_id,
        role="assistant",
        text=safe,
        client_message_id=safe_client_message_id or None,
        step="assistant_append",
        required=required,
    )


def _persist_persona_chat_row(
    *,
    session_db,
    session_id: str,
    role: str,
    text: str,
    client_message_id: str | None,
    step: str,
    required: bool,
    relay_marker: str | None = None,
) -> bool:
    """THE explicit-append seam for persona-chat rows.

    Both ``_append_persona_operator_turn`` and ``_append_persona_assistant_text``
    funnel their ``session_db.append_message`` through here, and the write is
    wrapped in ``mirrored_persona_chat_append`` so the SessionDB row and its
    live-log line can never drift apart — one write, one mirror, no hook
    copy-pasted per call site.

    The mirror is bound by a CONTEXT MANAGER rather than by a trailing call on
    purpose. The first cut hooked append sites by convention and immediately
    missed one (``agent_runtime.continuity.return_summary_to_parent_session``,
    the child return-summary lane), so its rows never reached the live log. A
    seam a new append site has to *wrap* is the version of that rule a reviewer
    can actually check.

    The mission-chat lane does not come through here: since native session
    continuity landed it no longer appends the operator/assistant rows itself
    (the runtime persists them with the turn — see
    ``profile_runner.stage_persona_chat_user_row_marker``), so it mirrors from
    its own two known points via ``_mirror_persona_chat_message``.

    KEPT DELIBERATELY — do not re-propose this as dead code
    -------------------------------------------------------
    The 2026-08-18 dead-code audit (NEW-1) proposed reaping this function and
    the two ``_append_*`` writers above it as a "test-only-alive island": zero
    production callers, ~184 lines, ~250 test lines with them. The census is
    RIGHT and the conclusion was REFUSED on 2026-08-19. Reasons, so the next
    sweep does not spend the same hours:

    * **Zero callers is a phase, not a verdict, for a chokepoint.** This is not
      an orphan that lost its lane — it is the door the lane goes through, and
      the lane is currently entering by another route (native continuity). The
      explicit-append route is still reachable and still used: the relay lane
      drives ``_append_persona_operator_turn(relay_marker=)``, whose wire
      behaviour broke silently for eleven days once already.
    * **Deleting it deletes five enforcement points, not one function.**
      Redaction, the assistant-row idempotency check,
      the mirror binding, the typed ``PersonaChatPersistenceError`` reporting,
      and the ``required=`` raise-or-degrade split. The next explicit append
      would hand-roll all five — which is exactly the failure this seam's
      SHAPE already records: the first cut hooked append sites by convention
      and immediately missed one.
    * **A seam whose only current exercise is a test is under-used, not dead.**
      The honest fix is to give it an executable contract rather than to remove
      it, which is what ``tests/hermes_cli/test_persona_chat_append_seam.py``
      now does.

    The real open question is an OPERATOR one, recorded rather than answered:
    is the explicit-append lane coming back (relay / CLI sends), or should the
    persona-chat write path be declared native-only? If the latter, this goes —
    but deliberately, with its five guarantees re-homed, not as a line-count
    reap.
    """

    from agent_runtime.chats import mirrored_persona_chat_append

    try:
        with mirrored_persona_chat_append(
            session_db=session_db,
            session_id=session_id,
            role=role,
            text=text,
            client_message_id=client_message_id,
            relay_marker=relay_marker,
        ):
            session_db.messages.append(
                session_id,
                NewMessage(
                    role=role, content=text, finish_reason=relay_marker, platform_message_id=client_message_id
                ),
            )
    except Exception as exc:
        return _persona_chat_persistence_failed(step, exc, required=required)
    return True


def _mirror_persona_chat_message(
    *,
    session_db=None,
    session_id: str,
    role: str,
    text: str,
    client_message_id: str | None = None,
    turn_id: str | None = None,
    relay_marker: str | None = None,
) -> None:
    """Mirror ONE persisted persona-chat message into the live chat log.

    The mission-chat lane's hook (the explicit-append lanes use the
    ``mirrored_persona_chat_append`` seam instead). The text handed in has
    ALREADY crossed the ``redact_persona_chat_text`` write boundary, so the
    mirror is redaction-safe by construction; the mirror re-runs the shared
    secret rule anyway, because "the caller already did it" is exactly how a
    redaction boundary rots.

    Best effort by contract: the mirror is a regenerable convenience artifact
    (``agent_runtime/chats/live_log/chat_live_log/``), and a mirror failure must never take
    down a chat turn whose transcript is already durable. Failures are counted
    inside the mirror module rather than swallowed anonymously.

    Function-local import, like the rest of this file.
    """

    try:
        from agent_runtime.chats import record_chat_message

        record_chat_message(
            session_id=session_id,
            role=role,
            text=text,
            turn_id=turn_id,
            client_message_id=client_message_id,
            relay_marker=relay_marker,
            session_db=session_db,
        )
    except Exception:
        return
    return


def _update_persona_chat_token_counts(*, session_db, session_id: str, result) -> None:
    """Record this turn's canonical token usage onto the bound chat session —
    SCRATCH-SESSION LANES ONLY.

    Valid only where the runtime ran with an ephemeral scratch session
    (``mission_chat_reply(session_id=None)``, e.g. the assignment relay lane):
    there ``conversation_loop``'s per-call token writes land on the throwaway
    scratch row, so this explicit post-turn write is the sole writer of the
    bound session the Launcher reads.

    It must NEVER run on the native-continuity chat lane, where the runtime is
    bound to the real chat session (``session_id=active_session_id`` with
    ``persist_agent_session=True``): the per-call runtime writes already land on
    the bound row, and stacking this turn-total write on top double-counts every
    counter at exactly 2x (the 2026-07 "in 20,208 for a bare hi" Runtime-card
    bug). One lane, one usage writer.

    It forwards the COMPLETE canonical usage (cache reads/writes and reasoning,
    not just input/output). ``input_tokens`` is already the uncached, full-price
    remainder; the cache buckets are what let the Launcher tell a warm cache from
    a cold one being re-billed at full rate. Dropping them here was the reason the
    bound session always reported zero cache — keep this write canonical so no
    lossy subset can silently diverge again.
    """
    if session_db is None or not session_id or result is None:
        return
    input_tokens = positive_int(getattr(result, "input_tokens", None), default=0)
    output_tokens = positive_int(getattr(result, "output_tokens", None), default=0)
    cache_read_tokens = positive_int(getattr(result, "cache_read_tokens", None), default=0)
    cache_write_tokens = positive_int(getattr(result, "cache_write_tokens", None), default=0)
    reasoning_tokens = positive_int(getattr(result, "reasoning_tokens", None), default=0)
    api_calls = positive_int(getattr(result, "api_calls", None), default=0)
    if (
        input_tokens == 0
        and output_tokens == 0
        and cache_read_tokens == 0
        and cache_write_tokens == 0
        and reasoning_tokens == 0
        and api_calls == 0
    ):
        return
    try:
        from agent_runtime.upstream_doors import session_store
        from persistence.conversation.usage import BillingRoute, TokenCounts, UsageDelta

        model = getattr(result, "model", None)
        session_store(session_db).usage.queue_usage(session_id, UsageDelta(
            tokens=TokenCounts(input_tokens=input_tokens, output_tokens=output_tokens,
                               cache_read_tokens=cache_read_tokens, cache_write_tokens=cache_write_tokens,
                               reasoning_tokens=reasoning_tokens),
            api_call_count=api_calls,
            route=BillingRoute(model=model) if model is not None else None,
        ))
    except Exception:
        return


def close_cut_off_transcript(session_db, root_session_id: str, *, tool_result: str | None = None) -> bool:
    """Close a cut-off turn in the chat's transcript, so the next message is a turn of its own.

    RT-FU-A-QUEUED-MESSAGE-RUN-AFTER-A-RESTART-IS-ANSWERED-AS-ITSELF (review w1118a.58 D9). A serve
    stopped mid-turn leaves the turn's user message (and any tool rows) with no reply. The journal
    record is flipped ``interrupted`` above, but the transcript still ends on that user message, so
    the next message — a send queued behind the cut-off turn — reached the model merged into it by
    upstream's alternation repair and was answered as the cut-off message. This appends the
    row upstream itself appends when its own interrupt cuts a turn
    (``agent_runtime_helpers_placeholders.hidden_interrupt_placeholder_row``: hidden in transcripts,
    a neutral label on the wire), after a result for each tool call the turn left unanswered
    (:func:`_closing_rows`); upstream's repair is not touched.

    ``session_db`` is the next turn's own, open for writing. Called at that turn's start, under the root's lease (no live executor), only after its
    start flipped a dead turn ``interrupted`` (``chat_turn_commit.stream.interrupt_dead_turns``).
    A transcript that already ends on a reply is left as it is. Best-effort: ``False`` when
    nothing was written, never a raise into the turn.
    """

    from agent.agent_runtime_helpers_placeholders import hidden_interrupt_placeholder_row

    try:
        tip = persona_chat_native_tip(session_db, root_session_id)
        rows = _closing_rows(transcript_rows(session_db, tip, TranscriptRead(limit=CUT_OFF_TAIL_ROWS, latest=True)), hidden_interrupt_placeholder_row(),
                             tool_result=tool_result or CUT_OFF_TOOL_RESULT)
        for row in rows:
            session_db.messages.append(tip, NewMessage.from_live(row))
        return bool(rows)
    except Exception:
        logger.warning("cut-off turn on %s: transcript not closed", root_session_id, exc_info=True)
        return False


#: How many of the transcript's newest rows the closing read looks at: the cut-off turn's tail
#: (its last assistant row and the tool results after it) is far shorter.
CUT_OFF_TAIL_ROWS = 64
#: The result a cut-off turn's unanswered tool call is closed with: a structural label, like
#: upstream's interrupt placeholder, never prose a model would echo.
CUT_OFF_TOOL_RESULT = "[interrupt: the runtime restarted before this tool returned]"


def _closing_rows(tail: list[dict], placeholder: dict, *, tool_result: str = CUT_OFF_TOOL_RESULT) -> list[dict]:
    """The rows that close a transcript whose newest rows are ``tail`` (oldest first); ``[]`` when it is closed.

    Seen live 2026-11-20 (w1118a-hrun): a turn cut while its tool ran ends on an assistant row whose
    ``tool_calls`` no result answers; upstream's repair prunes the calls, drops the empty row, and
    the next user message merged into the cut-off one again. So each unanswered call gets a result
    first, then the hidden assistant row closes the turn. A tail that ends on a reply (an assistant
    row without calls) is closed already.
    """

    from agent.message_sanitization import coalesce_tool_call_id

    answered: set[str] = set()
    for row in reversed(tail):
        role = row.get("role")
        if role == "tool":
            answered.add(str(row.get("tool_call_id") or ""))
            continue
        if role != "assistant":
            break
        calls = row.get("tool_calls") or []
        if not calls and not answered:
            return []
        results = []
        for call in calls:
            call_id = coalesce_tool_call_id(call) or ""
            if call_id and call_id not in answered:
                name = ((call.get("function") or {}).get("name") if isinstance(call, dict) else None) or None
                results.append({"role": "tool", "content": tool_result, "tool_call_id": call_id,
                                "tool_name": name})
        return [*results, dict(placeholder)]
    return [dict(placeholder)] if tail else []

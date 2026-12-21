"""What a chat turn tells the outside besides its frames: the event-log publishes and the turn's one payload exit.

Separate from the frame writer (``chat_frame_emitter``) because it is a different job: the
projection, metadata and send-refused events go to the event log (and the chats list push), and
``mission_chat_emit`` / ``emit_chat_final`` hand a turn's terminal payload to its caller.
"""

from __future__ import annotations

from agent_runtime.vocabulary import Event, emit_json, safe_assignment_token
from agent_runtime.store import EventLog
from agent_runtime.chat_turn.engine.chat_frame_emitter import _emit_chat_frame
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import transition_mission_chat_turn
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
from agent_runtime.chat_turn.engine.mission_chat_turns.states import MissionChatTurnPersistOutcome, TURN_STATE_PROJECTED
from agent_runtime.chat_turn.engine.mission_chat_outcome import stamp_retry_answer
from hermes_time import now

__layer__ = "stores"
__all__ = [
    "emit_chat_final",
    "mission_chat_emit",
    "publish_persona_chat_metadata_event",
    "publish_persona_chat_projection_event",
    "publish_persona_chat_send_refused_event",
]


def publish_persona_chat_projection_event(
    *,
    session_id: str,
    client_message_id: str,
    turn_id: str,
    persona_id: str,
    persona_instance_id: str,
    active_session_id: str | None,
    native_revision: str | None,
) -> bool:
    """Notify stream consumers after the durable chat projection commits.

    The journal bit makes normal retries exactly-once. Event append deliberately
    precedes the bit: a crash between the two can duplicate a harmless rebuild
    notification, while the opposite order could permanently hide a committed
    reply from a running Launcher stream.
    """

    record = mission_chat_turn_record(
        session_id=session_id,
        client_message_id=client_message_id,
    ) or {}
    if record.get("state") != TURN_STATE_PROJECTED or record.get(
        "projection_event_emitted"
    ):
        return False
    try:
        EventLog().append(
            Event(
                type="persona_chat.projected",
                # Chat is the only lane (contract 45): a chat turn has no task
                # binding to report, so this is a constant rather than an
                # argv-sourced value that could only ever be None.
                task_id=None,
                run_id=None,
                persona_id=persona_id or None,
                ts=now(),
                payload={
                    "persona_instance_id": persona_instance_id,
                    "root_chat_session_id": session_id,
                    "active_session_id": active_session_id or session_id,
                    "client_message_id": client_message_id,
                    "turn_id": turn_id,
                    "native_revision": native_revision,
                    "change_kind": "projection_committed",
                },
                session_id=session_id,
                turn_id=turn_id,
            )
        )
    except Exception:
        # The reply is already durable. Leave the marker false so an
        # idempotent replay repairs the missed notification.
        return False
    outcome = transition_mission_chat_turn(
        session_id=session_id,
        client_message_id=client_message_id,
        turn_id=turn_id,
        state=TURN_STATE_PROJECTED,
        metadata={"projection_event_emitted": True},
        elements=record.get("elements") or [],
    )
    return outcome is MissionChatTurnPersistOutcome.PERSISTED


def publish_persona_chat_metadata_event(
    *,
    session_id: str,
    persona_id: str,
    persona_instance_id: str,
    client_scope: str | None = None,
) -> bool:
    """Notify stream consumers, and the chats list push, that the turn's automatic title moved: the one
    list-move announcement (``chat_list_moves.announce_chat_list_move``), carrying the chat's
    recorded owner."""

    from agent_runtime.chats import announce_chat_list_move

    return announce_chat_list_move(session_id=session_id, persona_instance_id=persona_instance_id,
                                   persona_id=persona_id, change_kind="auto_title_updated",
                                   client_scope=client_scope)


def publish_persona_chat_send_refused_event(
    *,
    session_id: str,
    client_message_id: str | None,
    persona_id: str | None,
    persona_instance_id: str | None,
    error_kind: str,
    lease_owner: dict | None = None,
) -> bool:
    """Record that an operator send was REFUSED before any turn write happened.

    The refusal lanes are the one turn outcome with no durable trace by
    construction: every durable write a mission-chat turn performs lives inside
    ``_mission_chat_commit_turn``, under the chat-root lease, so a send refused
    on the way to that lease writes no operator row, no turn record, and no
    event. The 2026-08-09 investigation went looking for a message the operator
    had definitely sent and found it in exactly zero persistence surfaces —
    history, live log, and turn journal all showed only the turn that was
    holding the lease. A lost operator message was, by design, undiagnosable.

    This is the counter-record. It is deliberately a FACT ABOUT a send, not a
    copy of one:

    * ``client_message_id`` is the idempotency key the operator's client already
      owns, so a refused send can be correlated with the retry that eventually
      landed (or the absence of one) without the text ever leaving the client.
    * the message TEXT is not here and must never be added. Operator text has
      exactly two sanitising chokepoints — the chat persistence path and the
      live-log mirror — and both sit inside the lease this branch never took.
      Writing raw text here would put unsanitised operator prose into
      ``events.jsonl``, which is read by the snapshot/read-model pipeline and
      shipped to every consumer of it. ``error_kind`` plus the identity keys is
      what makes a loss diagnosable; the prose is what makes it a leak.
    * ``lease_owner`` is reduced to pid/kind/acquired_at. The sidecar is
      operator-written JSON read off disk best-effort; only the three scalar
      fields are copied so an oversized or attacker-shaped sidecar cannot ride
      into the payload (events are byte-capped, and a rejected append here would
      lose the very record this exists to keep).

    Returns True when the row landed. Never raises: a refusal that additionally
    failed to record is still a refusal, and the caller's typed envelope must
    reach the client unchanged.

    Registered as ``persona_chat.send_refused``. The first caller was the
    ``chat_busy`` branch — the refusal the incident produced and the only one
    that is genuinely transient. ``_cmd_mission_chat_message``'s three other
    pre-lease guards (``unknown_chat_session``, ``foreign_chat_session``,
    ``retired_persona_instance`` — the explicit-session ownership fences and
    the retired-target pre-flight/mint-race arms) are terminal and
    operator-visible by other means, but a caller cannot tell a terminal
    refusal from a transient one without first correlating it, so they are
    routed through here too: every pre-lease refusal costs one call site and
    leaves the same durable trace.
    """

    owner = lease_owner if isinstance(lease_owner, dict) else {}
    payload = {
        "root_chat_session_id": session_id,
        "client_message_id": safe_assignment_token(client_message_id) or None,
        "error_kind": str(error_kind),
        "persona_instance_id": safe_assignment_token(persona_instance_id) or None,
        "lease_owner_pid": owner.get("pid") if isinstance(owner.get("pid"), int) else None,
        "lease_owner_kind": safe_assignment_token(owner.get("observer_kind")) or None,
        "lease_acquired_at": (
            owner.get("acquired_at") if isinstance(owner.get("acquired_at"), (int, float)) else None
        ),
    }
    try:
        EventLog().append(
            Event(
                type="persona_chat.send_refused",
                # See the projection event above: chat turns carry no task
                # binding under contract 45.
                task_id=None,
                run_id=None,
                persona_id=safe_assignment_token(persona_id) or None,
                ts=now(),
                payload=payload,
                session_id=session_id,
            )
        )
        return True
    except Exception:
        return False


def mission_chat_emit(args, data, plain=None, *, stream=None) -> None:
    """THE one place a mission-chat turn payload leaves this handler.

    Every terminal payload — refusal, replay, blocker, reply — goes out through
    here, so an in-process caller can take the payload DICT instead of scraping
    it back out of stdout.

    Why that matters, and why it is a seam rather than a convention: the
    agent-to-agent relay (``tools/agent_chat_tool.agent_chat_send``) invoked
    this handler in-process under ``contextlib.redirect_stdout`` and then parsed
    the captured text back into JSON. ``redirect_stdout`` rebinds
    ``sys.stdout`` PROCESS-GLOBALLY, so two concurrent relays — which is exactly
    what a detached ``wait: false`` dispatch introduces — would interleave into
    one buffer and, worse, briefly steal the serve process's own stdout
    protocol from every other thread. Handing the caller the dict removes the
    capture entirely.

    ``args.payload_sink`` (absent on every argparse Namespace, so the CLI and
    the serve bridge are untouched) is the seam. When it is present the payload
    is handed over and NOTHING is printed: the caller owns the transport, and a
    nested reply must never land in the OUTER turn's stdout capture. When it is
    absent this prints byte-for-byte what each call site printed before.

    ``plain`` is the non-JSON console line; ``None`` keeps the historical
    ``data["error"]``. ``stream`` overrides the ``args.stream`` read for the one
    site that had already resolved it into a local.
    """

    # A failed turn says what sending again can do, stamped in place (a sink takes the very dict).
    # MUTATION: drop this and test_turn_retry's failed payload reads no retry answer.
    stamp_retry_answer(data)
    # The turn's END row carries its outcome fields (``chat_turn_presence``), whoever owns the transport.
    from agent_runtime.chat_turn.engine.chat_turn_presence import note_terminal_payload

    note_terminal_payload(data)
    sink = getattr(args, "payload_sink", None)
    if callable(sink):
        sink(data)
        return
    # The serve's settle reads the payload itself, not a reprint of it (RT-SETTLE-CLI-SEND-NO-SESSION).
    from agent_runtime.chat_turn.engine.chat_turn_settles import note_turn_payload

    note_turn_payload(data)
    streaming = getattr(args, "stream", False) if stream is None else stream
    if streaming:
        emit_chat_final(data)
    else:
        print(emit_json(data) if args.json else (data["error"] if plain is None else plain))


def emit_chat_final(payload: dict[str, object]) -> None:
    data = dict(payload)
    data["type"] = "chat.final"
    _emit_chat_frame(data)

"""Opening a chat on the method lane — ONE implementation, two doors.

Plan ``EterniaLauncher/docs/archive/mission_control/remote-chat-parity.md``,
stage C1h, ruling **R-C5**: *"Opening a chat is a method."* Until this module
existed the runtime registered nineteen ``runtime.*`` verbs and none of them
opened a chat, so a console aimed at another install could place an agent, move
it, retire it and send it a turn — and could not start the conversation. The
launcher's only lowering was argv, and the argv lane is refused to a remote aim
on purpose (it would open a chat on the machine the operator is sitting at,
under a gesture aimed at the other one).

**A TRANSLATION SHIM, in ``_runtime_agent_create``'s discipline and not a second
implementation.** That discipline has one rule and it is the whole point: the
sequence lives in a function BOTH doors call, so a future edit cannot move one
without the other. For ``runtime.agent.create`` that function is
``agent_create.perform_agent_create``; here the shim lands one step lower, the
way ``runtime.chat.message``'s does, because the sequence is an argparse handler
rather than a ``perform_*``: ``_cmd_persona_instance_open_chat`` owns the
coordinator budget, the ``--add-instance`` mint, the retirement tombstone, the
``foreign_chat_session`` ownership fence, the ``--new-session`` mint reservation
and the actor prewarm, and hoisting ~350 lines of it would have produced exactly
the second implementation the discipline exists to forbid. So this door BUILDS
THE HANDLER'S OWN NAMESPACE and calls it, and the row it answers is the row the
CLI prints.

**How the row comes back, and the one way it must not.** Through
``args.payload_sink`` — the seam ``chat_request._emit_persona_verb_payload``
now carries, added for this door and modelled on the send lane's own
(``_emit_mission_chat_payload``, whose docstring records why). The alternative
is ``contextlib.redirect_stdout``, and it is not available here: this handler
runs INLINE on a serve's reader loop, ``redirect_stdout`` rebinds ``sys.stdout``
process-globally, and a serve whose stdout is the frame protocol every other
client reads would have that protocol stolen for the length of the call.

The dispatcher verifies the console tier. On an explicit seat, the Agents
door verifies the exact binding and loaded root. A rebind or mint still
uses the chat handler's session-owner checks.
See :data:`OPEN_CHAT_METHOD` for why the name is NOT in
``LOCAL_CONSOLE_METHODS`` — a paired console device opening a chat on the
machine it is looking at is the feature this plan exists to ship.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from agent_runtime.vocabulary import stripped_str

__layer__ = "lanes"

__all__ = [
    "CREATE_CONVERSATION_METHOD",
    "INSTALLATION_CHANGED",
    "INVALID_CONVERSATION_OWNER",
    "KILL_ACTIVE_RETIRED",
    "MISSION_CHAT_DOOR_UNBOUND",
    "OPEN_CHAT_METHOD",
    "OPEN_CHAT_PAYLOAD_MISSING",
    "PERSONA_ID_REQUIRED",
    "ChannelChatInstanceMissing",
    "PersonaOpenChatOutcome",
    "PersonaOpenChatRefusal",
    "open_channel_chat",
    "perform_persona_instance_open_chat",
]


#: The method name, spelled once. The launcher gates its lowering on membership
#: of this exact string in the ``rpc.methods`` manifest set (the D12 pattern
#: ``mission_scope_use_rpc.dart`` already uses for the scope pointers), so a
#: rename here is a wire change and reads as one in a diff.
#:
#: NOT a member of ``call_authorization.LOCAL_CONSOLE_METHODS``, and that
#: absence is the decision rather than an omission. That set is for verbs whose
#: subject is the MACHINE OWNER'S OWN SESSION — the scope pointers a remote
#: credential must not park, the peer directory that is the operator's map of
#: their own network. Opening a chat on the install a paired console device is
#: aimed at is the opposite: it is the gesture the pairing was built for, and
#: ``runtime.chat.message`` (which can run an agent with tools) already sits at
#: the same tier with the same reasoning written out.
OPEN_CHAT_METHOD = "runtime.persona.instance.open_chat"
OPEN_CHAT_METHOD_PARAMS = (
    "persona_id", "persona_instance_id", "session_id", "new_session", "move",
    "idempotency_key", "client_message_id", "requested_by",
    "correlation_id", "install_id", "client_scope",
)

#: The refusal a ``kill_active`` key earns on every chat-open lane (RT-KILL-ACTIVE-REFUSE): it
#: killed nothing since the mission lane went, and the launcher stopped sending it.
KILL_ACTIVE_RETIRED = "kill_active_retired"
KILL_ACTIVE_RETIRED_MESSAGE = (
    "kill_active is retired: nothing is killed on open; stop a turn in flight with "
    "runtime.operator.conversation.stop")

#: This module's own refusal kinds, for the cases that happen before (or
#: around) the open-chat handler, so no handler row names them. A wire lane maps
#: each to its code (``serve_rpc.chat.open_chat_refusal_codes``).
INSTALLATION_CHANGED = "installation_changed"
INVALID_CONVERSATION_OWNER = "invalid_conversation_owner"
PERSONA_ID_REQUIRED = "persona_id_required"
MISSION_CHAT_DOOR_UNBOUND = "mission_chat_door_unbound"
OPEN_CHAT_PAYLOAD_MISSING = "open_chat_payload_missing"

CREATE_CONVERSATION_METHOD = "runtime.agent.conversation.create"
CREATE_CONVERSATION_METHOD_PARAMS = (
    "persona_id", "persona_instance_id", "idempotency_key", "client_scope", "install_id",
    "requested_by", "correlation_id",
)


@dataclass(frozen=True)
class PersonaOpenChatRefusal:
    """A typed refusal: what went wrong, by kind, with no transport code.

    ``error_kind`` is the refusal's own name (a ``ChatErrorKind`` value, a
    mint code, or one of this module's own cases); a lane that answers it on
    a wire maps the kind to its own code
    (``serve_rpc.chat.open_chat_refusal_codes``).
    """

    error_kind: str
    message: str
    data: dict[str, Any]


@dataclass(frozen=True)
class PersonaOpenChatOutcome:
    """Exactly one of the two is set."""

    result: dict[str, Any] | None = None
    refusal: PersonaOpenChatRefusal | None = None


def _first_text(params: dict, *names: str) -> str | None:
    """First non-blank string among ``names``, stripped. ``None`` otherwise."""

    for name in names:
        value = stripped_str(params.get(name))
        if value is not None:
            return value
    return None


def _caller_device_id(caller: Any | None) -> str | None:
    """The device id, and ONLY for a caller the transport proved is a device.

    Read off the :class:`agent_runtime.vocabulary.RpcCaller` the dispatcher built,
    never off ``params`` — a request that could name its own requester would be
    a request that authorizes its own provenance. Non-device callers have no id
    here by construction, and get the CLI's own ``"cli"`` default so the two
    doors keep answering with the same word.
    """

    from agent_runtime.vocabulary import CALLER_DEVICE

    if caller is None or getattr(caller, "kind", None) != CALLER_DEVICE:
        return None
    device_id = getattr(caller, "device_id", None)
    return device_id.strip() if isinstance(device_id, str) and device_id.strip() else None


def _open_chat_args(
    params: dict, persona_id: str, owner: Any, caller: Any | None
) -> SimpleNamespace:
    """The handler namespace this door hands the open-chat slot; the minting arm pinned closed."""

    return SimpleNamespace(
        persona_id=persona_id,
        persona_instance_id=_first_text(params, "persona_instance_id"),
        session_id=_first_text(params, "session_id"),
        new_session=bool(params.get("new_session")),
        # Move a saved chat of another instance of the same agent onto
        # ``persona_instance_id`` (``persona_chat_move``); off, that chat is refused.
        move=params.get("move") is True,
        client_scope=owner,
        # The launcher spells the replay key ``idempotency_key`` (its
        # ``ArgRef.idempotencyKey`` rides ``--idempotency-key`` on this verb),
        # and ``client_message_id`` is the name the same value carries on the
        # SEND lane and on ``persona instance create``. Both are accepted, in
        # that order, so one client vocabulary reaches one CLI flag.
        idempotency_key=_first_text(params, "idempotency_key", "client_message_id"),
        # The fresh root's title, written by the mint itself (ignored on a
        # replay and on a continuation, which mint nothing).
        title=_first_text(params, "title"),
        # Provenance, defaulted from what the TRANSPORT proved. ``"cli"`` is the
        # argparse default this verb has always had, kept for a caller with no
        # device identity so the two doors do not answer with different words.
        requested_by=(
            _first_text(params, "requested_by") or _caller_device_id(caller) or "cli"
        ),
        # The minting arm, closed. See the docstring.
        add_instance=False,
        placement_id=None,
        display_name=None,
        workspace_id=None,
        realm_id=None,
        # The coordinator-budget arm reads these through ``getattr`` and is
        # unreachable with ``add_instance`` off anyway; they are
        # spelled so no arm of the handler ever sees a missing attribute.
        coordinator_id=None,
        # ``json`` is what the handler would print WITHOUT a sink; with one it
        # prints nothing at all. It is set true so a sink that somehow went
        # missing degrades to a JSON line rather than to prose.
        json=True,
    )


def _exact_open_refusal(params, args, persona_id, owner, caller):
    from agent_runtime.agents import authorize_action_ids

    # MUTATION: skip admission and test_scoped_open_enforces_the_offer_and_redacts_hidden_counts
    # reddens. The console refusal no longer agrees with the operator's card.
    if "persona_instance_id" in params:
        reason = "invalid_subject"
        if args.persona_instance_id and args.persona_instance_id == params["persona_instance_id"]:
            reason = authorize_action_ids("open_console", persona_id, args.persona_instance_id,
                                          caller=caller, client_scope=owner, new_session=args.new_session,
                                          session_id=args.session_id)
        if reason:
            if reason == "instance_not_found":
                from agent_runtime.chat_turn import ChatErrorKind

                reason = ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND.value
            return PersonaOpenChatOutcome(refusal=PersonaOpenChatRefusal(
                error_kind=reason, message="The selected agent cannot open this console.",
                data={"reason": reason, "persona_instance_id": args.persona_instance_id}))
    return None


def perform_persona_instance_open_chat(
    params: dict, *, caller: Any | None = None, select_session: bool = True,
    lens_monitor_id: str | None = None,
) -> PersonaOpenChatOutcome:
    """The method lane's door onto ``harness persona instance open-chat``.

    Params: ``persona_id`` (required); ``persona_instance_id``, ``session_id``,
    ``new_session``, ``move`` (true: a saved chat of another instance of the same
    agent moves onto ``persona_instance_id``), ``idempotency_key`` (alias
    ``client_message_id``), ``title``, ``requested_by``, ``correlation_id`` (all
    optional). ``kill_active`` is retired and REFUSED ``-32602``
    ``kill_active_retired`` (RT-KILL-ACTIVE-REFUSE): the lane ignores unknown
    params by contract, so the refusal is explicit.

    Result: the CLI's own success row, verbatim — including the two keys the
    launcher's bridge reads (``session_id`` and ``persona_instance_id``), plus
    ``correlation_id`` when the caller sent one. A create (``new_session``: ``open_chat``'s and
    ``runtime.agent.conversation.create``'s) adds ``chat_row``: the new chat's row exactly as the asker's
    ``runtime.operator.conversation.list`` shows it (``instance_history.read_account_chat_row``), ``None``
    where that list would not show it (no ``install_id`` or ``client_scope``, another account's chat).

    Refusals are the CLI's own rows, translated: the row's ``error`` becomes the
    JSON-RPC message, its ``error_kind`` becomes ``data.reason`` and picks the
    code out of :data:`REFUSAL_CODES_BY_KIND`, and every other key on the row
    rides ``data`` unchanged — ``next_expected`` in particular, which is the
    field an operator-facing client renders and which no RPC vocabulary of our
    own would have carried.

    **Idempotency is the CLI's, not a second one.** ``--new-session`` is already
    keyed by ``persona_chat_mints.reserve_persona_chat_mint``: a replay with the
    same key answers the SAME root with ``idempotent_replay: true`` rather than
    minting a second conversation, and a missing key is that module's own typed
    refusal. Nothing here adds a reservation on top — a second key for one fact
    is the drift this plan exists to end (R-C2, one verb over).

    **What this door deliberately cannot reach.** ``--add-instance`` and its
    ``placement_id`` / ``display_name`` / ``workspace_id`` / ``realm_id``
    companions, and the coordinator-budget arm that only ``--add-instance`` with a
    ``coordinator:`` requester can open. MINTING a
    placement over the method lane is ``runtime.agent.create``'s job and it does
    the whole of it (roster row, chat root and placement together, with a
    reservation); a second minting door here would be exactly the two-lanes-one-
    fact shape ``runtime.agent.retire`` was built to close. So those flags are
    pinned ``False``/``None`` below rather than read off ``params``, and a
    client that sends them is not refused — it is answered by a verb that never
    looked at them.
    """

    from agent_runtime.vocabulary import to_jsonable
    from agent_runtime.chats.sessions.conversation_owner import request_client_scope, ConversationOwnerError
    from agent_runtime.agents import (
        InstanceSelectionError, opened_instance_identity, verify_instance_install,
    )

    if not isinstance(params, dict):
        params = {}
    if "kill_active" in params:
        return PersonaOpenChatOutcome(refusal=PersonaOpenChatRefusal(
            error_kind=KILL_ACTIVE_RETIRED, message=KILL_ACTIVE_RETIRED_MESSAGE, data={"reason": KILL_ACTIVE_RETIRED}))

    try:
        verify_instance_install(params)
        owner = request_client_scope(params)
    except InstanceSelectionError as exc:
        return PersonaOpenChatOutcome(refusal=PersonaOpenChatRefusal(
            error_kind=INSTALLATION_CHANGED, message="The selected installation changed.", data={"reason": str(exc)}))
    except ConversationOwnerError as exc:
        return PersonaOpenChatOutcome(refusal=PersonaOpenChatRefusal(
            error_kind=INVALID_CONVERSATION_OWNER, message="Invalid conversation owner.", data={"reason": exc.reason}))

    persona_id = _first_text(params, "persona_id")
    if not persona_id:
        return PersonaOpenChatOutcome(
            refusal=PersonaOpenChatRefusal(
                error_kind=PERSONA_ID_REQUIRED,
                message="persona_id is required",
                data={"reason": PERSONA_ID_REQUIRED},
            )
        )

    args = _open_chat_args(params, persona_id, owner, caller)
    refusal = _exact_open_refusal(params, args, persona_id, owner, caller)
    if refusal:
        return refusal
    args.select_session = select_session
    args.lens_monitor_id = lens_monitor_id  # Internal keyword only, never from RPC parameters.

    # Through the mission-chat door's open-chat slot (lane W3-B), never the
    # CLI namespace: the door installs ``args.payload_sink`` and hands back the
    # last row. Unbound is a typed refusal on the wire, not an import.
    from agent_runtime.chat_turn import MissionChatDoorUnbound, run_open_chat

    try:
        exit_code, row = run_open_chat(args)
    except MissionChatDoorUnbound as exc:
        return PersonaOpenChatOutcome(
            refusal=PersonaOpenChatRefusal(
                error_kind=MISSION_CHAT_DOOR_UNBOUND,
                message=str(exc),
                data={"reason": MISSION_CHAT_DOOR_UNBOUND},
            )
        )
    if not isinstance(row, dict):
        # Unreachable while every arm goes through the seam, and asserted rather
        # than assumed: a handler that grew an exit with no payload would
        # otherwise answer this lane with a silent success.
        return PersonaOpenChatOutcome(
            refusal=PersonaOpenChatRefusal(
                error_kind=OPEN_CHAT_PAYLOAD_MISSING,
                message="the open-chat handler exited without a payload",
                data={"reason": OPEN_CHAT_PAYLOAD_MISSING, "exit_code": exit_code},
            )
        )

    row = dict(to_jsonable(row))
    correlation_id = _first_text(params, "correlation_id")

    if exit_code == 0 and row.get("ok") is True:
        if "install_id" in params:
            row.update(opened_instance_identity(row, params["install_id"]))
        if correlation_id is not None:
            row["correlation_id"] = correlation_id
        if args.new_session:
            # Both creates answer the new chat's account-list row, so Eternia inserts the one row shape its
            # account chat list keeps without re-reading it (row RT-PKG-THE-ACCOUNT-CHAT-LIST-SAYS-WHICH-CHATS-
            # WAIT-ON-YOUR-ANSWER-AND-A-NEW-CHAT-ANSWERS-WITH-ITS-ROW).
            from agent_runtime.chats.sessions.instance_history import read_account_chat_row

            # MUTATION: answer None here and test_a_create_answers_its_account_list_row reddens.
            row["chat_row"] = read_account_chat_row(str(row.get("session_id") or ""),
                                                    install_id=params.get("install_id"), client_scope=owner)
        return PersonaOpenChatOutcome(result=row)

    reason = _first_text(row, "error_kind") or "open_chat_refused"
    data = {key: value for key, value in row.items() if key not in {"ok", "error"}}
    data["reason"] = reason
    data["exit_code"] = exit_code
    if correlation_id is not None:
        data["correlation_id"] = correlation_id
    message = _first_text(row, "error", "status") or f"open-chat refused: {reason}"
    return PersonaOpenChatOutcome(
        refusal=PersonaOpenChatRefusal(
            error_kind=reason,
            message=message,
            data=data,
        )
    )


class ChannelChatInstanceMissing(LookupError):
    """:func:`open_channel_chat`'s bound instance is not in the persona instance store."""


def open_channel_chat(*, caller: Any, instance_id: str, channel_key: str, idempotency_key: str, source: str,
                      client_scope: str | None) -> PersonaOpenChatOutcome:
    """Mint-or-replay a gateway channel's chat root through the open's own ``new_session`` arm.

    ``idempotency_key`` is the (device, channel_key) pair's key, so the first message mints the root
    and every later one replays it. The root is titled ``<source> · <channel_key>`` and its meta stamped
    with ``channel_source`` / ``channel_key`` (best effort: the turn still runs). The result adds
    ``persona_id``, ``session_created`` and the paired ``client_scope``. Raises
    :class:`ChannelChatInstanceMissing` when ``instance_id`` does not read."""

    from agent_runtime.agents import PersonaInstanceStore

    try:
        instance = PersonaInstanceStore().get(instance_id)
    except Exception as exc:
        raise ChannelChatInstanceMissing(instance_id) from exc
    outcome = perform_persona_instance_open_chat(
        {
            "persona_id": instance.persona_id,
            "persona_instance_id": instance_id,
            "new_session": True,
            "idempotency_key": idempotency_key,
            "title": f"{source} · {channel_key}",
            "requested_by": source,
            **({"client_scope": client_scope} if client_scope else {}),
        },
        caller=caller,
        select_session=False,
    )
    if outcome.refusal is not None:
        return outcome
    result = dict(outcome.result or {})
    result["persona_id"] = instance.persona_id
    result["session_created"] = not bool(result.get("idempotent_replay"))
    if client_scope:
        result["client_scope"] = client_scope
    _stamp_channel_source(instance, result.get("session_id"), source, channel_key)
    return PersonaOpenChatOutcome(result=result)


def _stamp_channel_source(instance: Any, session_id: Any, source: str, channel_key: str) -> None:
    """``channel_source`` / ``channel_key`` into the root's meta. Best effort: the turn still runs."""

    from agent_runtime.chats.sessions.chat_session_writer import acquired_writer

    from agent_runtime.upstream_doors import session_store
    from agent_runtime.chats.sessions.chat_heads import resolve_conversation_chat_scope
    from agent_runtime.chats.sessions.persona_chat_durability import default_persona_session_db, persona_session_db_for

    if not isinstance(session_id, str) or not session_id:
        return
    try:
        db = persona_session_db_for(resolve_conversation_chat_scope(session_id=session_id, instance=instance),
                                    process=default_persona_session_db)
        with acquired_writer(db) as session_db:
            session_store(session_db).sessions.patch_model_config(
                session_id, {"channel_source": source, "channel_key": channel_key})
    except Exception:
        return

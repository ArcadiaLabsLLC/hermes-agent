"""Opening a chat on the method lane — ONE implementation, two doors.

Plan ``EterniaLauncher/docs/archive/mission_control/remote-chat-parity.md``,
stage C1h, ruling **R-C5**: *"Opening a chat is a method."* Until this module
existed the runtime registered nineteen ``runtime.*`` verbs and none of them
opened a chat, so a console aimed at another install could place an agent, move
it, retire it and send it a turn — and could not start the conversation. The
launcher's only lowering was argv, and the argv lane is refused to a remote aim
on purpose (it would open a chat on the machine the operator is sitting at,
under a gesture aimed at the other one).

**One sequence, every door.** The open itself is ``open_chat.open_persona_chat`` (``add_instance``
refused, the retirement tombstone, the ``foreign_chat_session`` ownership
fence, the ``new_session`` mint reservation and the actor prewarm); this method reads its params into that
sequence's :class:`~agent_runtime.chats.sessions.open_chat.OpenChatAsk`, as the CLI verb reads its
words, and answers the row the CLI prints.

The dispatcher verifies the console tier. On an explicit seat, the Agents
door verifies the exact binding and loaded root. A rebind or mint still
uses the chat handler's session-owner checks.
See :data:`OPEN_CHAT_METHOD` for why the name is NOT in
``LOCAL_CONSOLE_METHODS`` — a paired console device opening a chat on the
machine it is looking at is the feature this plan exists to ship.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, reason_code, stripped_str

__layer__ = "lanes"

__all__ = [
    "CREATE_CONVERSATION_METHOD",
    "INSTALLATION_CHANGED",
    "KILL_ACTIVE_RETIRED",
    "OPEN_CHAT_METHOD",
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
#: NOT a member of ``serve.authorization.LOCAL_CONSOLE_METHODS``, and that
#: absence is the decision rather than an omission. That set is for verbs whose
#: subject is the MACHINE OWNER'S OWN SESSION — the scope pointers a remote
#: credential must not park, the peer directory that is the operator's map of
#: their own network. Opening a chat on the install a paired console device is
#: aimed at is the opposite: it is the gesture the pairing was built for, and
#: ``runtime.chat.message`` (which can run an agent with tools) already sits at
#: the same tier with the same reasoning written out.
OPEN_CHAT_METHOD = "runtime.persona.instance.open_chat"
OPEN_CHAT_METHOD_PARAMS = (
    "persona_id", "persona_instance_id", "session_id", "new_session",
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
#: around) the open-chat handler, so no handler row names them. Each answers its
#: code by :func:`chat_refusal_code`.
INSTALLATION_CHANGED = "installation_changed"
PERSONA_ID_REQUIRED = "persona_id_required"

#: The reasons of a chat verb's or open's refusal row whose wire code is not ``reason_code(reason)`` (a bad
#: argument ``invalid_*`` -32602, a missing ``*_not_found`` 4001, any other a conflict with stored state 4090):
#: bad arguments the spelling does not say, missing things, and store or service faults.
CHAT_REFUSAL_CODES: dict[str, int] = {
    "content_unavailable": ERR_NOT_FOUND,
    "profile_missing": ERR_NOT_FOUND,
    "unknown_chat_session": ERR_NOT_FOUND,
    "skills_not_loadable": ERR_INVALID_PARAMS,
    "placement_id_not_discriminable": ERR_INVALID_PARAMS,
    "placing_door_moved": ERR_INVALID_PARAMS,
    KILL_ACTIVE_RETIRED: ERR_INVALID_PARAMS,
    PERSONA_ID_REQUIRED: ERR_INVALID_PARAMS,
    "idempotency_key_required": ERR_INVALID_PARAMS,
    "open_chat_refused": ERR_INVALID_PARAMS,
    "authority_unavailable": ERR_HANDLER_FAILED,
    "chat_scope_unresolved": ERR_HANDLER_FAILED,
    "chat_session_db_unavailable": ERR_HANDLER_FAILED,
    "chat_session_persist_failed": ERR_HANDLER_FAILED,
    "chat_verb_payload_missing": ERR_HANDLER_FAILED,
    "clarify_store_unavailable": ERR_HANDLER_FAILED,
    "conversation_owner_unreadable": ERR_HANDLER_FAILED,
    "mission_chat_door_unbound": ERR_HANDLER_FAILED,
    "persona_roster_unavailable": ERR_HANDLER_FAILED,
    "session_db_read_failed": ERR_HANDLER_FAILED,
    "session_db_unavailable": ERR_HANDLER_FAILED,
}


def chat_refusal_code(reason: str) -> int:
    """The wire code of a refusal row's ``error_kind``: its row in :data:`CHAT_REFUSAL_CODES`, else its spelling's."""

    return CHAT_REFUSAL_CODES.get(reason, reason_code(reason))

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
    a wire answers its :attr:`wire_code`.
    """

    error_kind: str
    message: str
    data: dict[str, Any]

    @property
    def wire_code(self) -> int:
        return chat_refusal_code(self.error_kind)


@dataclass(frozen=True)
class PersonaOpenChatOutcome:
    """Exactly one of the two is set."""

    result: dict[str, Any] | None = None
    refusal: PersonaOpenChatRefusal | None = None


def first_text_of(params: dict, *names: str) -> str | None:
    """First non-blank string among ``names``, stripped. ``None`` otherwise."""

    for name in names:
        value = stripped_str(params.get(name))
        if value is not None:
            return value
    return None


def caller_device_id(caller: Any | None) -> str | None:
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


def _open_chat_ask(params: dict, persona_id: str, owner: Any, caller: Any | None, *, select_session: bool,
                   lens_monitor_id: str | None):
    """The open this method asks for; the minting arm stays closed (see the docstring)."""

    from agent_runtime.chats.sessions.open_chat import OpenChatAsk

    return OpenChatAsk(
        persona_id=persona_id,
        persona_instance_id=first_text_of(params, "persona_instance_id"),
        session_id=first_text_of(params, "session_id"),
        new_session=bool(params.get("new_session")),
        client_scope=owner,
        # Eternia spells the replay key ``idempotency_key``; ``client_message_id`` is the name the same value
        # carries on the send lane and on ``persona instance create``. Both are accepted, in that order.
        idempotency_key=first_text_of(params, "idempotency_key", "client_message_id"),
        # The fresh root's title, written by the mint itself (ignored on a replay and on a continuation).
        title=first_text_of(params, "title"),
        # Provenance, defaulted from what the TRANSPORT proved; ``"cli"`` for a caller with no device identity.
        requested_by=first_text_of(params, "requested_by") or caller_device_id(caller) or "cli",
        select_session=select_session,
        lens_monitor_id=lens_monitor_id,  # Internal keyword only, never from RPC parameters.
    )


def _exact_open_refusal(params, args, persona_id, owner, authority):
    from agent_runtime.agents import authorize_action_ids

    # MUTATION: skip admission and test_scoped_open_enforces_the_offer_and_redacts_hidden_counts
    # reddens. The console refusal no longer agrees with the operator's card.
    if "persona_instance_id" in params:
        reason = "invalid_subject"
        if args.persona_instance_id and args.persona_instance_id == params["persona_instance_id"]:
            reason = authorize_action_ids("open_console", persona_id, args.persona_instance_id,
                                          authority=authority, client_scope=owner, new_session=args.new_session,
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
    params: dict, *, authority: Any | None = None, select_session: bool = True,
    lens_monitor_id: str | None = None,
) -> PersonaOpenChatOutcome:
    """The method lane's door onto the open (``open_chat``), the one ``harness persona instance open-chat`` runs.

    Params: ``persona_id`` (required); ``persona_instance_id``, ``session_id``,
    ``new_session``, ``idempotency_key`` (alias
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
    from agent_runtime.chats.sessions.conversation_owner import request_client_scope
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

    persona_id = first_text_of(params, "persona_id")
    if not persona_id:
        return PersonaOpenChatOutcome(
            refusal=PersonaOpenChatRefusal(
                error_kind=PERSONA_ID_REQUIRED,
                message="persona_id is required",
                data={"reason": PERSONA_ID_REQUIRED},
            )
        )

    # *authority* is the serve's ``AuthorizedCaller`` for the call this open serves; its caller is the provenance.
    caller = getattr(authority, "caller", None)
    args = _open_chat_ask(params, persona_id, owner, caller, select_session=select_session,
                          lens_monitor_id=lens_monitor_id)
    refusal = _exact_open_refusal(params, args, persona_id, owner, authority)
    if refusal:
        return refusal
    from agent_runtime.chats.sessions.open_chat import open_persona_chat

    exit_code, row, _plain = open_persona_chat(args)
    row = dict(to_jsonable(row))
    correlation_id = first_text_of(params, "correlation_id")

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

    reason = first_text_of(row, "error_kind") or "open_chat_refused"
    data = {key: value for key, value in row.items() if key not in {"ok", "error"}}
    data["reason"] = reason
    data["exit_code"] = exit_code
    if correlation_id is not None:
        data["correlation_id"] = correlation_id
    message = first_text_of(row, "error", "status") or f"open-chat refused: {reason}"
    return PersonaOpenChatOutcome(
        refusal=PersonaOpenChatRefusal(
            error_kind=reason,
            message=message,
            data=data,
        )
    )


class ChannelChatInstanceMissing(LookupError):
    """:func:`open_channel_chat`'s bound instance is not in the persona instance store."""


def open_channel_chat(*, authority: Any, instance_id: str, channel_key: str, idempotency_key: str, source: str,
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
        authority=authority,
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

    from agent_runtime.upstream_doors import session_record_row, session_store
    from agent_runtime.chats.sessions.chat_heads import resolve_conversation_chat_scope
    from agent_runtime.chats.sessions.conversation_owner import recorded_client_scope
    from agent_runtime.chats.sessions.persona_chat_durability import default_persona_session_db, persona_session_db_for

    if not isinstance(session_id, str) or not session_id:
        return
    try:
        db = persona_session_db_for(resolve_conversation_chat_scope(session_id=session_id, instance=instance),
                                    process=default_persona_session_db)
        with acquired_writer(db) as session_db:
            recorded_client_scope(session_record_row(session_db, session_id) or {})  # one that does not read stays as it is
            session_store(session_db).sessions.patch_model_config(
                session_id, {"channel_source": source, "channel_key": channel_key})
    except Exception:
        return

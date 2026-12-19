"""The chat verbs: ``runtime.persona_instance.open_chat``, ``runtime.persona.prewarm``,
``runtime.chat.message`` and ``runtime.chat.steer``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ

from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method


__layer__ = "lanes"


def chat_turn_refused(rid: Any, refusal: Any) -> dict:
    """A chat turn's refusal on the wire: the turn names its kind, the serve picks the error code."""

    from agent_runtime.chat_turn import REFUSED_CONFLICT, REFUSED_INVALID, REFUSED_UNAVAILABLE
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS

    code = {REFUSED_INVALID: ERR_INVALID_PARAMS, REFUSED_CONFLICT: ERR_CONFLICT,
            REFUSED_UNAVAILABLE: ERR_HANDLER_FAILED}[refusal.kind]
    return err(rid, code, refusal.message, refusal.data)


def open_chat_refusal_codes() -> dict[str, int]:
    """Open-chat refusal ``error_kind`` -> JSON-RPC code: the serve's half of the refusal.

    ``perform_persona_instance_open_chat`` names WHAT went wrong (its refusal's
    ``error_kind``) and owns no transport code; the lanes that answer it on the
    wire (``runtime.persona.instance.open_chat``,
    ``runtime.agent.conversation.create``, the channel conversation open) pick
    the number here. A kind not in the table (the untyped
    ``{"ok": False, "error": …}`` refusals) falls to ``ERR_INVALID_PARAMS``: an
    untyped refusal from the open is always the request being wrong rather than
    the runtime failing.

    A MAP rather than a branch, for the reason the method registry is a dict: a
    test can iterate it, and a kind the open learns to emit later is a row.
    """

    from agent_runtime.chat_turn import ChatErrorKind
    from agent_runtime.chats import (
        INSTALLATION_CHANGED,
        INVALID_CONVERSATION_OWNER,
        KILL_ACTIVE_RETIRED,
        MISSION_CHAT_DOOR_UNBOUND,
        OPEN_CHAT_PAYLOAD_MISSING,
        PERSONA_ID_REQUIRED,
    )
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND

    codes = {
        # -- the request was not sayable ------------------------------------
        ChatErrorKind.INVALID_REQUEST: ERR_INVALID_PARAMS,
        KILL_ACTIVE_RETIRED: ERR_INVALID_PARAMS,
        INVALID_CONVERSATION_OWNER: ERR_INVALID_PARAMS,
        PERSONA_ID_REQUIRED: ERR_INVALID_PARAMS,
        # ``PersonaChatMintError`` codes: the new-session arm's replay key.
        # They are the mint's own strings, not ``ChatErrorKind`` members, and
        # they reach the row through ``_emit_persona_open_chat_error``'s
        # ``error_kind=exc.code``.
        "idempotency_key_required": ERR_INVALID_PARAMS,
        "idempotency_key_invalid": ERR_INVALID_PARAMS,
        "invalid_client_scope": ERR_INVALID_PARAMS,
        "invalid_subject": ERR_INVALID_PARAMS,
        "persona_not_found": ERR_NOT_FOUND,
        "profile_missing": ERR_NOT_FOUND,
        "scope_denied": ERR_CONFLICT,
        "target_mismatch": ERR_CONFLICT,
        "ambiguous_instance": ERR_CONFLICT,
        "ambiguous_profile_persona": ERR_CONFLICT,
        "instances_unreadable": ERR_CONFLICT,
        "chat_unavailable": ERR_CONFLICT,
        "authority_unavailable": ERR_HANDLER_FAILED,
        # -- the thing asked for is not there --------------------------------
        ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND: ERR_NOT_FOUND,
        ChatErrorKind.UNKNOWN_CHAT_SESSION: ERR_NOT_FOUND,
        "session_not_found": ERR_NOT_FOUND,
        "session_db_unavailable": ERR_HANDLER_FAILED,
        # -- it is there and it is somebody else's ---------------------------
        ChatErrorKind.PERSONA_INSTANCE_MISMATCH: ERR_CONFLICT,
        ChatErrorKind.FOREIGN_CHAT_SESSION: ERR_CONFLICT,
        ChatErrorKind.RETIRED_PERSONA_INSTANCE: ERR_CONFLICT,
        INSTALLATION_CHANGED: ERR_CONFLICT,
        # ``move``: a turn is running in the chat, so it does not move.
        ChatErrorKind.CHAT_BUSY: ERR_CONFLICT,
        "mint_lock_unavailable": ERR_CONFLICT,
        "conversation_owner_changed": ERR_CONFLICT,
        "conversation_owner_unreadable": ERR_HANDLER_FAILED,
        # -- the runtime could not do it -------------------------------------
        ChatErrorKind.CHAT_SESSION_PERSIST_FAILED: ERR_HANDLER_FAILED,
        ChatErrorKind.CHAT_SESSION_DB_UNAVAILABLE: ERR_HANDLER_FAILED,
        MISSION_CHAT_DOOR_UNBOUND: ERR_HANDLER_FAILED,
        OPEN_CHAT_PAYLOAD_MISSING: ERR_HANDLER_FAILED,
    }
    # Plain strings out: the map is READ against a refusal's raw ``error_kind``
    # text and is iterated by tests.
    return {str(kind): code for kind, code in codes.items()}


def open_chat_refused(rid: Any, refusal: Any) -> dict:
    """An open-chat refusal on the wire: the open names its kind, the serve picks the code."""

    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS

    code = open_chat_refusal_codes().get(refusal.error_kind, ERR_INVALID_PARAMS)
    return err(rid, code, refusal.message, refusal.data)

__all__ = [
    "_runtime_agent_conversation_create",
    "_runtime_chat_message",
    "_runtime_chat_steer",
    "_runtime_persona_instance_open_chat",
    "_runtime_persona_prewarm",
]


# ── runtime.persona.instance.open_chat ───────────────────────────────────────


@method("runtime.persona.instance.open_chat", tier=TIER_CONSOLE)
def _runtime_persona_instance_open_chat(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Open — or mint — the chat root a persona instance is bound to.

    Params: ``persona_id`` (required); ``persona_instance_id``, ``session_id``,
    ``new_session``, ``idempotency_key`` (alias
    ``client_message_id``), ``requested_by``, ``correlation_id`` (optional);
    ``kill_active`` is refused ``kill_active_retired``.

    Result: the CLI verb's own success row, verbatim. It carries ``session_id``
    and ``persona_instance_id`` on BOTH arms — which is not a coincidence but
    the contract: the launcher's bridge reads exactly those two keys back off
    ``persona.instance.open_chat`` today, and this method exists so that reader
    is fed unchanged when the gesture is aimed at another install. The
    ``--new-session`` arm adds ``mission_chat_root_id``, ``selected``,
    ``superseded``, ``idempotent_replay`` and ``mint_receipt_state``; the
    rebind arm adds ``previous_session_id``, ``binding_receipt`` and ``mode``.

    **Why this method exists at all** (plan ``remote-chat-parity.md``, ruling
    R-C5). The office verbs, the two chat-turn verbs and both agent-lifecycle
    verbs are on this lane, so a console aimed at another install could place an
    agent, move it, retire it and talk to it — and could not START the
    conversation, because opening a chat had only an argv lowering and the argv
    lane is refused to a remote aim on purpose. Ruling R-C4 makes that the
    general rule: a write lane the launcher touches gets a method before its
    launcher half is built, and the argv arm becomes a compatibility fallback
    with a deletion condition.

    **Tier: ``console``, and NOT on ``LOCAL_CONSOLE_METHODS``.** A paired
    console device opening a chat on the install it is aimed at is the feature,
    not a hole — the same argument ``runtime.chat.message`` already carries at
    length, and the stronger one, since a chat turn RUNS an agent with tools and
    this only binds a pointer and mints a transcript row. The restricted set is
    for verbs whose subject is the machine owner's own session (the scope
    pointers, the peer directory), and a chat root is not one.

    A TRANSLATION SHIM, exactly like ``_runtime_agent_create`` — with the shim
    landing one step lower, the way ``_runtime_chat_message``'s does: the
    sequence is an argparse handler rather than a ``perform_*``, so the service
    builds that handler's namespace and takes the payload off its
    ``payload_sink`` seam. Everything below is envelope work; every refusal
    string, ``error_kind`` and ``next_expected`` comes out of the CLI handler
    unchanged, because a second spelling here would be the copy the discipline
    exists to abolish. See :mod:`agent_runtime.chats.sessions.persona_open_chat`.

    Adding this name GROWS the manifest's ``methods`` set without moving
    ``RPC_CONTRACT_VERSION``: a manifest is a set plus an integer, and the
    integer moves only when an existing method's shape changes incompatibly.
    """

    return _open_chat_request(rid, params, context)


@method("runtime.agent.conversation.create", tier=TIER_CONSOLE)
def _runtime_agent_conversation_create(
    rid: Any, params: dict, context: RpcContext | None = None,
) -> dict:
    """Create an account-owned chat without selecting it on the Mission Control instance.

    The native mint, durable root, replay receipt and prewarm are the same as
    open-chat; only the explicit pointer-selection intent differs. The answer adds
    ``chat_row``, the new chat's ``runtime.operator.conversation.list`` row.
    """
    from agent_runtime.chats import CREATE_CONVERSATION_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS

    required = ("persona_id", "persona_instance_id", "client_scope", "install_id")
    missing_identity = any(not isinstance(params.get(key), str) or not params[key].strip() for key in required)
    if set(params) - set(CREATE_CONVERSATION_METHOD_PARAMS) or missing_identity:
        return err(rid, ERR_INVALID_PARAMS, "An independent conversation requires its owner and creation parameters.")
    return _open_chat_request(rid, {**params, "new_session": True}, context, select_session=False)


def _open_chat_request(rid: Any, params: dict, context: RpcContext | None, *, select_session: bool = True) -> dict:
    from agent_runtime.chat_tools import bind_launcher_link, launcher_link_of, reset_launcher_link
    from agent_runtime.chats import perform_persona_instance_open_chat

    # h-chatperf: the open's chat-actor prewarm asks THIS connection for its app
    # functions before it builds, so its tool contract is the first turn's.
    link_token = bind_launcher_link(
        launcher_link_of(context.launcher_request if context is not None else None)
    )
    try:
        outcome = perform_persona_instance_open_chat(
            params, caller=context.caller if context is not None else None,
            select_session=select_session,
        )
    finally:
        reset_launcher_link(link_token)
    if outcome.refusal is not None:
        return open_chat_refused(rid, outcome.refusal)
    if isinstance(outcome.result.get("chat_row"), dict):
        from agent_runtime.serve.rpc.serve_rpc.instance_history import row_readable_by

        # The account list's caller stamp, so the create's row is the row that list shows THIS caller.
        outcome.result["chat_row"]["readable"] = row_readable_by(context.caller if context is not None else None)
    return ok(rid, outcome.result)


# ── runtime.persona.prewarm ──────────────────────────────────────────────────


@method("runtime.persona.prewarm", tier=TIER_READ)
def _runtime_persona_prewarm(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Fill this persona type's visibility memos BEFORE a create needs them.

    Params: ``persona_id`` (required); ``correlation_id`` (optional, echoed).

    Result::

        {persona_id, accepted: true, state: "started" | "already_running",
         correlation_id?}

    Fire-and-forget by contract. The reply says a warm was ACCEPTED, never that
    it finished — the whole point is that the caller (the launcher, on palette
    open) is doing something else while it runs, and a caller that awaited the
    warm would have moved the cold cost rather than removed it. So there is no
    completion field to wait on and none is coming: the observable effect is the
    NEXT ``runtime.agent.create``'s ``phases.instance_ms``, which the drop log
    already prints.

    Additive in the strongest sense. It registers a new method rather than
    changing one, it writes no store state, emits no event and mints no id, and
    a runtime nobody ever calls it on behaves exactly as it does today. A client
    that does not find ``runtime.persona.prewarm`` in the ``rpc`` manifest block
    simply keeps paying the cold create — which is why the contract integer does
    not move for it (see :func:`manifest`).

    Why the refusals are the CREATE's refusals. ``persona_not_found`` /
    ``persona_roster_unavailable`` come out of ``agent_create``'s own spellings,
    codes included, so a launcher that prewarms an id and then creates it can
    never be told two different stories about that id. The one reason this verb
    owns alone is ``profile_persona_not_prewarmable`` — the D-U1 carve-out the
    create accepts and a prewarm provably cannot serve; the service docstring
    says why.

    A failure INSIDE the warm never reaches here. It happens on the worker,
    after this frame is already on the wire, and is swallowed-and-logged there:
    a cache that did not fill costs latency, never correctness.

    On the inline-dispatch budget. ``serve.py`` answers this lane on the reader
    loop itself, on the stated grounds that a method touches a handful of small
    JSON files and is done before the loop misses anything. That still holds:
    the only synchronous work here is the roster read that decides accept-vs-
    refuse, which is the same read ``runtime.agent.create`` already performs
    inline on the same loop. The seconds — registry populate, toolset sweep,
    readiness — are exactly what moves to the worker, which is the point.
    """

    from agent_runtime.chat_turn import request_persona_prewarm

    outcome = request_persona_prewarm(params)
    if outcome.refusal is not None:
        return chat_turn_refused(rid, outcome.refusal)
    return ok(rid, outcome.result)


# ── runtime.chat.message / runtime.chat.steer ────────────────────────────────
#
# Gateway Stage 3. The plan's Stage 3 sketch said "RPC where methods exist,
# op/argv lane otherwise — same union", and that union has a hole a device falls
# through: ``mission.chat.*`` has no methods, it lowers to argv, and Stage 1
# REFUSES the argv lane to devices outright (``serve.py``'s ``_is_gateway``
# branch — the refusal that stops a ``read`` device from sending as argv what it
# was refused on the method lane). A remote device therefore could not send a
# chat turn at all, and chat is what this gateway is for.
#
# So the two chat-turn verbs are ported to the method lane, which is the
# direction ``archive/runtime-rpc-call-half.md`` already had, and the scope is
# deliberately those two and not the argv surface. The local stdio lane keeps
# its argv path byte-for-byte: nothing here changes how the launcher's local
# session sends a turn today.


@method("runtime.chat.message", tier=TIER_CONSOLE)
def _runtime_chat_message(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Send ONE Mission Control chat turn. Accepts and hands off; never blocks.

    Params: ``turn_request_id``, ``persona_id``, ``message`` (required);
    ``session_id``, ``persona_instance_id``, ``workspace_id``, ``title``,
    ``new_session``, ``stream``, ``prepare_spoken_reply``, ``max_seconds``, ``correlation_id`` (optional).

    Result::

        {turn_request_id, request_id, accepted: true, state: "accepted",
         verb, idempotent_replay, settled, exit_code?, correlation_id?}

    **The ack is an ACCEPT, not a reply**, and that is forced by the lane rather
    than chosen: this dispatcher answers INLINE on the reader loop (see the
    method-lane comment in ``serve.py``, which names chat turns as the reason
    the worker pool exists), so a method that ran a turn would stall every other
    client attached to this serve for its whole length. The turn's frames —
    deltas when ``stream`` is asked for, the final ``--json`` payload always —
    ride the existing per-request frame lane under the returned ``request_id``,
    which is the same lane the local launcher already reads. No second streaming
    transport is invented; the socket lane has carried per-request frames since
    it existed.

    **Tier: ``console``, and honestly rather than conveniently.** The tempting
    read is that a chat turn is not a level mutation, so it should be something
    softer — and R11's own sentence ("a paired console device may chat") can be
    satisfied by a new ``chat`` word. It should not be, for two reasons. The
    first is what the verb DOES: a chat turn runs an agent with tools. It can
    write files, spawn dispatches, install skills and place agents, so a tier
    below ``console`` would be a door around ``console`` — the ``read`` device
    refused ``runtime.agent.retire`` could ask an agent to retire one. The
    second is mechanical and would have bitten immediately:
    ``call_authorization.authorize_call``'s device arm is an EQUALITY against
    the stored word, not an ordering, so a new ``chat`` tier would have refused
    every already-paired ``console`` device the very thing R11 says it may do.
    Declaring chat at ``console`` satisfies R11 exactly, keeps the vocabulary at
    two words, and changes no predicate. If an ``admin``/``chat`` vocabulary is
    ever wanted it is still R11's question, and the honest first move there is
    to make the device arm an ordering — which is a decision, not a constant.

    **Exactly-once, and the correction it rests on.** The plan records that
    mission-chat send has no server-side dedupe ("no ``turn_request_id``
    anywhere", re-verified 2026-08-27). The grep was right and the conclusion
    was wrong: mission chat has carried exactly-once under the name
    ``client_message_id`` plus the per-session turn journal since the 2026-08-24
    incident, replying ``idempotent_replay: True`` with the committed reply,
    ``chat_turn_duplicate_in_flight`` while the turn runs, and
    ``chat_turn_may_have_run`` when its model call may have happened and no reply was recorded.
    ``turn_request_id`` is therefore not a second key — it is passed to
    ``--client-message-id`` unchanged, so the journal that already owns this
    keys on exactly what the device sent. The durable acceptance receipt
    covers both the window before the journal's first write and resends
    after the journal trims settled turns. See doc 05 for the restore boundary.

    A TRANSLATION SHIM, exactly like ``_runtime_agent_create`` — with the shim
    landing one step lower. Mission chat's service is an argparse handler, not a
    ``perform_*`` function, and its one existing second door
    (``dispatch_delivery.deliver_via_mission_chat``) reaches it by building a
    namespace. This door builds ARGV, which the worker dispatches through the
    same argparse tree a local send uses, so a remote turn and a local turn are
    the same execution rather than two implementations that agree today.
    """

    from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
    from agent_runtime.serve.rpc.serve_rpc.chat_send_params import perform_chat_turn_from_params

    outcome = perform_chat_turn_from_params(
        params,
        verb=CHAT_MESSAGE_METHOD,
        spawn=None if context is None else context.spawn_chat_turn,
    )
    if outcome.refusal is not None:
        return chat_turn_refused(rid, outcome.refusal)
    return ok(rid, outcome.result)


@method("runtime.chat.steer", tier=TIER_CONSOLE)
def _runtime_chat_steer(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Steer the chat turn currently running on a root. Accepts and hands off.

    Params: ``turn_request_id``, ``session_id``, ``message`` (required);
    ``persona_id``, ``persona_instance_id``, ``correlation_id`` (optional).

    Result: ``runtime.chat.message``'s, with ``verb`` naming this method.

    Everything in that method's docstring applies here — the accept-not-reply
    contract, the ``console`` tier, and the ``turn_request_id`` →
    ``client_message_id`` identity — and one thing is specific to steer:
    ``harness mission-chat steer`` already REQUIRES ``--client-message-id``,
    where the send merely accepts it. So the remote steer is the verb whose
    exactly-once key was never optional, and the reservation over it is the
    accept-window cover rather than the key itself.

    It rides the worker lane rather than answering inline even though a steer is
    cheap, and that is a deliberate uniformity: ``_CHAT_TURN_COMMANDS`` in
    ``serve.py`` counts BOTH ``mission-chat message`` and ``mission-chat steer``
    as in-flight chat turns for the drain ledger, and a steer that skipped the
    worker would be a chat turn the recycle protection could not see.
    """

    from agent_runtime.chat_turn import CHAT_STEER_METHOD
    from agent_runtime.serve.rpc.serve_rpc.chat_send_params import perform_chat_turn_from_params

    outcome = perform_chat_turn_from_params(
        params,
        verb=CHAT_STEER_METHOD,
        spawn=None if context is None else context.spawn_chat_turn,
    )
    if outcome.refusal is not None:
        return chat_turn_refused(rid, outcome.refusal)
    return ok(rid, outcome.result)

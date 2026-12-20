"""The chat-family method twins: history, instance create, turn resolve, queue skill, delete.

Argv census rows 11-15 (launcher ``argv-census-full-2026-10-03.md``): every
chat open and first send rode argv, so none of them could reach a REMOTE aim
(R-D23 refuses argv to one). Each method calls the one implementation in
:mod:`agent_runtime.chats.live_log.chat_verbs` and returns the argv verb's ``--json`` row
verbatim on success.

**Refusals.** The row's ``error`` is the message; ``data.reason`` is its
``error_kind`` (else its ``reason``, else its ``status``, else
``<verb>_refused``); every other key on the row rides ``data`` unchanged —
``next_expected``, ``lease_owner``, ``rejected_skills``. The code comes from
:data:`REFUSAL_CODES`; an untyped refusal is the request being wrong
(``ERR_INVALID_PARAMS``), the ``persona_open_chat`` rule.

**Tiers.** All five are ``console``. Four write. History is the one row worth
arguing: it writes nothing, but it hands back transcript text, and the read tier
is open to ``unknown`` — every transcript read is ``console`` for the same reason. None is on ``LOCAL_CONSOLE_METHODS``: a paired console device
working the chats of the install it is aimed at is the feature.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.twin_params import CHAT_VERB_METHOD_PARAMS

__layer__ = "lanes"

__all__ = [
    "REFUSAL_CODES",
    "_runtime_chat_clarify_dismiss",
    "_runtime_chat_queue_skill",
    "_runtime_chat_turn_audit",
    "_runtime_chat_turn_resolve",
    "_runtime_persona_chat_archive",
    "_runtime_persona_chat_delete",
    "_runtime_persona_chat_history",
    "_runtime_persona_chat_history_search",
    "_runtime_persona_chat_queue",
    "_runtime_persona_chat_unarchive",
    "_runtime_persona_instance_create",
    "rename_saved_chat",
    "set_chat_standing_rule_method",
    "row_reply",
]

#: ``data.reason`` -> JSON-RPC code, for every typed reason the five rows carry.
REFUSAL_CODES: dict[str, int] = {
    "content_changed": ERR_CONFLICT,
    "content_unavailable": ERR_NOT_FOUND,
    "conversation_owner_changed": ERR_CONFLICT,
    "invalid_request": ERR_INVALID_PARAMS,
    "skills_not_loadable": ERR_INVALID_PARAMS,
    "placement_id_not_discriminable": ERR_INVALID_PARAMS,
    "placing_door_moved": ERR_INVALID_PARAMS,
    "chat_is_loaded": ERR_CONFLICT,
    "invalid_client_scope": ERR_INVALID_PARAMS,
    "not_found": ERR_NOT_FOUND,
    "persona_not_found": ERR_NOT_FOUND,
    "persona_instance_not_found": ERR_NOT_FOUND,
    "foreign_chat_session": ERR_CONFLICT,
    "chat_busy": ERR_CONFLICT,
    "chat_title_unavailable": ERR_CONFLICT,
    "chat_turn_resolution_mismatch": ERR_CONFLICT,
    "retired_persona_instance": ERR_CONFLICT,
    "needs_operator_confirm": ERR_CONFLICT,
    "chat_session_db_unavailable": ERR_HANDLER_FAILED,
    "chat_session_persist_failed": ERR_HANDLER_FAILED,
    "persona_roster_unavailable": ERR_HANDLER_FAILED,
    "session_db_unavailable": ERR_HANDLER_FAILED,
    "session_db_read_failed": ERR_HANDLER_FAILED,
    "chat_scope_unresolved": ERR_HANDLER_FAILED,
    "chat_scope_mismatch": ERR_CONFLICT,
    "invalid_history_cursor": ERR_INVALID_PARAMS,
    "mission_chat_door_unbound": ERR_HANDLER_FAILED,
    "chat_verb_payload_missing": ERR_HANDLER_FAILED,
    "clarify_store_unavailable": ERR_HANDLER_FAILED,
    "invalid_params": ERR_INVALID_PARAMS,
    "not_a_chat_root": ERR_INVALID_PARAMS,
    "standing_rule_empty": ERR_INVALID_PARAMS,
    "standing_rule_too_long": ERR_INVALID_PARAMS,
    "standing_rule_revision_conflict": ERR_CONFLICT,
    "standing_rule_unreadable": ERR_HANDLER_FAILED,
}


def row_reply(rid: Any, row: dict, verb: str) -> dict:
    """The argv row as a frame: ``ok`` true is the result, anything else a refusal."""
    if row.get("ok") is True:
        return ok(rid, row)
    reason = str(row.get("error_kind") or row.get("reason") or row.get("status") or f"{verb}_refused")
    data = {key: value for key, value in row.items() if key not in {"ok", "error"}}
    data["reason"] = reason
    return err(rid, REFUSAL_CODES.get(reason, ERR_INVALID_PARAMS), str(row.get("error") or reason), data)


def _invalid(rid: Any, verb: str, message: str) -> dict:
    return row_reply(rid, {"ok": False, "error_kind": "invalid_request", "error": message}, verb)


def _params(params: Any) -> dict:
    return params if isinstance(params, dict) else {}


def _caller(context: RpcContext | None):
    return context.caller if context is not None else None


def _asker_scope(params: dict) -> tuple[str | None, dict | None]:
    """The request's checked ``client_scope`` (the dispatcher already held a paired device to its
    account), or the ``invalid_client_scope`` row."""
    from agent_runtime.chats import ConversationOwnerError, request_client_scope

    try:
        return request_client_scope(params), None
    except ConversationOwnerError as exc:
        return None, {"ok": False, "error_kind": exc.reason, "error": "client_scope is not an account scope"}


@method("runtime.persona.chat.history", tier=TIER_CONSOLE)
def _runtime_persona_chat_history(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness persona chat history``. Params: ``session_id`` (required),
    ``limit`` (int, clamped 1..40), ``before`` (the previous page's cursor), ``client_scope`` (a
    scoped caller reads its account's chat or an untagged one; another account's is refused
    ``conversation_owner_changed``)."""
    from agent_runtime.chats import persona_chat_history_page

    params = _params(params)
    session_id, limit, before = params.get("session_id"), params.get("limit"), params.get("before")
    if (
        not isinstance(session_id, str)
        or not session_id.strip()
        or (limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)))
        or (before is not None and not isinstance(before, str))
    ):
        return _invalid(rid, "history", "session_id (string) is required; limit is an integer, before a string")
    asker, refused = _asker_scope(params)
    if refused is not None:
        return row_reply(rid, refused, "history")
    return row_reply(rid, persona_chat_history_page(session_id.strip(), limit=limit, before=before,
                                                    client_scope=asker), "history")


@method("runtime.persona.chat.queue", tier=TIER_CONSOLE)
def _runtime_persona_chat_queue(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The sends still waiting on a chat, so a reopened chat lists them in order. Params: ``session_id``
    (required, the chat root), ``client_scope``; any other key is refused. Same tier and owner rule as the
    history read. Answer: ``session_id``, ``root_chat_session_id`` and ``entries``, each ``{position,
    client_message_id, state, queued_at, preview, attachments}`` (``chat_turn.queued_send_listing``)."""
    from agent_runtime.chats import persona_chat_send_queue
    from agent_runtime.serve.rpc.serve_rpc.twin_params import CHAT_VERB_METHOD_PARAMS

    params = _params(params)
    session_id = params.get("session_id")
    if (
        set(params) - set(CHAT_VERB_METHOD_PARAMS["runtime.persona.chat.queue"])
        or not isinstance(session_id, str)
        or not session_id.strip()
    ):
        return _invalid(rid, "queue", "session_id (string) is required; client_scope is the only other key")
    asker, refused = _asker_scope(params)
    if refused is not None:
        return row_reply(rid, refused, "queue")
    return row_reply(rid, persona_chat_send_queue(session_id.strip(), client_scope=asker), "queue")


@method("runtime.persona.chat.history.search", tier=TIER_CONSOLE)
def _runtime_persona_chat_history_search(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Search one conversation's history; hits open through ``runtime.persona.chat.history``.
    Params: ``session_id`` and ``query`` (required), ``limit`` (int, clamped 1..20),
    ``before`` (the previous page's ``next_before``), ``client_scope``. Same tier and owner rule as
    the history read."""
    from agent_runtime.chats import persona_chat_history_search

    params = _params(params)
    session_id, query = params.get("session_id"), params.get("query")
    limit, before = params.get("limit"), params.get("before")
    if (
        not isinstance(session_id, str)
        or not session_id.strip()
        or not isinstance(query, str)
        or (limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)))
        or (before is not None and not isinstance(before, str))
    ):
        return _invalid(rid, "search", "session_id and query (strings) are required; limit is an integer, before a string")
    asker, refused = _asker_scope(params)
    if refused is not None:
        return row_reply(rid, refused, "search")
    return row_reply(rid, persona_chat_history_search(session_id.strip(), query, limit=limit, before=before,
                                                      client_scope=asker), "search")


@method("runtime.persona.instance.create", tier=TIER_CONSOLE)
def _runtime_persona_instance_create(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness persona instance create`` — see :mod:`agent_runtime.chats.live_log.chat_verbs.instance_create`."""
    from agent_runtime.chats import create_persona_instance

    row = create_persona_instance(_params(params), caller=_caller(context))
    return row_reply(rid, row, "instance_create")


@method("runtime.chat.turn.resolve", tier=TIER_CONSOLE)
def _runtime_chat_turn_resolve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness mission-chat turn-resolve``. Params: ``session_id``,
    ``client_message_id``, ``action`` (``dismiss``), ``persona_instance_id`` (all
    required); ``turn_id`` (absent: the turn the sender's ``client_message_id`` names; given: it must
    be that turn's own); ``reason``; ``client_scope`` (a scoped caller resolves only a turn in a chat
    its scope owns)."""
    from agent_runtime.chats import resolve_chat_turn

    params = _params(params)
    row = resolve_chat_turn(
        session_id=params.get("session_id"),
        client_message_id=params.get("client_message_id"),
        **({"turn_id": params["turn_id"]} if "turn_id" in params else {}),
        action=params.get("action"),
        persona_instance_id=params.get("persona_instance_id"),
        reason=params.get("reason"),
        # Passed only when named, so the argv twin and this verb reach the one implementation alike.
        **({"client_scope": params["client_scope"]} if "client_scope" in params else {}),
    )
    return row_reply(rid, row, "turn_resolve")


@method("runtime.chat.clarify.dismiss", tier=TIER_CONSOLE)
def _runtime_chat_clarify_dismiss(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Close an agent's waiting question without answering it — see
    :mod:`agent_runtime.chats.live_log.chat_verbs.clarify_dismiss`. Params: ``session_id`` and ``clarify_token``
    (the chat read's ``clarify.clarify_token``), both required; ``client_scope`` (a scoped caller
    dismisses only in a chat its scope owns). Method-lane only."""
    from agent_runtime.chats import dismiss_clarify_question

    params = _params(params)
    row = dismiss_clarify_question(
        session_id=params.get("session_id"),
        clarify_token=params.get("clarify_token"),
        **({"client_scope": params["client_scope"]} if "client_scope" in params else {}),
    )
    return row_reply(rid, row, "clarify_dismiss")


@method("runtime.chat.queue_skill", tier=TIER_CONSOLE)
def _runtime_chat_queue_skill(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness mission-chat queue-skill``. Params: ``persona_id``,
    ``session_id``, and ``skills`` (a list) or ``skill`` (one string), all
    required; ``persona_instance_id``; ``client_scope`` (a scoped caller queues only onto a chat
    its account owns or an untagged one)."""
    from agent_runtime.chats import queue_skills_next_turn

    params = _params(params)
    asker, refused = _asker_scope(params)
    if refused is not None:
        return row_reply(rid, refused, "queue_skill")
    skills, one = params.get("skills"), params.get("skill")
    if (skills is not None and not isinstance(skills, list)) or (one is not None and not isinstance(one, str)):
        return _invalid(rid, "queue_skill", "skills is a list and skill a string")
    row = queue_skills_next_turn(
        persona_id=params.get("persona_id"),
        session_id=params.get("session_id"),
        skills=[*([one] if one else []), *(skills or [])],
        persona_instance_id=params.get("persona_instance_id"),
        # Passed only when named, so the argv twin and this verb reach the one implementation alike.
        **({"client_scope": asker} if asker is not None else {}),
    )
    return row_reply(rid, row, "queue_skill")


@method("runtime.persona.chat.delete", tier=TIER_CONSOLE)
def _runtime_persona_chat_delete(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness persona chat delete`` — see :mod:`agent_runtime.chats.live_log.chat_verbs.delete`."""
    from agent_runtime.chats import delete_persona_chat

    return row_reply(rid, delete_persona_chat(_params(params), caller=_caller(context)), "delete")


@method("runtime.persona.chat.archive", tier=TIER_CONSOLE)
def _runtime_persona_chat_archive(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Hide one saved agent chat from the Chat history; recoverable — see
    :mod:`agent_runtime.chats.live_log.chat_verbs.archive`. Refused on a running turn and on an instance's loaded chat."""
    from agent_runtime.chats import set_persona_chat_archived

    return row_reply(rid, set_persona_chat_archived(_params(params), archived=True, caller=_caller(context)),
                     "archive")


@method("runtime.persona.chat.unarchive", tier=TIER_CONSOLE)
def _runtime_persona_chat_unarchive(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Bring an archived agent chat back into the Chat history (its whole lineage, every message kept)."""
    from agent_runtime.chats import set_persona_chat_archived

    return row_reply(rid, set_persona_chat_archived(_params(params), archived=False, caller=_caller(context)),
                     "unarchive")


@method("runtime.persona.chat.rename", tier=TIER_CONSOLE)
def rename_saved_chat(rid: Any, params: dict, _context: RpcContext | None = None) -> dict:
    """Set the title of the exact saved agent chat for the requesting account."""
    from agent_runtime.chats import rename_persona_chat

    return row_reply(rid, rename_persona_chat(_params(params)), "rename")


_RULE_SET_KEYS = frozenset(CHAT_VERB_METHOD_PARAMS["runtime.persona.chat.rule.set"])


@method("runtime.persona.chat.rule.set", tier=TIER_CONSOLE)
def set_chat_standing_rule_method(rid: Any, params: dict, _context: RpcContext | None = None) -> dict:
    """Set or clear a chat's standing rule (``agent_runtime.chats.set_chat_standing_rule``). Params, exactly:
    ``session_id`` (the chat root), ``text`` (a string, or null to clear), ``expected_revision`` (int >= 0; 0 =
    no rule set yet), ``client_scope`` (optional: a scoped caller sets its account's chat or an untagged one).
    Answers ``{"ok", "session_id", "standing_rule": {"text", "revision"}}``."""
    from agent_runtime.chats import ConversationOwnerError, StandingRuleRefused, request_client_scope, \
        set_chat_standing_rule

    params = _params(params)
    session_id, expected = params.get("session_id"), params.get("expected_revision")
    unknown = sorted(set(params) - _RULE_SET_KEYS)
    if unknown or not isinstance(session_id, str) or not session_id.strip() or "text" not in params \
            or isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
        return row_reply(rid, {"ok": False, "error_kind": "invalid_params", "unknown_keys": unknown,
                               "error": "session_id, text and expected_revision are required; no other keys."},
                         "rule_set")
    try:
        answer = set_chat_standing_rule(session_id=session_id, text=params["text"], expected_revision=expected,
                                        client_scope=request_client_scope(params))
    except ConversationOwnerError as exc:
        return row_reply(rid, {"ok": False, "error_kind": exc.reason, "error": "Invalid conversation owner."},
                         "rule_set")
    except StandingRuleRefused as exc:
        return row_reply(rid, {"ok": False, "session_id": session_id, "error_kind": exc.reason, "error": str(exc),
                               **exc.facts}, "rule_set")
    return ok(rid, answer)


@method("runtime.persona.chat.content", tier=TIER_CONSOLE)
def _runtime_persona_chat_content(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Read a bounded text window through the existing transcript authority."""
    from agent_runtime.chats import read_chat_content

    return row_reply(rid, read_chat_content(_params(params)), "content")


@method("runtime.chat.turn_audit", tier=TIER_CONSOLE)
def _runtime_chat_turn_audit(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness mission-chat audit`` — see :mod:`agent_runtime.chats.live_log.chat_verbs.turn_audit`. Console tier:
    it hands back commands and paths. Params: ``persona_instance_id`` / ``session_id`` / ``turn_id``
    (one required), ``limit`` (int, clamped 1..200), ``client_scope`` (a scoped caller sees only
    the turns of chats its account may read)."""
    from agent_runtime.chats import turn_audit

    params = _params(params)
    limit = params.get("limit")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)):
        return _invalid(rid, "turn_audit", "limit is an integer")
    asker, refused = _asker_scope(params)
    if refused is not None:
        return row_reply(rid, refused, "turn_audit")
    row = turn_audit(
        persona_instance_id=params.get("persona_instance_id"),
        session_id=params.get("session_id"),
        turn_id=params.get("turn_id"),
        limit=limit,
        client_scope=asker,
    )
    return row_reply(rid, row, "turn_audit")

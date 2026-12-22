"""A chat's standing rule and its turns' audit.

**Refusals.** The row's ``error`` is the message; ``data.reason`` is its ``error_kind`` (else its ``reason``,
else its ``status``, else ``<verb>_refused``); every other key on the row rides ``data`` unchanged. The code is
``chats.chat_refusal_code(reason)``.

**Tiers.** Both are ``console``: one writes, the other hands back commands and paths.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve import RpcContext, err, ok
from agent_runtime.serve import method
from agent_runtime.serve import CHAT_VERB_METHOD_PARAMS

__layer__ = "lanes"

__all__ = [
    "_runtime_chat_turn_audit",
    "set_chat_standing_rule_method",
    "row_reply",
]

def row_reply(rid: Any, row: dict, verb: str) -> dict:
    """The argv row as a frame: ``ok`` true is the result, anything else a refusal."""
    if row.get("ok") is True:
        return ok(rid, row)
    reason = str(row.get("error_kind") or row.get("reason") or row.get("status") or f"{verb}_refused")
    data = {key: value for key, value in row.items() if key not in {"ok", "error"}}
    data["reason"] = reason
    from agent_runtime.chats import chat_refusal_code

    return err(rid, chat_refusal_code(reason), str(row.get("error") or reason), data)


def _invalid(rid: Any, verb: str, message: str) -> dict:
    return row_reply(rid, {"ok": False, "error_kind": "invalid_request", "error": message}, verb)


def _params(params: Any) -> dict:
    return params if isinstance(params, dict) else {}


_RULE_SET_KEYS = frozenset(CHAT_VERB_METHOD_PARAMS["runtime.persona.chat.rule.set"])


@method("runtime.persona.chat.rule.set", tier=TIER_CONSOLE)
def set_chat_standing_rule_method(rid: Any, params: dict, _context: RpcContext | None = None) -> dict:
    """Set or clear a chat's standing rule (``agent_runtime.chats.set_chat_standing_rule``). Params, exactly:
    ``session_id`` (the chat root), ``text`` (a string, or null to clear), ``expected_revision`` (int >= 0; 0 =
    no rule set yet), ``client_scope`` (optional: a scoped caller sets its account's chat or an untagged one).
    Answers ``{"ok", "session_id", "standing_rule": {"text", "revision"}}``."""
    from agent_runtime.chats import request_client_scope, set_chat_standing_rule

    params = _params(params)
    session_id, expected = params.get("session_id"), params.get("expected_revision")
    unknown = sorted(set(params) - _RULE_SET_KEYS)
    if unknown or not isinstance(session_id, str) or not session_id.strip() or "text" not in params \
            or isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
        return row_reply(rid, {"ok": False, "error_kind": "invalid_params", "unknown_keys": unknown,
                               "error": "session_id, text and expected_revision are required; no other keys."},
                         "rule_set")
    return ok(rid, set_chat_standing_rule(session_id=session_id, text=params["text"], expected_revision=expected,
                                          client_scope=request_client_scope(params)))


@method("runtime.chat.turn_audit", tier=TIER_CONSOLE)
def _runtime_chat_turn_audit(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness mission-chat audit`` — see :mod:`agent_runtime.chat_views.audit`. Console tier:
    it hands back commands and paths. Params: ``persona_instance_id`` / ``session_id`` / ``turn_id``
    (one required), ``limit`` (int, clamped 1..200), ``client_scope`` (a scoped caller sees only
    the turns of chats its account may read)."""
    from agent_runtime.chats import request_client_scope
    from agent_runtime.chat_views import turn_audit

    params = _params(params)
    limit = params.get("limit")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)):
        return _invalid(rid, "turn_audit", "limit is an integer")
    row = turn_audit(
        persona_instance_id=params.get("persona_instance_id"),
        session_id=params.get("session_id"),
        turn_id=params.get("turn_id"),
        limit=limit,
        client_scope=request_client_scope(params),
    )
    return row_reply(rid, row, "turn_audit")

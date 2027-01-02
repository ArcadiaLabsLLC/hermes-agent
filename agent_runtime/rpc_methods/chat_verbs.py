"""A chat's standing rule, what a chat begins with, and its turns' audit.

**Refusals.** The row's ``error`` is the message; ``data.reason`` is its ``error_kind`` (else its ``reason``,
else its ``status``, else ``<verb>_refused``); every other key on the row rides ``data`` unchanged. The code is
``chat_refusal_codes.chat_refusal_code(reason)``.

**Tiers.** Each is ``console``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve_methods import RpcContext, defer_or_inline, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.serve_methods import CHAT_VERB_METHOD_PARAMS

__layer__ = "lanes"

__all__ = [
    "begin_chat_method",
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
    from agent_runtime.rpc_methods.chat_refusal_codes import chat_refusal_code

    return err(rid, chat_refusal_code(reason), str(row.get("error") or reason), data)


def _invalid(rid: Any, verb: str, message: str) -> dict:
    return row_reply(rid, {"ok": False, "error_kind": "invalid_request", "error": message}, verb)


def _params(params: Any) -> dict:
    return params if isinstance(params, dict) else {}


_RULE_SET_KEYS = frozenset(CHAT_VERB_METHOD_PARAMS["runtime.persona.chat.rule.set"])


@method("runtime.persona.chat.rule.set", tier=TIER_CONSOLE)
def set_chat_standing_rule_method(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Set or clear a chat's standing rule (``agent_runtime.chat_settings.set_chat_standing_rule``). Params, exactly:
    ``session_id`` (the chat root), ``text`` (a string, or null to clear), ``expected_revision`` (int >= 0; 0 =
    no rule set yet), ``client_scope`` (optional: a scoped caller sets its account's chat or an untagged one).
    Answers ``{"ok", "session_id", "standing_rule": {"text", "revision"}}``."""
    from agent_runtime.chats import request_client_scope
    from agent_runtime.chat_settings import set_chat_standing_rule

    params = _params(params)
    session_id, expected = params.get("session_id"), params.get("expected_revision")
    unknown = sorted(set(params) - _RULE_SET_KEYS)
    if unknown or not isinstance(session_id, str) or not session_id.strip() or "text" not in params \
            or isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
        return row_reply(rid, {"ok": False, "error_kind": "invalid_params", "unknown_keys": unknown,
                               "error": "session_id, text and expected_revision are required; no other keys."},
                         "rule_set")
    scope = request_client_scope(params)
    return defer_or_inline(rid, "runtime.persona.chat.rule.set", context, lambda: ok(rid, set_chat_standing_rule(
        session_id=session_id, text=params["text"], expected_revision=expected, client_scope=scope)))


_BEGIN_KEYS = frozenset(CHAT_VERB_METHOD_PARAMS["runtime.persona.chat.begin"])


@method("runtime.persona.chat.begin", tier=TIER_CONSOLE)
def begin_chat_method(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Say what a chat begins with, before a person writes in it (``agent_runtime.chat_settings.begin_chat``). Params,
    exactly: ``session_id`` (the chat root), ``story`` (optional bool), ``opening`` (optional text), ``lore`` (optional
    list of file ids), ``client_scope`` (as the standing rule's). Answers ``{"ok", "session_id", "begins": {"story",
    "opening", "lore"}}``; other facts than it has, or a chat somebody wrote in: ``chat_has_begun``."""
    from agent_runtime.chats import request_client_scope
    from agent_runtime.chat_history import newest_chat
    from agent_runtime.chat_settings import begin_chat

    params = _params(params)
    session_id, unknown = params.get("session_id"), sorted(set(params) - _BEGIN_KEYS)
    if unknown or not isinstance(session_id, str) or not session_id.strip():
        return row_reply(rid, {"ok": False, "error_kind": "invalid_params", "unknown_keys": unknown,
                               "error": "session_id is required; story, opening and lore may follow, no other keys."},
                         "begin")
    scope = request_client_scope(params)
    return defer_or_inline(rid, "runtime.persona.chat.begin", context, lambda: ok(rid, begin_chat(
        session_id=session_id, story=params.get("story"), opening=params.get("opening"), lore=params.get("lore"),
        client_scope=scope, newest=lambda instance, account, but: newest_chat(
            SimpleNamespace(unbounded=False, scope=account), instance, but=but))))

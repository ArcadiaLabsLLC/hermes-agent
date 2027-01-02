"""A chat's standing rule, scene and setup, what a chat begins with, and its turns' audit.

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
    "set_chat_scene_method",
    "set_chat_setup_method",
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


def _set_fact(rid: Any, name: str, params: Any, context: RpcContext | None, save: str, *fields: str) -> dict:
    """One set of a fact of a chat: ``session_id``, *fields* and ``expected_revision``, all there, ``client_scope`` and
    no other key. *save* is its writer on the ``chat_settings`` door."""
    from agent_runtime import chat_settings
    from agent_runtime.chats import request_client_scope

    params = _params(params)
    session_id, expected = params.get("session_id"), params.get("expected_revision")
    unknown = sorted(set(params) - set(CHAT_VERB_METHOD_PARAMS[name]))
    if unknown or not isinstance(session_id, str) or not session_id.strip() or any(f not in params for f in fields) \
            or isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
        needed = ", ".join(("session_id", *fields))
        return row_reply(rid, {"ok": False, "error_kind": "invalid_params", "unknown_keys": unknown,
                               "error": f"{needed} and expected_revision are required; no other keys."}, save)
    scope = request_client_scope(params)
    values = {field: params[field] for field in fields}
    return defer_or_inline(rid, name, context, lambda: ok(rid, getattr(chat_settings, save)(
        session_id=session_id, **values, expected_revision=expected, client_scope=scope)))


@method("runtime.persona.chat.rule.set", tier=TIER_CONSOLE)
def set_chat_standing_rule_method(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Set or clear a chat's standing rule (``agent_runtime.chat_settings.set_chat_standing_rule``). Params, exactly:
    ``session_id`` (the chat root), ``text`` (a string, or null to clear), ``expected_revision`` (int >= 0; 0 =
    no rule set yet), ``client_scope`` (optional: a scoped caller sets its account's chat or an untagged one).
    Answers ``{"ok", "session_id", "standing_rule": {"text", "revision"}}``."""
    return _set_fact(rid, "runtime.persona.chat.rule.set", params, context, "set_chat_standing_rule", "text")


@method("runtime.persona.chat.scene.set", tier=TIER_CONSOLE)
def set_chat_scene_method(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Set or clear one writer's part of a chat's scene (``agent_runtime.chat_settings.set_chat_scene``). Params as the
    standing rule's and ``by``, the writer's stable id and no name to show: ``you``, or a kind and an id in small letters,
    digits and ``-`` (``world:mission-control``; ``narrator:`` is Hermes' own); ``expected_revision`` is that part's.
    Answers ``{"ok", "session_id", "scene": [{"by", "text", "revision"}]}``, a cleared part with ``text`` null."""
    return _set_fact(rid, "runtime.persona.chat.scene.set", params, context, "set_chat_scene", "by", "text")


@method("runtime.persona.chat.setup.set", tier=TIER_CONSOLE)
def set_chat_setup_method(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Set a chat's whole setup (``agent_runtime.chat_settings.set_chat_setup``): ``setup`` is ``{"memory",
    "narrators"}``, or null for that of a new chat; the rest as the standing rule's. Answers ``{"ok", "session_id",
    "setup": {"memory", "narrators", "revision"}}``."""
    return _set_fact(rid, "runtime.persona.chat.setup.set", params, context, "set_chat_setup", "setup")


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

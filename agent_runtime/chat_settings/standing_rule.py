"""A chat's standing rule: the owner-written guidance every model request of that chat carries.

One rule per chat root, kept in the root's ``model_config`` under ``standing_rule`` as
``{"text": str | None, "revision": int}``. A clear writes the tombstone ``{"text": None, "revision": n + 1}``;
the key is never deleted once set, so a revision never repeats. A move and a rewind keep it (they rewrite the
root's ``model_config`` in place); a branch drops it (``operator_history._apply_native``).

* :func:`set_chat_standing_rule` — the one writer: compare-and-set on ``expected_revision`` under
  ``chat_root_config_lock``, the chat's owner rule first, then one ``standing_rule_changed`` notice to the
  chat's readers (``chat_list_moves``).
* :func:`chat_standing_rule` — the rule a read answers (``None`` when never set).
* :func:`bind_standing_rule` — at the start of every turn, cold build and warm reuse alike, the root's CURRENT
  text goes on the agent's upstream ``ephemeral_system_prompt``, which upstream appends to the system message
  at API time only: never in the cached system prompt, the stored history or a compression summary. A clear
  (tombstone) or no rule sets ``None``, so nothing is left behind on a warm agent.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, Refusal
from agent_runtime.upstream_doors import agent_session_store, session_record_row

__layer__ = "stores"
__all__ = ["STANDING_RULE_CONFIG_KEY", "STANDING_RULE_MAX_CHARS", "StandingRuleRefused", "bind_standing_rule",
           "chat_standing_rule", "set_chat_standing_rule"]

#: The root ``model_config`` key holding the rule.
STANDING_RULE_CONFIG_KEY = "standing_rule"
#: The longest rule, in Unicode scalars of the stripped text.
STANDING_RULE_MAX_CHARS = 4000


class StandingRuleRefused(Refusal, Exception):
    """A typed refusal: ``reason`` is the wire's ``data.reason``; ``data`` rides beside it."""

    wire_codes = {"standing_rule_empty": ERR_INVALID_PARAMS, "standing_rule_too_long": ERR_INVALID_PARAMS,
                  "not_a_chat_root": ERR_INVALID_PARAMS, "standing_rule_unreadable": ERR_HANDLER_FAILED,
                  "chat_session_db_unavailable": ERR_HANDLER_FAILED}

    def __init__(self, reason: str, message: str, **data: Any):
        super().__init__(message)
        self.reason = reason
        self.data = data


def _root_config(row: Mapping[str, Any]) -> dict[str, Any]:
    raw = row.get("model_config")
    config = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
    if not isinstance(config, dict):
        raise ValueError("chat model_config is not an object")
    return config


def _stored_rule(config: Mapping[str, Any]) -> dict[str, Any] | None:
    stored = config.get(STANDING_RULE_CONFIG_KEY)
    if stored is None:
        return None
    text, revision = (stored.get("text"), stored.get("revision")) if isinstance(stored, dict) else (None, None)
    if (text is not None and not isinstance(text, str)) or isinstance(revision, bool) \
            or not isinstance(revision, int) or revision < 1:
        raise ValueError("stored standing rule is malformed")
    return {"text": text, "revision": revision}


def chat_standing_rule(session_db: Any, root_session_id: str) -> dict[str, Any] | None:
    """``{"text", "revision"}`` of chat root *root_session_id* (``text`` ``None`` after a clear), or ``None`` when
    no rule was ever set. Raises ``ValueError`` on an unreadable record: a read never guesses a rule."""

    row = session_record_row(session_db, root_session_id)
    return None if row is None else _stored_rule(_root_config(row))


def bind_standing_rule(agent: Any, root_session_id: str | None) -> None:
    """Put chat root *root_session_id*'s current rule on *agent* for this turn's model requests.

    Called once per turn by the chat-turn lane before the conversation runs, on a newly built agent and on a
    reused (prewarmed or resident) one alike. The rule is read off the agent's own chat store, now; a cleared or
    absent rule leaves ``ephemeral_system_prompt`` ``None``. An agent with no chat root is not a chat's: untouched.
    """

    if not root_session_id:
        return
    store = agent_session_store(agent)
    rule = chat_standing_rule(store, root_session_id) if store is not None else None
    # MUTATION: keep the previous value when rule is None and the after-a-clear turn row reddens.
    agent.ephemeral_system_prompt = (rule or {}).get("text") or None


def _checked_text(text: Any) -> str | None:
    if text is None:
        return None
    if not isinstance(text, str) or any(0xD800 <= ord(char) <= 0xDFFF for char in text):
        raise StandingRuleRefused("invalid_params", "text is a string of Unicode scalars, or null to clear.",
                                  field="text")
    cleaned = text.strip()
    if not cleaned:
        raise StandingRuleRefused("standing_rule_empty", "Enter a standing rule, or send null to clear it.")
    # MUTATION: compare len(text) (unstripped) and the padded-4000 row reddens.
    if len(cleaned) > STANDING_RULE_MAX_CHARS:
        raise StandingRuleRefused("standing_rule_too_long",
                                  f"A standing rule is at most {STANDING_RULE_MAX_CHARS} characters.",
                                  max_chars=STANDING_RULE_MAX_CHARS)
    return cleaned


def set_chat_standing_rule(*, session_id: str, text: str | None, expected_revision: int,
                           client_scope: str | None) -> dict[str, Any]:
    """Set (or, with ``text`` ``None``, clear) chat root *session_id*'s standing rule when its revision is still
    *expected_revision* (``0``: none set yet). Answers ``{"ok", "session_id", "standing_rule": {"text",
    "revision"}}``; raises :class:`StandingRuleRefused` (``standing_rule_revision_conflict`` with the current
    ``revision``, ``standing_rule_empty``, ``standing_rule_too_long``, ``conversation_owner_changed``,
    ``not_found``, ``not_a_chat_root``, ``chat_session_db_unavailable``, ``standing_rule_unreadable``)."""

    from agent_runtime.store import chat_root_config_lock
    from agent_runtime.chats import ChatNotFound, ConversationOwnerError, chat_in, open_chat, open_chat_writer

    cleaned = _checked_text(text)
    try:
        if client_scope is not None:  # before the lock: the answer may be another computer's
            with open_chat(session_id) as (asked, _):
                asked.require_owner(client_scope)
        with open_chat_writer(session_id) as db, chat_root_config_lock(session_id):
            if (chat := chat_in(db, session_id)) is None:
                raise ChatNotFound("session_not_found")
            # MUTATION: skip this call and the other-account row reddens.
            owner = chat.require_owner(client_scope)
            try:
                config = _root_config(chat.row)
                current = _stored_rule(config)
            except ValueError as exc:
                raise StandingRuleRefused("standing_rule_unreadable", "This chat's standing rule is unreadable.") \
                    from exc
            instance_id = chat.instance_id
            # A compression continuation names its root; the rule lives only on the root an agent chat is.
            if not chat.is_root or not instance_id:
                raise StandingRuleRefused("not_a_chat_root", "A standing rule is set on an agent chat's root.")
            revision = current["revision"] if current else 0
            # MUTATION: drop this compare and the stale-revision row reddens.
            if expected_revision != revision:
                raise StandingRuleRefused("standing_rule_revision_conflict",
                                          "The standing rule changed since it was read.", revision=revision)
            rule = {"text": cleaned, "revision": revision + 1}
            db.sessions.patch_model_config(session_id, {STANDING_RULE_CONFIG_KEY: rule})
    except ChatNotFound as exc:
        if exc.reason == "session_not_found":
            raise StandingRuleRefused("not_found", "This chat is no longer saved.") from exc
        raise StandingRuleRefused("chat_session_db_unavailable", "This chat's store could not be opened.") from exc
    except ConversationOwnerError as exc:
        if exc.reason != "session_not_found":
            raise
        raise StandingRuleRefused("not_found", "This chat is no longer saved.") from exc
    _announce(session_id, instance_id, config.get("persona_id"), owner)
    return {"ok": True, "session_id": session_id, "standing_rule": dict(rule)}


def _announce(session_id: str, instance_id: str, persona_id: Any, owner: str | None) -> None:
    from agent_runtime.chat_binding import announce_chat_list_move

    # MUTATION: pass client_scope=None and the other-account-hears-it row reddens.
    announce_chat_list_move(session_id=session_id, persona_instance_id=instance_id,
                            persona_id=persona_id if isinstance(persona_id, str) else None,
                            change_kind="standing_rule_changed", client_scope=owner)

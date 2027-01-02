"""A chat's standing rule: the owner-written guidance every model request of that chat carries.

One rule per chat root, kept in the root's ``model_config`` under ``standing_rule`` as
``{"text": str | None, "revision": int}``. A clear writes the tombstone ``{"text": None, "revision": n + 1}``;
the key is never deleted once set, so a revision never repeats. A move and a rewind keep it (they rewrite the
root's ``model_config`` in place); a branch drops it (``operator_history._apply_native``).

Kept, compared, saved and announced as every fact of a chat is (``chat_facts``).

* :func:`set_chat_standing_rule` — the one writer.
* :func:`chat_standing_rule` — the rule a read answers (``None`` when never set).
* :func:`bind_standing_rule` — at the start of every turn, cold build and warm reuse alike, the root's CURRENT
  text goes on the agent's upstream ``ephemeral_system_prompt``, which upstream appends to the system message
  at API time only: never in the cached system prompt, the stored history or a compression summary. A clear
  (tombstone) or no rule sets ``None``, so nothing is left behind on a warm agent.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_settings.chat_facts import ChatFact, ChatFactRefused, chat_fact, set_chat_fact
from agent_runtime.vocabulary import ERR_INVALID_PARAMS
from agent_runtime.upstream_doors import agent_session_store

__layer__ = "stores"
__all__ = ["STANDING_RULE_CONFIG_KEY", "STANDING_RULE_MAX_CHARS", "StandingRuleRefused", "bind_standing_rule",
           "chat_standing_rule", "set_chat_standing_rule"]

#: The root ``model_config`` key holding the rule.
STANDING_RULE_CONFIG_KEY = "standing_rule"
#: The longest rule, in Unicode scalars of the stripped text.
STANDING_RULE_MAX_CHARS = 4000


class StandingRuleRefused(ChatFactRefused):
    """A refused text; a refused save is ``chat_facts``' own."""

    wire_codes = {"standing_rule_empty": ERR_INVALID_PARAMS, "standing_rule_too_long": ERR_INVALID_PARAMS}


def _rule_text(stored: Mapping[str, Any]) -> dict[str, Any]:
    text = stored.get("text")
    if text is not None and not isinstance(text, str):
        raise ValueError("stored standing rule is malformed")
    return {"text": text}


_RULE = ChatFact(STANDING_RULE_CONFIG_KEY, "standing rule", "standing_rule_changed", _rule_text)


def chat_standing_rule(session_db: Any, root_session_id: str) -> dict[str, Any] | None:
    """``{"text", "revision"}`` of chat root *root_session_id* (``text`` ``None`` after a clear), or ``None`` when
    no rule was ever set. Raises ``ValueError`` on an unreadable record: a read never guesses a rule."""

    return chat_fact(_RULE, session_db, root_session_id)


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
    "revision"}}``; raises :class:`ChatFactRefused` (``standing_rule_revision_conflict`` with the current
    ``revision``, ``standing_rule_empty``, ``standing_rule_too_long``, ``conversation_owner_changed``,
    ``not_found``, ``not_a_chat_root``, ``chat_session_db_unavailable``, ``standing_rule_unreadable``)."""

    rule = set_chat_fact(_RULE, {"text": _checked_text(text)}, session_id=session_id,
                         expected_revision=expected_revision, client_scope=client_scope)
    return {"ok": True, "session_id": session_id, "standing_rule": rule}

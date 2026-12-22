"""Whose a chat is when its own row does not say: a continuation is its origin's, and a chat made on the session
authority that nobody stamped is nobody's.

Upstream makes three kinds of continuation without the owner facts: a ``/compress`` that starts a new row, a branch
and a reset each write only ``_compressed_from`` / ``_branched_from`` / ``_reset_from``. Read alone such a row is
untagged, open to every account. :func:`settle_owner_facts` gives it, as read, the facts of the nearest chat before
it that has any; one whose origin is gone or does not read is nobody's, never untagged. No row is rewritten. A chat
``session.create`` made and no client stamped (``authority_chat_owner``) is flagged
:data:`~agent_runtime.chats.sessions.conversation_owner.UNSTAMPED`, which the owner rule reads as
operator-only. A chat the person's own terminal opened is no agent's and stays as it is.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from agent_runtime.chats.sessions.conversation_owner import UNSTAMPED
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.upstream_doors import session_record_row

__layer__ = "stores"
__all__ = ["chat_is_held", "settle_owner_facts"]

_FACTS = ("client_scope", "lens_monitor_id", "mission_chat_root_id", "peer_install_id", "persona_id",
          "persona_instance_id")
#: ``mission_chat_root_id`` alone says no owner; any other fact settles the row.
_OWNING = frozenset(_FACTS) - {"mission_chat_root_id"}
_ORIGINS = ("_compressed_from", "_branched_from", "_reset_from", "_delegate_from")
#: ``session.create``'s own id form (``persistence.authority.bindings.local_session_id``), kept as every
#: continuation's ``chat_id``.
_AUTHORITY_CHAT = "local-"
_TERMINAL_SOURCES = frozenset({"cli", "tui"})


def settle_owner_facts(db: Any, rows: Iterable[dict]) -> None:
    """Fill each ownerless row, in place, from the chat it continues, else flag one nobody stamped."""

    for row in rows:
        config = _row_metadata(row)
        if config is None or _OWNING & config.keys():
            continue
        facts = _origin_facts(db, row, config)
        if facts:
            # MUTATION: skip this and test_a_continuation_stays_its_accounts loses the branch for its own account.
            merged = {**config, **facts}
            row["model_config"] = json.dumps(merged) if isinstance(row.get("model_config"), str) else merged
        elif facts is None or _made_on_the_authority(row):
            # MUTATION: drop the flag and test_a_new_chat_is_stamped_once's unstamped chat is every account's.
            row[UNSTAMPED] = True


def chat_is_held(db: Any, session_id: str) -> bool:
    """Whether an agent, an account, a paired install or a monitor holds the chat, by its own row or one it continues:
    its owner facts, or the label of a chat the fork minted, which may carry no fact. A row that is gone or does not
    read counts as held."""

    seen: set[str] = set()
    while session_id:
        row = None if session_id in seen else session_record_row(db, session_id)
        config = None if row is None else _row_metadata(row)
        if config is None or _OWNING & config.keys() or row.get("source") == PERSONA_CHAT_SESSION_SOURCE:
            return True
        seen.add(session_id)
        # MUTATION: stop at the first row and test_a_chat_that_continues_an_agents_or_does_not_read_is_held reddens.
        session_id = next((config[key] for key in _ORIGINS if config.get(key)), row.get("parent_session_id"))
    return False


def _origin_facts(db: Any, row: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any] | None:
    """The owner facts of the nearest chat ``row`` continues: empty when none has any, None when a link is missing."""

    seen, branch = {row.get("id")}, None
    while (origin := next((config[key] for key in _ORIGINS if config.get(key)), row.get("parent_session_id"))):
        if origin in seen:
            return None
        seen.add(origin)
        if branch is None and config.get("_branched_from"):
            branch = row.get("id")
        row = session_record_row(db, origin)
        if row is None or (config := _row_metadata(row)) is None:
            # MUTATION: answer {} and test_a_continuation_stays_its_accounts reads the orphan as anyone's.
            return None
        if _OWNING & config.keys():
            facts = {key: config[key] for key in _FACTS if config.get(key) is not None}
            return {**facts, "mission_chat_root_id": branch} if branch else facts
    return {}


def _made_on_the_authority(row: Mapping[str, Any]) -> bool:
    chat = str(row.get("chat_id") or row.get("id") or "")
    return chat.startswith(_AUTHORITY_CHAT) and row.get("source") not in _TERMINAL_SOURCES


def _row_metadata(row: Any) -> Mapping[str, Any] | None:
    """The row's metadata; None when it does not read, which the owner rule refuses by itself."""

    config = row.get("model_config") if isinstance(row, Mapping) else None
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError:
            return None
    return {} if not config else config if isinstance(config, Mapping) else None

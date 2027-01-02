"""Whose a chat is when its own row does not say: a continuation is its origin's, and a chat made on the session
authority that nobody stamped is nobody's.

Upstream makes three kinds of continuation without the owner facts: a ``/compress`` that starts a new row, a branch
and a reset each write only ``_compressed_from`` / ``_branched_from`` / ``_reset_from``. Read alone such a row is
untagged, open to every account. :func:`settle_owner_facts` gives it, as read, the facts of the nearest chat before
it that has any; one whose origin is gone or does not read is nobody's, never untagged, and keeps what :func:`_lost`
says. No row is rewritten. A chat ``session.create`` made and no client stamped (``authority_chat_owner``) is flagged
:data:`~agent_runtime.chats.sessions.conversation_owner.UNSTAMPED`, which the owner rule reads as
operator-only. So is a run upstream starts beside a chat (``/bg``, ``gateway/session_tui_side.py``), whose row names
no chat it came from, and a helper of either. A chat the person's own terminal opened is no agent's and stays as it is.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from agent_runtime.chats.sessions.conversation_owner import UNSTAMPED
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.upstream_doors import session_record_row

__layer__ = "stores"
__all__ = ["KEPT_BY_CONTINUATIONS", "TERMINAL_SOURCES", "chat_is_held", "kept_facts",
           "nobodys_id", "origin_is_gone", "settle_owner_facts"]

#: The facts kept on a chat (``chat_settings``) that every chat going on from it keeps: a branch, a helper's, ``/new``
#: and a compressed one. Each reads them here with whose it is, and the stamp writes them on its own row. To mark a
#: fact so, name its key; it says no owner, and a continuation never loses it.
KEPT_BY_CONTINUATIONS = ("story", "setup")
#: What a branch alone keeps as well: it holds the same first messages.
_KEPT_BY_A_BRANCH = ("begins",)
_FACTS = ("client_scope", "lens_monitor_id", "mission_chat_root_id", "peer_install_id", "persona_id",
          "persona_instance_id")
#: ``mission_chat_root_id`` alone says no owner; any other fact settles the row.
_OWNING = frozenset(_FACTS) - {"mission_chat_root_id"}
ORIGIN_KEYS = ("_compressed_from", "_branched_from", "_reset_from", "_delegate_from")
#: ``session.create``'s own id form (``persistence.authority.bindings.local_session_id``), kept as every
#: continuation's ``chat_id``.
_AUTHORITY_CHAT = "local-"
#: The ids upstream gives a run beside a chat; its row keeps the run's words and says no more of whose they are.
SIDE_RUNS = ("bg_", "btw_", "preview_")
#: The labels of a chat the person's own terminal opened.
TERMINAL_SOURCES = frozenset({"cli", "tui"})


def _lost() -> dict[str, Any]:
    """What a chat keeps where the one before it is gone or does not read: it remembers nothing until somebody says so."""

    return {"setup": {"memory": "off", "narrators": [], "revision": 1}}


def settle_owner_facts(db: Any, rows: Iterable[dict]) -> None:
    """Fill each ownerless row, in place, from the chat it continues, else flag one nobody stamped."""

    for row in rows:
        config = _row_metadata(row)
        if config is None or _OWNING & config.keys():
            continue
        facts = _origin_facts(db, row, config)
        if facts:
            # MUTATION: skip this and test_a_continuation_stays_its_accounts loses the branch for its own account.
            own = {key: config[key] for key in KEPT_BY_CONTINUATIONS if config.get(key) is not None}
            merged = {**config, **facts, **own}
            row["model_config"] = json.dumps(merged) if isinstance(row.get("model_config"), str) else merged
        if facts is None or not _OWNING & facts.keys() and (facts or _is_nobodys(row)):
            # MUTATION: drop the flag and test_a_new_chat_is_stamped_once's unstamped chat is every account's.
            row[UNSTAMPED] = True


def kept_facts(settled: Mapping[str, Any]) -> dict[str, Any]:
    """What a chat keeps of the one it goes on from, of its metadata as it reads, to be written on its own row: that one may be
    deleted."""

    return {key: settled[key] for key in (*KEPT_BY_CONTINUATIONS, *_KEPT_BY_A_BRANCH) if settled.get(key) is not None}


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
        session_id = next((config[key] for key in ORIGIN_KEYS if config.get(key)), row.get("parent_session_id"))
    return False


def _origin_facts(db: Any, row: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any] | None:
    """The owner facts of the nearest chat ``row`` continues and what it keeps of it: empty when none has any,
    what :func:`_lost` says when a link is missing, None when the first of them is nobody's."""

    seen, branch, is_a_branch = {row.get("id")}, None, bool(config.get("_branched_from"))
    while (origin := next((config[key] for key in ORIGIN_KEYS if config.get(key)), row.get("parent_session_id"))):
        if origin in seen:
            return _lost()
        seen.add(origin)
        if branch is None and config.get("_branched_from"):
            branch = row.get("id")
        row = session_record_row(db, origin)
        if row is None or (config := _row_metadata(row)) is None:
            # MUTATION: answer {} and test_a_continuation_stays_its_accounts reads the orphan as anyone's.
            return _lost()
        if _OWNING & config.keys():
            # MUTATION: leave the kept ones out and test_chat_begin's branch, helper and /new of a story are none.
            facts = {key: config[key] for key in (*_FACTS, *KEPT_BY_CONTINUATIONS) if config.get(key) is not None}
            facts |= _kept_by_the_root(db, origin)
            if is_a_branch:
                facts |= _begun_with(db, origin, config)
            return {**facts, "mission_chat_root_id": branch} if branch else facts
    # MUTATION: answer {} and test_a_run_beside_a_chat_is_nobodys reads the helper of one as anyone's.
    return None if _is_nobodys(row) else {}


def _kept_by_the_root(db: Any, session_id: str) -> Mapping[str, Any]:
    """What the chat that *session_id* is a compressed part of says of the kept facts: they change on its root alone."""

    # MUTATION: answer {} and test_a_setup_goes_along_and_a_scene_does_not's /new of a compressed chat is on tools.
    root = next(iter(db.lineage.lineage(session_id)), session_id)
    if root == session_id:
        return {}
    config = _row_metadata(session_record_row(db, root))
    return _lost() if config is None else {
        key: config[key] for key in KEPT_BY_CONTINUATIONS if config.get(key) is not None}


def origin_is_gone(db: Any, row: Mapping[str, Any]) -> bool:
    """Whether a chat that *row* goes on from is gone or does not read, so that nobody can tell what it was. Once it, or one
    between, records its own agent or account, it says so for itself."""

    config, seen = _row_metadata(row), {row.get("id")}
    while config is not None and not _OWNING & config.keys():
        if not (origin := next((config[key] for key in ORIGIN_KEYS if config.get(key)), None)):
            return False
        before = None if origin in seen else session_record_row(db, origin)
        seen.add(origin)
        config = None if before is None else _row_metadata(before)
    return config is None


def _begun_with(db: Any, origin: str, config: Mapping[str, Any]) -> dict[str, Any]:
    """What the chat branched from began with: its first row says it, and a compressed one's last row is branched."""

    root = config.get("mission_chat_root_id")
    if "begins" not in config and root and root != origin:
        config = _row_metadata(session_record_row(db, root)) or {}
    return {key: config[key] for key in _KEPT_BY_A_BRANCH if config.get(key) is not None}


def nobodys_id(session_id: str) -> bool:
    """Whether the id says it is a chat of the session authority or a run beside one: with no owner fact, nobody's."""

    # MUTATION: leave SIDE_RUNS out and test_a_run_beside_a_chat_is_nobodys reads and is read by every account.
    return session_id.startswith((_AUTHORITY_CHAT, *SIDE_RUNS))


def _is_nobodys(row: Mapping[str, Any]) -> bool:
    session_id = str(row.get("id") or "")
    # A run beside a messaging chat carries the platform's chat id.
    # MUTATION: ask the chat id alone and test_a_run_beside_a_chat_is_nobodys reads that run as anyone's.
    named = nobodys_id(str(row.get("chat_id") or session_id)) or session_id.startswith(SIDE_RUNS)
    return named and row.get("source") not in TERMINAL_SOURCES


def _row_metadata(row: Any) -> Mapping[str, Any] | None:
    """The row's metadata; None when it does not read, which the owner rule refuses by itself."""

    config = row.get("model_config") if isinstance(row, Mapping) else None
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError:
            return None
    return {} if not config else config if isinstance(config, Mapping) else None

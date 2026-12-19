"""Chat-root durability: the SessionDB row exists BEFORE the pointer is bound.

A ``default_chat_session_id`` on a persona instance is a PROMISE that the
mission-chat lane can dereference it. Two facts make that promise absolute
rather than eventual:

* ``mission-chat message`` refuses any explicit root that names no SessionDB
  row (``ChatErrorKind.UNKNOWN_CHAT_SESSION``) — deliberately, because its job
  is refusing client-fabricated roots.
* ``resolve_default_chat_session_id_for_instance`` hands the STORED pointer
  back forever on shape alone; it never asks the transcript store whether the
  row exists, so a phantom cannot self-heal.

So a pointer bound onto an instance before its row is durable is not "not yet
consistent" — it is permanently undeliverable, and every send to that agent
fails identically until an operator repairs the row by hand.

Why this module exists at all
-----------------------------
All of this used to live inside ``hermes_cli/harness_parts/persona_commands.py``,
which made chat-root durability a CLI-LANE concern: every call site of
``_ensure_persona_chat_session`` was an argv handler and NONE were in
``agent_runtime``. The one-call create lane
(:func:`agent_runtime.agents.create.agent_create.perform_agent_create` — the lane the
launcher's drag-drop reaches over RPC) therefore could not reach it, and the
mint fallbacks in :meth:`PersonaInstanceStore.add_instance` /
:meth:`PersonaInstanceStore.create_operator_chat` bound a
``persona_chat_session_id_for()`` string — a bare ``uuid4`` — with nothing
anywhere creating its row.

Observed live 2026-08-20: an operator dragged a QA agent into the office and
every send was refused with ``UNKNOWN EXPLICIT PERSONA CHAT ROOT:
persona_chat_personainst_qa_agent_03ba2049_67d5a1a6921f``. That root existed in
the instance row, in the create reservation and in the serve read-model, and in
no SessionDB on the machine.

Living in ``agent_runtime`` is the point: the mint sites themselves close the
invariant, so BOTH transports inherit it and so does any future caller of
``add_instance``. ``persona_commands.py`` imports these names under its old
private spellings, so its four pre-existing call sites are unchanged.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession

import logging
from contextlib import contextmanager
from typing import Any, Iterator

from agent_runtime.agents import chat_session_owner_instance_id, normalize_persona_or_template_id
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats.sessions.persona_chat_continuity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.chats.sessions.conversation_owner import (
    ConversationOwnerError, client_scope as validate_client_scope, recorded_client_scope, require_episode_owner,
    require_peer_owner, require_session_owner, session_client_scope,
)
from agent_runtime.upstream_doors import session_store
from agent_runtime.chats.sessions.chat_list_moves import announce_chat_list_move

logger = logging.getLogger(__name__)

__layer__ = "stores"


class PersonaChatPersistenceError(RuntimeError):
    """A required canonical persona-chat transcript operation failed.

    The underlying exception remains available through exception chaining for
    logs, while the public message intentionally exposes only the operation and
    exception type so CLI/stream failure frames cannot leak database details.
    """

    def __init__(self, operation: str, cause: BaseException | None = None):
        self.operation = safe_assignment_token(operation) or "unknown"
        self.cause_type = type(cause).__name__ if cause is not None else None
        detail = f" ({self.cause_type})" if self.cause_type else ""
        super().__init__(
            f"canonical persona chat transcript {self.operation.replace('_', ' ')} failed{detail}"
        )


def persona_chat_persistence_failed(
    operation: str,
    exc: BaseException | None,
    *,
    required: bool,
) -> bool:
    error = (
        exc
        if isinstance(exc, PersonaChatPersistenceError)
        else PersonaChatPersistenceError(operation, exc)
    )
    if required:
        if exc is None or error is exc:
            raise error
        raise error from exc
    return False


def default_persona_session_db():
    try:
        from hermes_constants import get_hermes_home_override

        from agent_runtime.chats.sessions.chat_session_scope import resolve_process_chat_scope

        # The persona-chat SessionDB is the OPERATOR-visible transcript store —
        # the exact DB ``persona_chat_history`` (the snapshot projection) reads.
        # Under an in-process persona profile override it must bind to the
        # operator home, never the active profile DB, or one shared
        # persona-instance pointer splits across profile-local SessionDBs (the
        # 2026-07-27 cockpit read-lane gap: bindings in the shared runtime root
        # pointing at transcripts minted in ``profiles/alice/state.db``).
        #
        # Fail closed ONLY when NO authority resolved a head at all: with an
        # override active and an AMBIENT scope, the "head" degenerates to the
        # override itself and the operator home is unknown. An authoritative
        # head that happens to EQUAL the override is the legitimate same-DB
        # case — a persona bound to the head profile (e.g. Neko on the seeded
        # base profile) relaying in-process. The former path-equality check
        # conflated the two and killed every relay such a persona sent (live
        # 2026-07-23, chat_session_db_unavailable).
        # The PROCESS-only acquisition: no conversation in hand. A writer that
        # HAS one resolves its scope and calls persona_session_db_for.
        scope = resolve_process_chat_scope()
        override = get_hermes_home_override()
        if override is not None and not scope.authoritative:
            raise PersonaChatPersistenceError("session_db_acquire")
    except PersonaChatPersistenceError:
        raise
    except Exception as exc:
        raise PersonaChatPersistenceError("session_db_acquire", exc) from exc
    return _acquire_chat_writer(scope)


def _acquire_chat_writer(scope):
    """Lease *scope*'s writer from the request's owner, else open one; raise, never ``None``."""

    try:
        from agent_runtime.chats.sessions.chat_session_db import SessionDbAccess, open_chat_session_db
        from agent_runtime.chats.sessions.chat_session_writer import current_chat_session_writer_owner

        owner = current_chat_session_writer_owner()
        db = (
            owner.acquire(scope) if owner is not None
            else open_chat_session_db(scope, access=SessionDbAccess.WRITE)
        )
    except Exception as exc:
        raise PersonaChatPersistenceError("session_db_acquire", exc) from exc
    if db is None:
        raise PersonaChatPersistenceError("session_db_acquire")
    return db


def persona_session_db_for(scope, *, process=None):
    """The persona-chat WRITER for one conversation's resolved scope (plan §7.2 decision 5).

    ``scope`` comes from ``chat_heads.resolve_conversation_chat_scope``
    or ``resolve_instance_chat_scope``. A process answer is the process
    acquisition — ``process`` (default :func:`default_persona_session_db`, the
    caller's own seam, looked up at call time), so a moved site is the same
    acquisition it was until a record is ``per_profile``. A ``per_profile``
    scope leases (or opens) its own head through the same writer owner. A
    refused scope raises with the refusal as the operation, never a write into
    the process head.
    """

    if not getattr(scope, "per_profile", False):
        return (process or default_persona_session_db)()
    if scope.refusal is not None:
        raise PersonaChatPersistenceError(scope.refusal)
    return _acquire_chat_writer(scope)


def persona_chat_ownership(
    session_id: str, persona_id: str | None, *, client_scope: str | None = None, peer_install_id: str | None = None,
    independent: bool = False,
    lens_monitor_id: str | None = None,
) -> dict:
    """The ownership metadata used by both fresh roots and imported history."""
    try:
        normalized_persona = normalize_persona_or_template_id(persona_id or "persona")
    except Exception:
        normalized_persona = safe_assignment_token(persona_id) or "persona"
    ownership = {"source": PERSONA_CHAT_SESSION_SOURCE, "persona_id": normalized_persona}
    if owner_instance_id := chat_session_owner_instance_id(session_id):
        ownership["persona_instance_id"] = owner_instance_id
    if peer_install_id is not None:
        if not peer_install_id or lens_monitor_id is not None or client_scope is not None:
            raise ValueError("A peer root must have exactly one creator")
        ownership["peer_install_id"] = peer_install_id
    if client_scope is not None:
        ownership["client_scope"] = validate_client_scope(client_scope)
    if lens_monitor_id is not None:
        ownership["lens_monitor_id"] = lens_monitor_id
    if independent:
        ownership["independent_conversation"] = True
    return ownership


#: The one-line placeholder the mint stored as a chat's system prompt until 2026-11-21. Upstream reuses a
#: stored prompt verbatim once the chat has history, so a chat whose first turns failed before the built
#: prompt persisted sent this line, not its agent's prompt, on every turn after.
MINT_STUB_PROMPT_PREFIX = "Mission Control persona chat for "


def is_mint_stub_prompt(prompt: Any) -> bool:
    """Whether ``prompt`` is the old mint placeholder (one line, nothing a build ever writes alone)."""

    return (
        isinstance(prompt, str)
        and prompt.startswith(MINT_STUB_PROMPT_PREFIX)
        and "\n" not in prompt
        and len(prompt) <= len(MINT_STUB_PROMPT_PREFIX) + 160
    )


def heal_mint_stub_prompt(session_db: Any, session_id: str | None) -> bool:
    """Clear a stored mint placeholder so the chat's next turn builds its agent's prompt; True when cleared.

    A chat minted before the mint stopped storing one keeps the placeholder until a turn rebuilds it,
    and a chat whose first turns failed never does: upstream reads NULL as "build", so clearing it is
    the whole repair. Never raises: a turn must not fail on it (it retries at the next actor open).
    """

    if session_db is None or not session_id:
        return False
    try:
        sessions = session_store(session_db).sessions
        record = sessions.get(session_id)
        if record is None or not is_mint_stub_prompt(record.system_prompt):
            return False
        sessions.update_system_prompt(session_id, None)
        return True
    except Exception:
        logger.warning("could not clear the mint placeholder prompt of chat %s", session_id, exc_info=True)
        return False


def ensure_persona_chat_session(
    *,
    session_db,
    session_id: str | None,
    persona_id: str | None,
    title: str | None = None,
    required: bool = False,
    client_scope: str | None = None,
    independent: bool = False,
    lens_monitor_id: str | None = None,
    peer_install_id: str | None = None,
) -> bool:
    if session_db is None or not session_id:
        return persona_chat_persistence_failed(
            "session_create", None, required=required
        )
    ownership = persona_chat_ownership(session_id, persona_id, client_scope=client_scope,
                                       independent=independent, lens_monitor_id=lens_monitor_id,
                                       peer_install_id=peer_install_id)
    try:
        existing = session_record_row(session_db, session_id)
        if peer_install_id is not None and existing is not None:
            require_peer_owner(existing, peer_install_id)
        if client_scope is not None and existing is not None:
            require_session_owner(existing, client_scope)
        session_db.sessions.create(NewSession(
            session_id=session_id,
            source=PERSONA_CHAT_SESSION_SOURCE,
            model=None,
            model_config=ownership,
            # No prompt: the turn's build owns it. A stored stub was replayed verbatim by a chat whose
            # first turns failed (RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-…); ownership is model_config.
            system_prompt=None,
        ))
        if lens_monitor_id is not None:
            require_episode_owner(session_record_row(session_db, session_id), lens_monitor_id, client_scope)
        elif peer_install_id is not None:
            require_peer_owner(session_record_row(session_db, session_id), peer_install_id)
        elif client_scope is not None:
            require_session_owner(session_record_row(session_db, session_id), client_scope)
    except Exception as exc:
        return persona_chat_persistence_failed(
            "session_create", exc, required=required
        )
    if existing is None and (instance_id := ownership.get("persona_instance_id")):
        # On the event log, so a chat minted by the command line reaches the serve's chats push too.
        # MUTATION: drop this and test_a_chat_made_from_the_command_line_is_heard_as_created reddens.
        announce_chat_list_move(session_id=session_id, persona_instance_id=instance_id, persona_id=persona_id,
                                change_kind="created", client_scope=session_client_scope({"model_config": ownership}))

    safe_title = safe_assignment_text(title, limit=120)
    if not safe_title:
        return True
    try:
        existing_title = session_store(session_db).sessions.get_title(session_id)
    except Exception:
        existing_title = None
    if existing_title:
        return True
    try:
        session_db.sessions.set_title(session_id, safe_title)
    except Exception:
        pass
    return True


@contextmanager
def _acquired_persona_session_db(session_id: str, *, persona_id: str | None = None) -> Iterator[Any]:
    """Acquire the operator chat ``SessionDB`` and release standalone writers on the way out.

    The argv handlers pass a handle they already hold, so this scope exists for
    the STORE-side callers, which hold none. It closes because they are reached
    from a long-lived ``harness serve``: an unclosed SQLite connection per
    created agent is the leak MCF-27 already paid for once
    (``chat_session_db_read_scope`` carries the full argument).
    """

    from agent_runtime.chats.sessions.chat_heads import resolve_conversation_chat_scope

    # ``persona_id``: a root minted before its instance exists lands on the head
    # the first bind will stamp (plan §7.2 decision 8 (a)), not on ``base``.
    session_db = persona_session_db_for(
        resolve_conversation_chat_scope(session_id=session_id, persona_id=persona_id)
    )
    from agent_runtime.chats.sessions.chat_session_writer import acquired_writer

    # A release failure cannot undo a successful mint.
    with acquired_writer(session_db, suppress_close_error=True):
        yield session_db


def restore_episode_ownership(receipts: dict[str, tuple[str, str, str, str | None]]) -> int:
    """Repair pre-ownership episodes across the same heads the chat directory reads.

    Visit only existing stores. Open a writer only where an independently
    identified historical episode needs a stamp. Never trust a stale receipt's
    session id alone or infer an account from the selected persona.
    """
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats.sessions import chat_heads, chat_session_db, chat_session_scope

    scan = PersonaInstanceStore().scan_all()
    if scan.unreadable:
        raise ConversationOwnerError("instance_roster_unreadable")
    process = chat_session_scope.resolve_process_chat_scope()
    with chat_session_db.chat_session_db_read_scope(process) as db:
        with chat_heads.holder_read_heads(scan.instances, retired=chat_heads.RetiredHolders(), process_db=db) as heads:
            stores = {head.scope.db_path: head for head in heads.values()}
            stores[process.db_path] = chat_heads.HeadRead(process, db)
            return sum(_restore_head_episodes(head, receipts) for head in stores.values())


def _restore_head_episodes(head, receipts) -> int:
    """One chat store's historical episodes stamped with their owner; how many. A store that exists but cannot be
    read refuses; a store that does not exist has none."""
    from contextlib import closing

    from agent_runtime.chats.sessions import chat_session_db

    if head.db is None:
        if head.scope.db_path.is_file():
            raise ConversationOwnerError("conversation_owner_unreadable")
        return 0
    updates = _historical_episodes(head.db, receipts)
    if not updates:
        return 0
    writer = chat_session_db.open_chat_session_db(head.scope, access=chat_session_db.SessionDbAccess.WRITE)
    if writer is None:
        raise ConversationOwnerError("conversation_owner_unreadable")
    with closing(writer):
        _stamp_episodes(writer, updates)
    return len(updates)


def _historical_episodes(db, receipts):
    from agent_runtime.chats.sessions.persona_chat_mints import independent_mint_matches
    from agent_runtime.running_work import parse_lens_episode_marker
    from agent_runtime.upstream_doors import session_db_read_all

    # Only unmarked independent roots need a first-message lookup. Never
    # project the message body. A rolled-up episode has a native marker but
    # no longer has an account witness, so only the operator can admit it.
    rows = session_db_read_all(db, """
        SELECT s.id, s.model_config,
               (SELECT finish_reason FROM messages WHERE session_id=s.id AND role='user' ORDER BY id LIMIT 1)
        FROM sessions s WHERE s.source=? AND json_valid(s.model_config)
          AND json_type(s.model_config,'$.lens_monitor_id') IS NULL
          AND json_type(s.model_config,'$.peer_install_id') IS NULL
          AND json_extract(s.model_config,'$.independent_conversation')=1
          AND json_extract(s.model_config,'$.mission_chat_root_id')=s.id
        """, (PERSONA_CHAT_SESSION_SOURCE,))
    updates = []
    for session_id, metadata, first in rows:
        marker = parse_lens_episode_marker(first)
        receipt = receipts.get(session_id)
        if receipt:
            episode, key, monitor, owner = receipt
            original = recorded_client_scope({"model_config": metadata})
            if independent_mint_matches(session_id, key, original) or (marker and marker.episode_id == episode):
                updates.append((session_id, metadata, monitor, owner))
                continue
        if marker:
            updates.append((session_id, metadata, "", None))
    return updates


def _stamp_episodes(db, updates):
    from agent_runtime.upstream_doors import session_db_execute_write

    def stamp(conn):
        for root, metadata, monitor, owner in updates:
            # Preserve unrelated metadata. Compare the same root metadata
            # witnessed by the reader and repair its compression chain atomically.
            row = conn.execute("SELECT model_config FROM sessions WHERE id=?", (root,)).fetchone()
            if not row or row[0] != metadata:
                raise ConversationOwnerError("conversation_owner_changed")
            conn.execute("""
                WITH RECURSIVE chain(id) AS (
                  SELECT ? UNION SELECT child.id FROM chain JOIN sessions parent ON parent.id=chain.id
                  JOIN sessions child ON child.parent_session_id=chain.id WHERE parent.end_reason='compression'
                )
                UPDATE sessions SET model_config=json_set(
                    CASE WHEN json_type(model_config)='object' THEN model_config ELSE '{}' END,
                    '$.lens_monitor_id', ?, '$.client_scope', ?) WHERE id IN (SELECT id FROM chain)
                """, (root, monitor, owner))

    session_db_execute_write(db, stamp)


def ensure_durable_persona_chat_root(
    session_id: str,
    *,
    persona_id: str,
    title: str | None = None,
    client_scope: str | None = None,
) -> str:
    """Make *session_id* durable in the operator chat store, or RAISE.

    Returns the same id so a mint site can write
    ``session_id=ensure_durable_persona_chat_root(...)`` and be structurally
    unable to bind a root it did not first persist. Raises
    :class:`PersonaChatPersistenceError` — never a bool — because the whole
    defect this closes is a mint that treated "could not persist" as "carry
    on and bind anyway".
    """

    with _acquired_persona_session_db(session_id, persona_id=persona_id) as session_db:
        ensure_persona_chat_session(
            session_db=session_db,
            session_id=session_id,
            persona_id=persona_id,
            title=title,
            required=True,
            client_scope=client_scope,
        )
    return session_id


__all__ = [
    "MINT_STUB_PROMPT_PREFIX",
    "PersonaChatPersistenceError",
    "default_persona_session_db",
    "ensure_durable_persona_chat_root",
    "ensure_persona_chat_session",
    "heal_mint_stub_prompt",
    "is_mint_stub_prompt",
    "persona_chat_ownership",
    "persona_chat_persistence_failed",
    "persona_session_db_for",
    "restore_episode_ownership",
]

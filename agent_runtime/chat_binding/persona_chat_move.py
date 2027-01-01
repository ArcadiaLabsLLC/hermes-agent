"""Moving a saved chat to another instance of its agent — THE one rebind owner.

Owner 2026-11-19 ("Reuse idle, else new", row
``RT-A-SAVED-CHAT-CAN-MOVE-TO-ANOTHER-INSTANCE-OF-ITS-AGENT``): opening an old
chat whose instance is busy opens it on an idle instance of the same agent
(replacing that instance's loaded chat), or on a newly placed one; an instance
may open old chats from other instances of the same persona. The client picks
the instance (Eternia's ``resolveAgentInstanceUse``); this lane moves the chat.

A chat stays ONE conversation: its transcript row, id and history stay where
they are, and only who holds it changes, in three writes made here and nowhere
else —

1. the move ledger (``chats.sessions.chat_moves``), which the bind and the
   default-chat resolver read;
2. the transcript's own ``persona_instance_id``, which history, recall and the
   owner check read (``stored_chat_row.persona_chat_session_owner``
   accepts it only when the ledger records this move);
3. the bind itself, through ``bind_chat`` (the one write of
   an instance's chat pointers), after which the instance the chat came from has
   its pointer cleared when it named this chat.

Refused: a chat of a DIFFERENT agent (typed ``foreign_chat_session``, as before),
a chat with a turn running in it (the turn holds the chat's root lease, so the
move answers ``chat_busy`` and never cuts the reply off), a retired target (its
tombstone). A chat whose holder was retired still moves: the holder's agent is
read from its retirement archive (review w1118a.56 D13). A failure after the first write puts the ledger and the transcript
field back, so a half move never strands the chat.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any

from hermes_time import now

from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore, RetiredPersonaInstanceError, personas_equal
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats import record_chat_move, restore_chat_move
from agent_runtime.agents import CHAT_BINDING_CLEARED_REASON_MOVED, chats_agent_changed
from agent_runtime.chat_binding.chat_bind import bind_chat
from agent_runtime.chat_binding.chat_list_moves import announce_saved_chat_move
from agent_runtime.chats import persona_chat_session_owner, stored_model_config

__layer__ = "lanes"

__all__ = ["CHAT_MOVED_EVENT", "ChatMoveRefused", "ChatMoved", "move_chat"]

#: The domain event a move appends (``decision_contract_registry``). Deliberately
#: NOT patch-covered: the chat leaves one instance's history and joins another's,
#: which only a full core carries (the ``chat_binding_cleared`` reasoning).
CHAT_MOVED_EVENT = "persona_instance.chat_moved"

#: Transcript ``model_config`` key: the moves this chat has made, oldest first.
_MOVES_CONFIG_KEY = "persona_instance_moves"


class ChatMoveRefused(Exception):
    """A typed refusal: ``error_kind`` is a ``ChatErrorKind`` value."""

    def __init__(self, error_kind: str, error: str, *, next_expected: str) -> None:
        super().__init__(error)
        self.error_kind = error_kind
        self.error = error
        self.next_expected = next_expected


@dataclass(frozen=True)
class ChatMoved:
    """The bound target row, and the instance the chat came from (``None`` when it was already there)."""

    instance: PersonaInstance
    moved_from: str | None


def _write_move_owner(session_db: Any, session_id: str, owner: dict[str, Any]) -> dict[str, Any]:
    """Set the move's own keys (*owner*: the holder and the move list; ``None`` removes a key) on the root's
    CURRENT ``model_config`` under the root's config lock, and answer what they were before, for a rollback.
    Taken inside the move's chat-root lease (lease -> config): every other key (the standing rule, the model
    override) is the one stored now, never a copy read before another writer's change."""
    from agent_runtime.store import chat_root_config_lock
    from agent_runtime.chats import recorded_client_scope
    from agent_runtime.upstream_doors import session_record_row, session_store

    with chat_root_config_lock(session_id):
        recorded_client_scope(session_record_row(session_db, session_id) or {})  # one that does not read is refused
        config = stored_model_config(session_db, session_id)
        before = {key: config.get(key) for key in owner}
        # The move's keys alone: the session owner writes others in the same row while the chat's turn runs.
        session_store(session_db).sessions.patch_model_config(session_id, owner)
    # MUTATION: say nothing and test_a_chat_replying_on_the_session_owner_is_not_moved_to_another_agent's list shows the old agent.
    chats_agent_changed()
    return before


def _holder_agent(store: PersonaInstanceStore, holder_id: str) -> str | None:
    """``PersonaInstanceStore.holder_agent``: a retired instance's chats stay its agent's, and so do those of an agent's bare name,
    so they can move onto another instance of that agent. ``None`` when nobody can say or its record does not read."""

    try:
        return store.holder_agent(holder_id)
    except (OSError, ValueError):
        return None


@contextmanager
def _move_locks(store: PersonaInstanceStore, holder_id: str, target: PersonaInstance, *, staffing_held: bool):
    """Source and destination fences, then source and destination instance locks, each pair sorted."""

    from agent_runtime.agents import install_id
    from agent_runtime.store import agent_staffing_locks, persona_chat_instance_lock

    holder = store.retired_instance_row(holder_id) if _live_instance_row(store, holder_id) is None else _live_instance_row(store, holder_id)
    keys = [] if staffing_held else [(install_id() or "", target.persona_id, row.workspace_id or "")
                                     for row in (holder, target) if row is not None]
    with ExitStack() as held:
        held.enter_context(agent_staffing_locks(keys))
        for instance_id in sorted({holder_id, target.id}):
            held.enter_context(persona_chat_instance_lock(instance_id))
        yield


def _live_instance_row(store: PersonaInstanceStore, instance_id: str) -> PersonaInstance | None:
    try:
        return store.get(instance_id)
    except Exception:
        return None


def move_chat(
    *,
    session_db: Any,
    session_id: str,
    to_instance_id: str,
    requested_by: str | None = None,
    correlation_id: str | None = None,
    store: PersonaInstanceStore | None = None,
    staffing_held: bool = False,
    in_its_turn: bool = False,
) -> ChatMoved:
    """Bind the saved chat *session_id* onto *to_instance_id*, moving it off its holder.

    *session_db* is the transcript's own store (the caller resolved its chat
    scope). Raises :class:`ChatMoveRefused`, ``PersonaChatBusyError`` (a turn is
    running in the chat) or ``RetiredPersonaInstanceError`` (the target retired).

    A move off one instance onto another holds both agents' staffing fences (``store.agent_staffing_locks``,
    sorted) and then both instances' chat locks (sorted), so it never races a first send's choice or mint on
    either (RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE). *staffing_held*: the caller (a first
    send, an open that chose the target) already holds the fences. *in_its_turn*: the caller is the chat's own turn on
    the session owner, before its model is asked, so no other turn is in the chat and it is not refused as busy.
    """

    from agent_runtime.chat_turn import ChatErrorKind
    from agent_runtime.chats import chat_at_rest

    store = store or PersonaInstanceStore()
    session = safe_assignment_text(session_id, limit=200)
    target_id = safe_assignment_token(to_instance_id)
    holder_id = persona_chat_session_owner(session_db, session)
    if not session or not target_id or not holder_id:
        raise ChatMoveRefused(
            ChatErrorKind.FOREIGN_CHAT_SESSION,
            f"chat {session!r} has no owning instance to move it from",
            next_expected="open a server-minted chat root",
        )
    target = _live_instance_row(store, target_id)
    if target is None:
        # The bind would mint a row; a move only ever lands on a live instance.
        archive = store.retired_instance_archive_path(target_id)
        if archive is not None:
            raise RetiredPersonaInstanceError(target_id, archive_path=archive)
        raise ChatMoveRefused(
            ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND,
            f"no instance {target_id!r} to move the chat to",
            next_expected="place an instance of this agent, then open the chat on it",
        )
    holder_persona = _holder_agent(store, holder_id)
    if not personas_equal(holder_persona, target.persona_id):
        raise ChatMoveRefused(
            ChatErrorKind.FOREIGN_CHAT_SESSION,
            f"chat {session!r} belongs to another agent; it cannot move to {target_id!r}",
            next_expected="open this chat on an instance of the agent it belongs to",
        )
    if holder_id == target.id:
        bound = bind_chat(
            store, persona_id=target.persona_id, persona_instance_id=target.id,
            session_id=session, correlation_id=correlation_id,
        )
        return ChatMoved(instance=bound, moved_from=None)

    with _move_locks(store, holder_id, target, staffing_held=staffing_held), \
            nullcontext() if in_its_turn else chat_at_rest(session, owner_id=requested_by, observer_kind="move"):
        config = stored_model_config(session_db, session)
        moves = list(config.get(_MOVES_CONFIG_KEY) or []) if isinstance(config.get(_MOVES_CONFIG_KEY), list) else []
        moves.append({"from": holder_id, "to": target.id, "at": now().isoformat()})
        previous_entry = record_chat_move(session, target.id)
        before = None
        try:
            # The lease keeps every other move of this chat out, so the move list read above is current.
            before = _write_move_owner(session_db, session, {"persona_instance_id": target.id, _MOVES_CONFIG_KEY: moves})
            bound = bind_chat(
            store, persona_id=target.persona_id, persona_instance_id=target.id,
                session_id=session, correlation_id=correlation_id,
            )
        except BaseException:
            try:
                if before is not None:
                    _write_move_owner(session_db, session, before)
            finally:
                restore_chat_move(session, previous_entry)
            raise
    holder = _live_instance_row(store, holder_id)
    if holder is not None:
        store.clear_chat_session_binding(
            holder, session_id=session, reason=CHAT_BINDING_CLEARED_REASON_MOVED
        )
    store.event(
        CHAT_MOVED_EVENT,
        bound,
        {
            "persona_id": bound.persona_id,
            "session_id": session,
            "from_persona_instance_id": holder_id,
            "to_persona_instance_id": bound.id,
            "requested_by": safe_assignment_token(requested_by) or None,
        },
    )
    # MUTATION: tell nobody and test_a_chat_moves_for_its_own_account_alone's other window hears nothing.
    announce_saved_chat_move(session_db, session, "moved")
    return ChatMoved(instance=bound, moved_from=holder_id)

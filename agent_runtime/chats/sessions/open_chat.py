"""Open a persona chat: the sequence behind ``persona instance open-chat`` and ``runtime.persona.instance.open_chat``.

One implementation, every door: the CLI verb (``hermes_cli.harness_parts.persona.chat_commands``) reads its words
into an :class:`OpenChatAsk` and prints the :class:`VerbAnswer`; the method lane (``persona_open_chat``) and the
work board's first open (``work_store.persona_turn``) call :func:`open_persona_chat` in-process and read the row.
Opening binds a chat to an instance (placing the agent, or moving a same-agent chat off a busy holder, when the
open needs one) and prewarms its actor; it never runs a turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from agent_runtime.agents import (
    AgentNotPlacedError,
    PersonaInstanceStore,
    RetiredPersonaInstanceError,
    normalize_persona_or_template_id,
    persona_instance_path,
    persona_profiles,
    personas_equal,
    placed_instance_for,
)
from agent_runtime.vocabulary import (
    canonical_persona_instance_id,
    chat_session_owner_instance_id,
    persona_instance_id_for,
)
from agent_runtime.chat_turn import retired_persona_instance_payload
from agent_runtime.chats.sessions.chat_heads import resolve_conversation_chat_scope
from agent_runtime.chats.sessions.chat_session_policy import is_canonical_session_persistence
from agent_runtime.chats.sessions.chat_session_writer import with_chat_session_writer_owner
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, require_session_owner
from agent_runtime.chats.sessions.persona_chat_root_mint import mint_chat_root
from agent_runtime.chats.sessions.persona_chat_durability import (
    PersonaChatPersistenceError,
    default_persona_session_db,
    ensure_persona_chat_session,
    persona_session_db_for,
)
from agent_runtime.chats.sessions.persona_chat_mints import PersonaChatMintError
from agent_runtime.chats.sessions.persona_chat_session import persona_chat_session_owner
from agent_runtime.upstream_doors import session_record_row
from agent_runtime.chats.sessions.episode_marks import owner_row
from agent_runtime.vocabulary import is_profile_persona, safe_assignment_text, safe_assignment_token

__layer__ = "lanes"
__all__ = ["OpenChatAsk", "VerbAnswer", "instance_session_db", "open_persona_chat"]


@dataclass(frozen=True)
class OpenChatAsk:
    """What an open asks for, read off its door's words. ``new_session`` mints a fresh root (keyed by
    ``idempotency_key``); otherwise ``session_id`` names the saved chat to open. ``add_instance`` is refused
    (placing is ``runtime.agent.place``'s); ``lens_monitor_id`` is an internal keyword only."""

    persona_id: str
    persona_instance_id: str | None = None
    session_id: str | None = None
    new_session: bool = False
    idempotency_key: str | None = None
    title: str | None = None
    requested_by: str | None = "cli"
    correlation_id: str | None = None
    client_scope: str | None = None
    select_session: bool = True
    lens_monitor_id: str | None = None
    add_instance: bool = False


class VerbAnswer(NamedTuple):
    """A chat verb's answer: its exit ``code`` (0 ok, 2 refused), the ``row`` the CLI prints with ``--json`` and a
    method answers, and the CLI's ``plain`` line (``None``: the row's ``error``)."""

    code: int
    row: dict
    plain: str | None = None


def _refused(row: dict) -> VerbAnswer:
    return VerbAnswer(2, row)


def instance_session_db(instance):
    """THE writer for *instance*'s own chat head: the create's root and the new-chat mint.

    Acquired through the one conversation resolver, so a never-bound instance (no chat pointer, no recorded head)
    writes where its first bind will stamp the head (``chat_heads.first_bind_chat_head``)
    (RT-FU-A-NEW-CHAT-WITH-AN-AGENT-ON-ITS-OWN-PROFILE-CANNOT-TAKE-ITS-FIRST-MESSAGE). A bound instance gets the
    answer ``resolve_instance_chat_scope`` gives, unchanged.
    """

    return persona_session_db_for(resolve_conversation_chat_scope(instance=instance), process=default_persona_session_db)


def _conversation_session_db(ask: OpenChatAsk):
    """The writer for an explicit ``session_id`` open: that conversation's own head, resolved from the session id
    and the caller's instance pin, so a per-profile conversation is written in its profile and never in base."""

    return persona_session_db_for(
        resolve_conversation_chat_scope(
            session_id=ask.session_id,
            persona_instance_id=safe_assignment_token(ask.persona_instance_id) or None,
        ),
        process=default_persona_session_db,
    )


@with_chat_session_writer_owner
def open_persona_chat(ask: OpenChatAsk) -> VerbAnswer:
    """Open the chat *ask* names (or mint a new one) and bind it to its instance."""

    from agent_runtime.chat_turn import ChatErrorKind

    persona_id = normalize_persona_or_template_id(ask.persona_id)
    if ask.add_instance:
        # RT-THE-OLD-CREATE-NO-LONGER-PLACES-OR-COPIES-AN-AGENT (review w1118a.74): opening a chat no longer places
        # an agent; a seat is ``runtime.agent.place``'s, or its argv twin ``persona instance create --add-instance``.
        # MUTATION: drop this refusal and test_open_chat_add_instance_is_refused_naming_the_place reddens.
        from agent_runtime.agents import placing_door_moved

        refusal = {**placing_door_moved("add_instance"),
                   "next_expected": "place the agent with `harness persona instance create --add-instance "
                                    "--workspace-id <id>` (runtime.agent.place), then open its chat"}
        return VerbAnswer(2, refusal, refusal["error"])
    if ask.new_session:
        return _open_new_chat(ask, persona_id=persona_id)
    bound = _bind_saved_chat(ask, persona_id)
    if isinstance(bound, VerbAnswer):
        return bound
    instance, previous_instance, moved_from = bound
    try:
        ensure_persona_chat_session(
            session_db=instance_session_db(instance),
            session_id=instance.default_chat_session_id,
            persona_id=instance.persona_id,
            title=f"{instance.display_name} chat",
            required=True,
        )
    except PersonaChatPersistenceError as exc:
        return _refused({
            "ok": False,
            "error_kind": ChatErrorKind.CHAT_SESSION_PERSIST_FAILED,
            "persistence_operation": exc.operation,
            "error": str(exc),
            "persona_id": instance.persona_id,
            "persona_instance_id": instance.id,
            "session_id": instance.default_chat_session_id,
            "next_expected": "restore canonical persona chat transcript storage and retry",
        })
    # After the transcript row is durable, so the warm reads the root's native tip and revision.
    _prewarm_chat_actor_for_open(instance.default_chat_session_id)
    previous_session_id, instance_updated_at, binding_changed = _binding_change(previous_instance, instance)
    data = {
        "ok": True,
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "profile_id": persona_profiles().get(instance.persona_id),
        "mode": instance.mode,
        "default_chat_session_id": instance.default_chat_session_id,
        "session_id": instance.default_chat_session_id,
        **({"client_scope": ask.client_scope} if ask.client_scope is not None else {}),
        "previous_session_id": previous_session_id,
        "binding_receipt": {
            "schema_version": 1,
            "persona_instance_id": instance.id,
            "session_id": instance.default_chat_session_id,
            "previous_session_id": previous_session_id,
            "changed": binding_changed,
            "instance_updated_at": instance_updated_at,
        },
        "chat_busy": False,
        # The instance a move took this chat from; null when nothing moved.
        "moved_from_persona_instance_id": moved_from,
        "add_instance": False,
        "display_name": instance.display_name,
        "placement_id": None,
        "coordinator_permission_scope": None,
        "next_expected": "resume or send on this chat session to boot the persona instance history",
    }
    return VerbAnswer(0, data, f"opened {instance.id} on chat {instance.default_chat_session_id}")


def _bind_saved_chat(ask: OpenChatAsk, persona_id: str):
    """Bind the saved chat ``ask.session_id`` names: ``(instance, previous instance, moved from)``, or a refusal."""

    from agent_runtime.chat_turn import ChatErrorKind

    previous_instance = None
    move_to = moved_from = None
    try:
        if not safe_assignment_text(ask.session_id, limit=200):
            return _refused({"ok": False, "error": "session_id is required unless new_session is true"})
        # RETIREMENT, asked before the session-existence cutoff below: a retired placement's chat stays on disk,
        # so re-opening it answers the tombstone ("history preserved"), never ``unknown_chat_session``. The owner
        # comes from the session id itself, so this answers even when no SessionDB entry survives.
        PersonaInstanceStore().assert_bindable(
            persona_id=persona_id,
            # No session_id: the ``foreign_chat_session`` guard below owns the sibling-steal answer.
            persona_instance_id=(
                safe_assignment_token(ask.persona_instance_id)
                or chat_session_owner_instance_id(ask.session_id)
                or None
            ),
        )
        session_db = _conversation_session_db(ask)
        if is_canonical_session_persistence(session_db) and session_record_row(session_db, ask.session_id) is None:
            return _refused({
                "ok": False,
                "error_kind": ChatErrorKind.UNKNOWN_CHAT_SESSION,
                "error": f"unknown explicit persona chat root: {ask.session_id}",
            })
        target_instance_id = safe_assignment_token(ask.persona_instance_id) or None
        if is_canonical_session_persistence(session_db):
            owned = _owner_move(ask, session_db, persona_id, target_instance_id)
            if isinstance(owned, VerbAnswer):
                return owned
            move_to, target_instance_id = owned
        if move_to is None:
            # The bind would land on the agent's bare id: the door places first, by the one reuse-or-place rule,
            # so the store's ``agent_not_placed`` guard never answers an operator's open.
            # MUTATION: drop this placement and test_a_bare_open_with_no_idle_instance_places_one_and_announces_it reddens.
            bare_agent = _unplaced_agent_named_by(target_instance_id or persona_instance_id_for(persona_id), persona_id)
            if bare_agent is not None:
                placed = _place_for_bare_open(bare_agent)
                if isinstance(placed, VerbAnswer):
                    return placed
                target_instance_id = placed
        try:
            # The instance the chat opens on, else the agent's placed instance; never the hidden copy
            # (RT-FU-THE-LAST-READERS-THAT-GUESS-AN-AGENTS-HIDDEN-COPY-NAME-ASK-FOR-ITS-PLACED-INSTANCE).
            previous_instance = (
                PersonaInstanceStore().get(target_instance_id) if target_instance_id else placed_instance_for(persona_id)
            )
        except Exception:
            previous_instance = None
        try:
            bound = _bind_for_open(ask, session_db, move_to, persona_id, target_instance_id)
            if isinstance(bound, VerbAnswer):
                return bound
            instance, moved_from = bound
            return instance, previous_instance, moved_from
        except ValueError as exc:
            return _refused({
                "ok": False,
                "error_kind": ChatErrorKind.FOREIGN_CHAT_SESSION,
                "error": safe_assignment_text(str(exc), limit=320),
                "persona_id": persona_id,
                "session_id": ask.session_id,
                "next_expected": "open the instance that owns this chat session, or start a fresh thread",
            })
    except RetiredPersonaInstanceError as exc:
        return _refused(retired_persona_instance_payload(exc))
    except (ValueError, OSError) as exc:
        return _refused({"ok": False, "error": str(exc)})
    except PersonaChatPersistenceError as exc:
        return _refused({
            "ok": False,
            "error_kind": ChatErrorKind.CHAT_SESSION_PERSIST_FAILED,
            "persistence_operation": exc.operation,
            "error": str(exc),
            "persona_id": persona_id,
            "next_expected": "restore canonical persona chat transcript storage and retry",
        })


def _owner_move(ask: OpenChatAsk, session_db, persona_id: str, target_instance_id: str | None):
    """For a canonical store: the account and ownership fences, then where the chat lands: ``(move_to, target
    instance id)``, ``move_to`` a ``ChatMoved``, an instance id or ``None`` (bind in place); or a refusal."""

    from agent_runtime.chat_turn import ChatErrorKind

    try:
        require_session_owner(owner_row(session_db, ask.session_id), ask.client_scope)
    except ConversationOwnerError as exc:
        return _open_chat_error(error_kind=exc.reason,
                                error="This conversation belongs to another account.", persona_id=persona_id)
    session_owner = persona_chat_session_owner(session_db, ask.session_id)
    try:
        owner_instance = PersonaInstanceStore().get(session_owner) if session_owner else None
    except Exception:
        # A retired holder answers from its archive (review w1118a.56 D13): its old chat can still move
        # onto a live instance of the same agent.
        owner_instance = PersonaInstanceStore().retired_instance_row(session_owner)
    # ``personas_equal`` folds both spellings through one authority; the pin proves ownership, not persona.
    owner_persona = getattr(owner_instance, "persona_id", None)
    pin_proves_ownership = bool(target_instance_id) and target_instance_id == session_owner
    persona_ok = personas_equal(owner_persona, persona_id) or (
        pin_proves_ownership and not safe_assignment_token(owner_persona)
    )
    # A saved chat held by the agent's bare id (its old hidden copy, no row under it) opens on the agent's
    # placed instance (RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW, RULED 2026-11-22).
    # MUTATION: skip this arm and test_a_saved_chat_on_an_agents_bare_name_replaces_the_idle_instances_chat reddens.
    bare_agent = (_unplaced_agent_named_by(session_owner, persona_id)
                  if owner_instance is None and target_instance_id in (None, session_owner) else None)
    if bare_agent is not None:
        move_to = _place_for_bare_open(bare_agent)
    else:
        move_to = _move_target(ask, session_db, owner_instance, persona_ok,
                               target_instance_id, session_owner, persona_id)
    if isinstance(move_to, VerbAnswer):
        return move_to
    if move_to is None and (
        owner_instance is None
        or not persona_ok
        or (target_instance_id and target_instance_id != session_owner)
    ):
        return _refused({
            "ok": False,
            "error_kind": ChatErrorKind.FOREIGN_CHAT_SESSION,
            "error": f"explicit chat root is not owned by the target instance: {ask.session_id}",
            "persona_id": persona_id,
            "session_id": ask.session_id,
            "next_expected": "use the server-minted root returned for this exact persona instance",
        })
    return move_to, (getattr(getattr(move_to, "instance", None), "id", move_to) or session_owner)


def _move_target(ask, session_db, owner_instance, persona_ok, target_instance_id, session_owner, persona_id):
    """The instance a saved chat of ANOTHER instance of the same agent moves onto, or ``None`` (no move; the
    ownership fence then refuses a foreign chat). Owner 2026-11-19, "Reuse idle, else new"; automatic since
    RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE's decision D1. A different agent's chat never moves.

    With no instance named and a busy or retired holder, the open itself picks under the holder's staffing fence:
    the agent's idle instance other than the holder, else one placed under a key derived from the open's
    ``idempotency_key``, and moves the chat there. That arm answers ``ChatMoved`` or a refusal."""

    if owner_instance is None or not persona_ok:
        return None
    if target_instance_id:
        return target_instance_id if target_instance_id != session_owner else None
    # MUTATION: return None here and test_open_chat_moves_a_same_agent_chat_on_its_own reddens.
    return _move_off_a_busy_holder(ask, session_db, owner_instance, persona_id)


def _move_off_a_busy_holder(ask, session_db, holder, persona_id):
    """``ChatMoved`` onto an idle (else newly placed) instance when ``holder`` is busy or retired, else ``None``."""

    import hashlib

    from agent_runtime.agents import StaffRefused, idle_instances, install_id, reuse_idle_or_place
    from agent_runtime.chat_turn import has_entries
    from agent_runtime.chats.sessions.persona_chat_continuity.lease import chat_root_is_busy
    from agent_runtime.store import agent_staffing_lock

    workspace_id = getattr(holder, "workspace_id", None)
    # A chat with a turn in it stays where the turn runs: opening it is watching it.
    if not workspace_id or has_entries(ask.session_id) or chat_root_is_busy(ask.session_id, probe_owner="open-chat"):
        return None
    key = hashlib.sha256(str(ask.idempotency_key or ask.session_id).encode()).hexdigest()
    with agent_staffing_lock(install_id(), holder.persona_id, workspace_id):
        live = _live_instance(holder.id)
        if live is not None and live.id in {i.id for i in idle_instances(holder.persona_id, workspace_id)}:
            return None
        try:
            target, _placed = reuse_idle_or_place(
                holder.persona_id, workspace_id, place_key=f"open-place:{key}", exclude=frozenset({holder.id}),
                client_scope=ask.client_scope)
        except StaffRefused as exc:
            return _open_chat_error(error_kind=exc.reason, error=str(exc), persona_id=persona_id)
        return _move_chat_for_open(ask, session_db, target, persona_id, staffing_held=True)


def _live_instance(instance_id: str):
    try:
        return PersonaInstanceStore().get(instance_id)
    except Exception:
        return None


def _bind_for_open(ask, session_db, move_to, persona_id, target_instance_id):
    """``(bound instance, the instance a move took the chat from)``, or a refusal."""

    from agent_runtime.chats.sessions.persona_chat_move import ChatMoved

    if isinstance(move_to, ChatMoved):  # the open already moved it, under the holder's fence
        return move_to.instance, move_to.moved_from
    if move_to is None:
        instance = PersonaInstanceStore().open_chat(
            persona_id=persona_id,
            persona_instance_id=target_instance_id,
            session_id=ask.session_id,
            correlation_id=ask.correlation_id,
        )
        return instance, None
    moved = _move_chat_for_open(ask, session_db, move_to, persona_id)
    return moved if isinstance(moved, VerbAnswer) else (moved.instance, moved.moved_from)


def _move_chat_for_open(ask, session_db, move_to: str, persona_id: str, *, staffing_held: bool = False):
    """The move lane's answer, or its refusal."""

    from agent_runtime.chat_turn import ChatErrorKind
    from agent_runtime.chats.sessions.persona_chat_continuity.lease import PersonaChatBusyError
    from agent_runtime.chats.sessions.persona_chat_move import ChatMoveRefused, move_chat

    try:
        return move_chat(
            session_db=session_db,
            session_id=ask.session_id,
            to_instance_id=move_to,
            requested_by=ask.requested_by,
            correlation_id=ask.correlation_id,
            staffing_held=staffing_held,
        )
    except ChatMoveRefused as exc:
        return _open_chat_error(error_kind=exc.error_kind, error=exc.error, persona_id=persona_id,
                                persona_instance_id=move_to, next_expected=exc.next_expected)
    except PersonaChatBusyError as exc:
        return _open_chat_error(error_kind=ChatErrorKind.CHAT_BUSY, error=str(exc), persona_id=persona_id,
                                persona_instance_id=move_to,
                                next_expected="wait for the reply in this chat to finish, then open it again")


def _persona_instance_updated_at(instance) -> str | None:
    value = getattr(instance, "updated_at", None) if instance is not None else None
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return safe_assignment_text(value, limit=80) or None


def _unplaced_agent_named_by(instance_id: str | None, persona_id: str) -> str | None:
    """The agent ``persona_id`` when ``instance_id`` is its bare id with no row under it; else ``None``.

    A profile's own channel keeps its id (documented edge), and another agent's bare id is not this open's to
    place: the ownership fence answers that one."""

    hidden = _unplaced_hidden_copy_persona(instance_id, persona_id) if instance_id else None
    return hidden if hidden is not None and personas_equal(hidden, persona_id) else None


def _place_for_bare_open(persona_id: str):
    """The instance a bare open lands on: the agent's idle instance in the Default workspace, else a newly placed
    one (announcing ``persona_instance.created``). A refused placement answers ``agent_not_placed``."""

    from agent_runtime.agents import reuse_or_place

    placed, refusal = reuse_or_place(persona_id)
    if refusal is None:
        return placed
    # MUTATION: answer foreign_chat_session here and test_a_bare_open_whose_placement_is_refused_says_it_is_not_placed reddens.
    refused = AgentNotPlacedError(persona_id, persona_instance_id_for(persona_id))
    return _open_chat_error(
        error_kind=refused.code,
        error=f"{persona_id} is not placed in a workspace and could not be placed: {refusal['message']}",
        persona_id=persona_id, persona_instance_id=refused.persona_instance_id,
        next_expected="place the agent in a workspace (runtime.agent.place), then open its chat")


def _unplaced_hidden_copy_persona(instance_id: str, persona_id: str) -> str | None:
    """The agent whose hidden-copy id ``instance_id`` is, when no row is under it; else ``None``.

    The agent is the one the caller named, or the one the id names (``personainst_<persona>``). A row under the id
    is opened as itself. A profile agent's channel ``personainst_profile_<name>`` with no row is that agent's when
    the roster holds it (Eternia row MC-FU-A-CHAT-CAN-BE-STARTED-ON-YOUR-PHONES-AGENT-FROM-THE-PHONE-AND-FROM-YOUR-
    COMPUTER); a profile the roster does not hold stays not found."""

    named = {persona_id}
    if instance_id.startswith("personainst_"):
        named.add(instance_id[len("personainst_"):])
    for candidate in sorted(p for p in named if p):
        if instance_id == persona_instance_id_for(candidate):
            if persona_instance_path(instance_id).exists():
                return None
            # MUTATION: return None here for every profile_ candidate and
            # test_a_new_chat_on_a_profile_agent_with_no_channel_places_it reddens (persona_instance_not_found).
            if is_profile_persona(candidate):
                return candidate if _an_agent_this_runtime_has(candidate) else None
            # An id only the id names is a hidden copy only of an agent this runtime has
            # (RT-FU-SEVEN-MORE-AGENT-RUNTIME-TEST-FILES-RED-ON-MAIN-ON-WINDOWS).
            # MUTATION: drop this check and test_serve_rpc_open_chat's
            # test_an_unknown_instance_is_not_found_rather_than_invented reddens (no persona_instance_id).
            if candidate != persona_id and not _an_agent_this_runtime_has(candidate):
                return None
            return candidate
    return None


def _an_agent_this_runtime_has(persona_id: str) -> bool:
    """Whether the persisted roster holds ``persona_id``; an unreadable roster answers yes (the open decides)."""

    from agent_runtime.agents import PersonaRosterUnavailable, persona_roster

    try:
        roster = persona_roster()
    except PersonaRosterUnavailable:
        return True
    return any(getattr(persona, "id", None) == persona_id for persona in roster)


def _open_new_chat(ask: OpenChatAsk, *, persona_id: str) -> VerbAnswer:
    """Mint one exact-instance chat root with durable retry semantics."""

    from agent_runtime.chat_turn import ChatErrorKind

    if safe_assignment_text(ask.session_id, limit=200):
        return _open_chat_error(error_kind=ChatErrorKind.INVALID_REQUEST,
                                error="session_id must be omitted when new_session is true", persona_id=persona_id)
    target_instance_id, persona_id, refused = _new_chat_target(ask, persona_id)
    if refused is not None:
        return refused
    store = PersonaInstanceStore()
    try:
        current = store.get(target_instance_id)
    except Exception:
        return _open_chat_error(
            error_kind=ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND,
            error=f"persona instance not found: {target_instance_id}",
            persona_id=persona_id, persona_instance_id=target_instance_id,
            next_expected="refresh the Harness roster and retry against a live persona instance")
    if not personas_equal(current.persona_id, persona_id):
        return _open_chat_error(
            error_kind=ChatErrorKind.PERSONA_INSTANCE_MISMATCH,
            error=f"persona instance {target_instance_id!r} belongs to {current.persona_id!r}, not {persona_id!r}",
            persona_id=persona_id, persona_instance_id=target_instance_id)
    try:
        receipt = mint_chat_root(
            instance_store=store,
            session_db=instance_session_db(current),
            persona_id=persona_id,
            persona_instance_id=target_instance_id,
            idempotency_key=ask.idempotency_key,
            # A caller that needs the root BEFORE its turn (the Lens forge) names it here, at the mint.
            title=safe_assignment_text(ask.title, limit=120) or f"{current.display_name} chat",
            select=ask.select_session,
            client_scope=ask.client_scope,
            lens_monitor_id=ask.lens_monitor_id,
        )
    except ConversationOwnerError as exc:
        return _open_chat_error(error_kind=exc.reason, error="This conversation could not be reopened.",
                                persona_id=persona_id, persona_instance_id=target_instance_id)
    except PersonaChatMintError as exc:
        return _open_chat_error(error_kind=exc.code, error=str(exc), persona_id=persona_id,
                                persona_instance_id=target_instance_id)
    except RetiredPersonaInstanceError as exc:
        return _refused({**retired_persona_instance_payload(exc), **_mint_receipt_fields(exc)})
    except PersonaChatPersistenceError as exc:
        return _refused({
            "ok": False,
            "error_kind": ChatErrorKind.CHAT_SESSION_PERSIST_FAILED,
            "persistence_operation": exc.operation,
            "error": str(exc),
            "persona_id": persona_id,
            "persona_instance_id": target_instance_id,
            **_mint_receipt_fields(exc),
            "next_expected": "restore canonical persona chat transcript storage and retry with the same idempotency key",
        })
    # The highest-value prewarm: a freshly minted root has no turn that is not its first.
    _prewarm_chat_actor_for_open(receipt.session_id)
    return VerbAnswer(0, _new_chat_opened_payload(receipt),
                      f"opened {receipt.instance.id} on new chat {receipt.session_id}")


def _new_chat_target(ask: OpenChatAsk, persona_id: str) -> tuple[str | None, str, VerbAnswer | None]:
    """``(target instance id, persona id, None)`` for a new chat's open, or ``(None, persona id, refusal)``."""

    from agent_runtime.chat_turn import ChatErrorKind

    requested_instance_id = safe_assignment_token(ask.persona_instance_id)
    hidden_copy_of = _unplaced_hidden_copy_persona(
        canonical_persona_instance_id(requested_instance_id, persona_id=persona_id), persona_id,
    ) if requested_instance_id else None
    if hidden_copy_of is not None:
        # A client still naming the agent's hidden copy ``personainst_<persona>`` means the agent
        # (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT): its open runs the bare-agent rule below.
        # MUTATION: drop this test and test_an_open_naming_a_missing_hidden_copy_places_the_agent reddens.
        requested_instance_id, persona_id = None, hidden_copy_of
    if requested_instance_id:
        return canonical_persona_instance_id(requested_instance_id, persona_id=persona_id), persona_id, None
    if is_profile_persona(persona_id) and hidden_copy_of is None:
        # A profile's channel (documented edge); one with no row under it was answered above as the agent.
        # MUTATION: drop ``and hidden_copy_of is None`` and
        # test_a_new_chat_on_a_profile_agent_with_no_channel_places_it reddens (the channel id again).
        return persona_instance_id_for(persona_id), persona_id, None
    # RT-A-SEND-TO-AN-AGENT-WITH-NO-INSTANCE-IN-REACH-IS-PLACED-OR-REFUSED: an open naming only the agent runs the
    # one "reuse idle, else place in the Default workspace" rule.
    # MUTATION: answer persona_instance_id_for here and test_an_operator_open_of_an_unplaced_agent_places_it reddens.
    from agent_runtime.agents import reuse_or_place
    from agent_runtime.chats.sessions.persona_chat_mints import validated_chat_mint_key

    # The mint's own key check, asked BEFORE anything is placed, so a refused open leaves no instance behind.
    # MUTATION: drop this check and test_a_refused_open_places_nothing reddens.
    try:
        validated_chat_mint_key(ask.idempotency_key)
    except PersonaChatMintError as exc:
        return None, persona_id, _open_chat_error(error_kind=exc.code, error=str(exc), persona_id=persona_id)
    target_instance_id, refusal = reuse_or_place(persona_id)
    if refusal is not None:
        return None, persona_id, _open_chat_error(
            error_kind=ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND,
            error=f"no instance of {persona_id!r} could be placed: {refusal['message']}",
            persona_id=persona_id,
            next_expected="place the agent in a workspace (runtime.agent.place), then open its chat")
    return target_instance_id, persona_id, None


def _new_chat_opened_payload(receipt) -> dict:
    """The new-chat open's success row: the minted root and its selection."""

    instance = receipt.instance
    selected = receipt.selected
    return {
        "ok": True,
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "mode": instance.mode,
        "session_id": receipt.session_id,
        "mission_chat_root_id": receipt.session_id,
        "chat_busy": False,
        "add_instance": False,
        "new_session": True,
        "selected": selected,
        "selection_requested": receipt.select_session,
        "superseded": receipt.select_session and not selected,
        "idempotent_replay": receipt.idempotent_replay,
        "mint_receipt_state": receipt.state,
        **({"client_scope": receipt.client_scope} if receipt.client_scope is not None else {}),
        "coordinator_permission_scope": None,
        "next_expected": "resume or send on this server-minted chat root",
    }


def _mint_receipt_fields(exc) -> dict:
    """The root a same-key retry resolves, when the refusal came after the reservation."""

    receipt = getattr(exc, "mint_receipt", None)
    if receipt is None:
        return {}
    return {
        "session_id": receipt.session_id,
        "mission_chat_root_id": receipt.session_id,
        "idempotent_replay": receipt.idempotent_replay,
        "mint_receipt_state": receipt.state,
    }


def _binding_change(previous_instance, instance) -> tuple[str | None, str | None, bool]:
    """``(previous_session_id, instance_updated_at, changed)`` for the binding receipt."""

    previous_session_id = (
        safe_assignment_text(getattr(previous_instance, "default_chat_session_id", None), limit=200)
        if previous_instance is not None else None
    )
    instance_updated_at = _persona_instance_updated_at(instance)
    binding_changed = (
        previous_instance is None
        or previous_session_id != instance.default_chat_session_id
        or getattr(previous_instance, "mode", None) != instance.mode
        or _persona_instance_updated_at(previous_instance) != instance_updated_at
    )
    return previous_session_id, instance_updated_at, binding_changed


def _prewarm_chat_actor_for_open(session_id) -> None:
    """Queue this chat root's resident actor for background construction (``planned/chat-turn-prep-cost`` stage 2).

    Called from the two open arms and NOWHERE else (not ``PersonaInstanceStore.open_chat``, which every send
    re-enters). Inert without a resident registry, and best effort: an open never fails because a warm could not
    be queued."""

    try:
        from agent_runtime.chat_turn import request_chat_actor_prewarm
        from agent_runtime.chat_tools import current_launcher_link

        # The connection the gesture came in on, so the prewarm builds the tool contract the first turn will.
        request_chat_actor_prewarm(session_id, launcher_link=current_launcher_link())
    except Exception:
        pass


def _open_chat_error(*, error_kind: str, error: str, persona_id: str, persona_instance_id: str | None = None,
                     next_expected: str = "correct the open-chat request and retry") -> VerbAnswer:
    return _refused({
        "ok": False,
        "error_kind": error_kind,
        "error": safe_assignment_text(error, limit=400),
        "persona_id": persona_id,
        "persona_instance_id": persona_instance_id,
        "next_expected": next_expected,
    })

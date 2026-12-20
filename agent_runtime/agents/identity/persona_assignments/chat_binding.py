"""The chat binding lane: open (bind) an instance's operator chat, refuse an
unbindable one, clear a binding, roll back a chat-root bind, and open a titled
operator chat.

Functions over a ``PersonaInstanceStore`` (composition — the class binds each
one as a method). Every write goes through ``store.update`` and every
announcement through ``store._event``, as in the rest of the package.

The seat-name rule (coordinator ruling 2026-12-20; a seat rename is a reviewed
edit, ``agents.identity.edits``): the name a bind asks for names the seat only
when that same bind makes the seat. A held seat keeps its name; the asked name
titles the chat (``_durable_chat_root``).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from hermes_time import now

from agent_runtime.install_roots import roots
from agent_runtime.agents.agent_create_phases import timed_create_subphase
from agent_runtime.vocabulary import InstanceMode, PersonaInstance, PROFILE_PERSONA_PREFIX, WorkerSessionState, holds_chat, safe_assignment_text, safe_assignment_token
from agent_runtime.agents.identity.persona_assignments.chat_moves import chat_session_is_held_elsewhere
from agent_runtime.agents.identity.persona_assignments.errors import AgentNotPlacedError, RetiredPersonaInstanceError
from agent_runtime.agents.identity.persona_assignments.identity import display_name_for_profile, _normalize_instance_source_persona, canonical_persona_instance_id, chat_session_owner_instance_id, persona_chat_session_id_for, persona_instance_id_for
from agent_runtime.agents.identity.persona_assignments.instance_kind import InstanceKind

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "_durable_chat_root",
    "assert_bindable",
    "clear_chat_session_binding",
    "create_operator_chat",
    "open_chat",
    "rollback_chat_root_bind",
]

#: The row fields a bind may move. A re-open that moves none is an observation: no write, no event.
_BIND_FIELDS = ("workspace_id", "realm_id", "mode", "default_chat_session_id", "chat_head_home", "chat_head_kind")


def _durable_chat_root(
    session_id: str,
    *,
    persona_id: str,
    display_name: str | None = None,
    client_scope: str | None = None,
) -> str:
    """The chat root, persisted and titled ``<display_name> chat``, on its way into the bind.

    ``persona_chat_session_id_for`` only names a root; a bind on a root with no
    transcript row is refused on every send (``unknown_chat_session``). Wrapping
    the id at the bind ARGUMENT makes the ordering structural: nothing binds
    until this returned. Raises ``PersonaChatPersistenceError`` when the row
    cannot be written, so the mint binds nothing.

    Lazy import: ``persona_chat_durability`` imports this module.
    """

    from agent_runtime.chats import ensure_durable_persona_chat_root

    title = safe_assignment_text(display_name, limit=120)
    with timed_create_subphase("chat_root_ms"):
        return ensure_durable_persona_chat_root(
            session_id,
            persona_id=persona_id,
            title=f"{title} chat" if title else None,
            client_scope=client_scope,
        )


def clear_chat_session_binding(
    store: PersonaInstanceStore,
    instance: PersonaInstance,
    *,
    session_id: str,
    reason: str,
) -> dict[str, Any] | None:
    """THE write path that reaps one STALE binding of an instance to a chat session.

    Nulls the chat pointer when it names ``session_id``, demotes a chat-holding
    mode to ``configured``, writes once and emits
    ``persona_instance.chat_binding_cleared``. Returns the repair record, or
    ``None`` when the instance never pointed at that session. The ``persona chat
    delete`` verb and the ``repair_missing_chat_session_bindings`` sweep both go
    through here.

    :func:`rollback_chat_root_bind` is the one other unbind: it RESTORES the
    pointer a failed mint replaced and must never raise inside its caller's
    failure handler, so it cannot route through here. The count is fenced by
    ``test_only_two_paths_may_move_an_instances_chat_pointers``.
    """

    target = safe_assignment_text(session_id, limit=200)
    if not target or safe_assignment_text(instance.default_chat_session_id, limit=200) != target:
        return None
    mode_before = instance.mode
    instance.default_chat_session_id = None
    if holds_chat(instance):
        instance.mode = InstanceMode.CONFIGURED.value
    updated = store.update(instance)
    payload = {
        "persona_id": updated.persona_id,
        "session_id": target,
        "cleared_fields": ["default_chat_session_id"],
        "mode_before": mode_before,
        "mode_after": updated.mode,
        "reason": reason,
    }
    store._event("persona_instance.chat_binding_cleared", updated, payload)
    return {"persona_instance_id": updated.id, **payload}


def assert_bindable(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    session_id: str | None = None,
    persona_instance_id: str | None = None,
) -> str:
    """Everything :func:`open_chat` refuses, asserted WITHOUT writing; returns the instance id it would bind.

    A pre-flight caller (a mint about to make a titled root) asks here before its
    first durable write, and gets the same derivation and the same refusals the
    bind itself applies:

    - a session minted for, or moved to, ANOTHER instance is never bound here
      (the sibling steal that folded two instances onto one channel, live
      2026-07-18); the move ledger, not the minted id, says who holds a moved chat;
    - a retired instance (no live row plus a ``*_retire`` tombstone) is refused.

    ``session_id`` is optional, so "is this instance bindable at all?" can be asked
    before a root exists.
    """

    instance_id = _bind_target_id(persona_id, persona_instance_id)
    normalized_session = safe_assignment_text(session_id, limit=200)
    if normalized_session and chat_session_is_held_elsewhere(normalized_session, instance_id):
        owner = chat_session_owner_instance_id(normalized_session)
        raise ValueError(
            f"chat session {normalized_session!r} belongs to instance {owner!r}; "
            f"it cannot be bound onto {instance_id!r} — open that instance's own "
            "chat lane instead of adopting a sibling's session"
        )
    retired_archive = store.retired_instance_archive_path(instance_id)
    if retired_archive is not None:
        raise RetiredPersonaInstanceError(instance_id, archive_path=retired_archive)
    return instance_id


def _bind_target_id(persona_id: str, persona_instance_id: str | None) -> str:
    """The one spelling of the instance id a bind targets: the named instance, else the persona's channel."""

    normalized_persona = _normalize_instance_source_persona(persona_id)
    if not normalized_persona:
        raise ValueError("persona_id is required")
    return (
        canonical_persona_instance_id(persona_instance_id, persona_id=normalized_persona)
        if persona_instance_id
        else None
    ) or persona_instance_id_for(normalized_persona)


def open_chat(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    session_id: str,
    persona_instance_id: str | None = None,
    display_name: str | None = None,
    default_display_name: str | None = None,
    workspace_id: str | None = None,
    realm_id: str | None = None,
    correlation_id: str | None = None,
) -> PersonaInstance:
    """Bind an instance to a durable chat session without running a turn.

    A state transition only: it never makes a task, worker, run or transcript.
    Re-opening an old chat rebinds the instance to it. ``display_name`` (else
    ``default_display_name``) names the seat only when this bind makes it; a held
    seat keeps its name. A given ``workspace_id`` / ``realm_id`` is stamped on
    make and re-open; an omitted one never clears a pointer. ``correlation_id``
    (the opening gesture's token) rides ``persona_instance.chat_opened``.
    """

    normalized_persona = _normalize_instance_source_persona(persona_id)
    normalized_session = safe_assignment_text(session_id, limit=200)
    if not normalized_persona:
        raise ValueError("persona_id is required")
    if not normalized_session:
        raise ValueError("session_id is required")
    instance_id = store.assert_bindable(
        persona_id=persona_id,
        session_id=normalized_session,
        persona_instance_id=persona_instance_id,
    )
    from agent_runtime.chats import is_auxiliary_chat

    if is_auxiliary_chat(instance_id, normalized_session):
        # An auxiliary chat never makes or repoints an instance.
        return store.get(instance_id)
    # MUTATION: name a held seat here and test_a_new_chat_on_a_held_seat_keeps_the_seats_name_and_titles_the_chat
    # reddens; drop the name on a mint and test_the_first_chat_names_the_seat_it_makes reddens.
    try:
        instance, created = store.get(instance_id), False
    except FileNotFoundError:
        name = safe_assignment_text(display_name or default_display_name, limit=120)
        instance, created = _new_seat(instance_id, normalized_persona, name=name), True
    before = _bind_fields(instance)
    if workspace_id is not None and (token := safe_assignment_token(workspace_id)):
        instance.workspace_id = token
    if realm_id is not None and (token := safe_assignment_token(realm_id)):
        instance.realm_id = token
    # Never bound before: no chat pointer and no recorded head — the one bind that may stamp ``per_profile``.
    first_bind = not instance.default_chat_session_id and not instance.chat_head_home
    instance.mode = InstanceMode.CHAT.value
    instance.default_chat_session_id = normalized_session
    previous_chat_head = _stamp_chat_head(instance, first_bind=first_bind)
    if not created and before == _bind_fields(instance):
        # An idempotent re-open (the send path re-enters every turn) writes nothing and announces nothing.
        return instance
    return _commit_chat_opened(store, instance, created=created, session_id=normalized_session,
                               previous_chat_head=previous_chat_head, correlation_id=correlation_id)


def _bind_fields(instance: PersonaInstance) -> tuple[Any, ...]:
    return tuple(getattr(instance, field) for field in _BIND_FIELDS)


def _new_seat(instance_id: str, persona_id: str, *, name: str) -> PersonaInstance:
    """The row a bind makes. Only a placement or a profile's own channel is made here.

    An agent's bare name has no hidden copy to bind (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT): every
    operator door places it first by the one reuse-or-place rule, and this refusal is the store's guard behind
    those doors (placing from here would make ``persona_assignments`` import ``agent_create``).
    """

    kind = InstanceKind.of(instance_id, persona_id)
    # MUTATION: drop this refusal and test_a_bind_on_an_agents_bare_name_is_refused reddens.
    if kind is InstanceKind.RESERVED_CHANNEL:
        raise AgentNotPlacedError(persona_id, instance_id)
    channel = kind is InstanceKind.PROFILE_CHANNEL
    ts = now()
    return PersonaInstance(
        id=instance_id,
        persona_id=persona_id,
        role="profile" if channel else persona_id,
        display_name=name or display_name_for_profile(persona_id.removeprefix(PROFILE_PERSONA_PREFIX)),
        runtime_root=str(roots.store_root()),
        state=WorkerSessionState.IDLE,
        updated_at=ts,
        # A profile's own channel is machine-local from birth: off realm publish, drift, the peer roster and
        # ``peer.thread.read``.
        # MUTATION: drop the stamp and test_a_bind_on_an_agents_bare_name_is_refused reddens.
        adopted_from_global=ts.date().isoformat() if channel else None,
    )


def _stamp_chat_head(instance: PersonaInstance, *, first_bind: bool) -> str | None:
    """THE writer of the INSTANCE_RECORDED rung of ``chat_session_scope``; returns the head it replaces.

    A first bind takes the persona's own profile home when ``first_bind_chat_head``
    finds one (``per_profile``). A ``per_profile`` record is never downgraded:
    moving it is the migrate verb's, never a turn's. Otherwise only an
    AUTHORITATIVE process scope stamps; an ambient guess leaves the field as it
    was. The PROCESS ladder is read deliberately: a writer that consulted its own
    rung would re-affirm a stale head forever.
    """

    from agent_runtime.chats import first_bind_chat_head, resolve_process_chat_scope
    from agent_runtime.vocabulary import CHAT_HEAD_KIND_PER_PROFILE

    previous_chat_head = instance.chat_head_home
    if first_bind and (
        head := first_bind_chat_head(
            instance_id=instance.id,
            persona_id=instance.persona_id,
            session_id=instance.default_chat_session_id,
        )
    ):
        instance.chat_head_home = str(head)
        instance.chat_head_kind = CHAT_HEAD_KIND_PER_PROFILE
    elif instance.chat_head_kind != CHAT_HEAD_KIND_PER_PROFILE:
        scope = resolve_process_chat_scope()
        if scope.authoritative:
            instance.chat_head_home = str(scope.head_home)
    return previous_chat_head


def _commit_chat_opened(
    store: PersonaInstanceStore,
    instance: PersonaInstance,
    *,
    created: bool,
    session_id: str,
    previous_chat_head: str | None,
    correlation_id: str | None,
) -> PersonaInstance:
    """Write the bound row, announce a placement it made, append ``chat_opened``."""

    from agent_runtime.store import CORRELATION_ID_KEY, normalize_correlation_id

    payload: dict[str, Any] = {"session_id": session_id}
    if (token := normalize_correlation_id(correlation_id)) is not None:
        payload[CORRELATION_ID_KEY] = token
    if instance.chat_head_home:
        payload["chat_head_home"] = instance.chat_head_home
    if previous_chat_head and previous_chat_head != instance.chat_head_home:
        payload["previous_chat_head_home"] = previous_chat_head
    with timed_create_subphase("instance_write_ms"):
        updated = store.update(instance)
    if created and InstanceKind.of(updated.id, updated.persona_id) is InstanceKind.PLACED:
        # Every placement announces the instance it made (owner RULED 2026-11-22); a profile's own channel is
        # not a placement.
        # MUTATION: drop this announce and test_a_bare_open_with_no_idle_instance_places_one_and_announces_it reddens.
        store._event("persona_instance.created", updated, {})
    with timed_create_subphase("event_append_ms"):
        store._event("persona_instance.chat_opened", updated, payload)
    return updated


def rollback_chat_root_bind(
    store: PersonaInstanceStore,
    *,
    persona_instance_id: str,
    root_session_id: str,
    previous: PersonaInstance | None,
) -> bool:
    """Retract an :func:`open_chat` bind whose transcript row never landed; returns whether it wrote.

    ``mint_chat_root`` binds BEFORE its first session-visible write (the bind proves
    the target live); when that write then fails, this puts back the row's
    ``previous`` pointer and mode (``None`` when the bind made the row: no pointer,
    ``configured``), so the next mint makes a fresh root. It retracts on IDENTITY —
    only while the live pointer still names ``root_session_id`` — and never raises:
    it runs inside a failure handler that already holds the real cause.
    """

    instance_id = safe_assignment_token(persona_instance_id)
    root = safe_assignment_text(root_session_id, limit=200)
    if not instance_id or not root:
        return False
    try:
        live = store.get(instance_id)
    except Exception:
        return False
    if safe_assignment_text(live.default_chat_session_id, limit=200) != root:
        return False
    live.default_chat_session_id = previous.default_chat_session_id if previous else None
    # The mode moves with the pointer: a row left ``chat`` with no chat out-ranks an idle sibling in Eternia.
    live.mode = (previous.mode if previous else None) or InstanceMode.CONFIGURED.value
    try:
        store.update(live)
    except Exception:
        logging.getLogger(__name__).warning(
            "could not retract the chat-root bind for %s; "
            "its default chat pointer may name an unwritten transcript",
            instance_id,
            exc_info=True,
        )
        return False
    return True


def create_operator_chat(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    display_name: str,
    session_id: str | None = None,
    client_scope: str | None = None,
    persona_instance_id: str | None = None,
) -> PersonaInstance:
    """A new chat titled ``display_name`` on ``persona_instance_id`` (a ``profile_<name>`` persona: its own channel).

    The caller names a placed instance (an agent's bare name is refused). Refusals
    come before the durable root, so a refused bind leaves no titled thread.
    ``display_name`` names the seat only when this call makes it.
    """

    normalized_persona = _normalize_instance_source_persona(persona_id)
    instance_id = _bind_target_id(normalized_persona, persona_instance_id)
    root = session_id or persona_chat_session_id_for(instance_id)
    store.assert_bindable(persona_id=normalized_persona, session_id=root, persona_instance_id=instance_id)
    return store.open_chat(
        persona_id=normalized_persona,
        persona_instance_id=instance_id,
        session_id=_durable_chat_root(
            root, persona_id=normalized_persona, display_name=display_name, client_scope=client_scope,
        ),
        display_name=display_name,
    )

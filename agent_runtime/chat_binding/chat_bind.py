"""The chat bind actions: bind an instance to a durable chat, open a titled operator chat, add a placed instance
with its chat, and persist the chat root they bind.

Moved up from agents' ``chat_binding`` and the store (owner ruling 2026-12-21,
``RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER``): agents keeps the unbind and refusal
steps its store uses (``chat_binding``: ``assert_bindable``, ``clear_chat_session_binding``); the binds that need chats are here, with their callers.

Functions taking the ``PersonaInstanceStore`` writer as their first argument. Every write goes through
``store.update`` and every announcement through ``store.event``.

The seat-name rule (coordinator ruling 2026-12-20; a seat rename is a reviewed
edit, ``agent_edits``): the name a bind asks for names the seat only
when that same bind makes the seat. A held seat keeps its name; the asked name
titles the chat (``durable_chat_root``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from hermes_time import now

from agent_runtime.agents import AgentNotPlacedError, timed_span
from agent_runtime.chat_binding.chat_heads import first_bind_chat_head
from agent_runtime.chats import resolve_process_chat_scope
from agent_runtime.chat_binding.persona_chat_durability import ensure_durable_persona_chat_root
from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import (
    CHAT_HEAD_KIND_PER_PROFILE,
    PROFILE_PERSONA_PREFIX,
    InstanceKind,
    InstanceMode,
    PersonaInstance,
    PersonaInstancesUnreadable,
    _normalize_instance_source_persona,
    display_name_for_profile,
    persona_chat_session_id_for,
    persona_instance_id_for_placement,
    safe_assignment_text,
    safe_assignment_token,
)

if TYPE_CHECKING:
    from agent_runtime.agents import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "add_instance",
    "bind_chat",
    "create_operator_chat",
    "durable_chat_root",
]

#: The row fields a bind may move. A re-open that moves none is an observation: no write, no event.
_BIND_FIELDS = ("workspace_id", "realm_id", "mode", "default_chat_session_id", "chat_head_home", "chat_head_kind")


def durable_chat_root(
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
    """

    title = safe_assignment_text(display_name, limit=120)
    with timed_span("chat_root_ms"):
        return ensure_durable_persona_chat_root(
            session_id,
            persona_id=persona_id,
            title=f"{title} chat" if title else None,
            client_scope=client_scope,
        )


def bind_chat(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    session_id: str,
    persona_instance_id: str | None = None,
    display_name: str | None = None,
    workspace_id: str | None = None,
    realm_id: str | None = None,
    correlation_id: str | None = None,
) -> PersonaInstance:
    """Bind an instance to a durable chat session without running a turn.

    A state transition only: it never makes a task, worker, run or transcript.
    Re-opening an old chat rebinds the instance to it, but for one with somebody on a messaging app
    and a story (:func:`never_an_agents_own`). ``display_name`` names the
    seat only when this bind makes it; a held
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
    # MUTATION: name a held seat here and test_a_new_chat_on_a_held_seat_keeps_the_seats_name_and_titles_the_chat
    # reddens; drop the name on a mint and test_the_first_chat_names_the_seat_it_makes reddens.
    try:
        instance, created = store.get(instance_id), False
    except FileNotFoundError:
        name = safe_assignment_text(display_name, limit=120)
        instance, created = _new_seat(instance_id, normalized_persona, name=name), True
    if not created and instance.default_chat_session_id != normalized_session and never_an_agents_own(normalized_session):
        return instance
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


def never_an_agents_own(session_id: str) -> bool:
    """Whether the chat was opened from a messaging app, is a story, or cannot be read. Such a chat never is its agent's current one,
    not even the owner's own: schedules, other agents and Work go on in the current one, and who is on the other side of
    an app's chat may change; none of them belongs in a story."""
    from agent_runtime.chats import ChatNotFound, open_chat

    try:
        # MUTATION: answer no and test_a_guests_chat_never_is_the_agents_current_one's schedule runs in Ana's chat.
        with open_chat(session_id) as (chat, _db):
            # MUTATION: leave the story out and test_a_story_never_is_its_agents_own_chat reddens.
            return chat.from_an_app or chat.story
    except ChatNotFound as missing:
        return missing.reason != "session_not_found"
    except ValueError:  # whether it is a story does not read
        return True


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
    with timed_span("instance_write_ms"):
        updated = store.update(instance)
    if created and InstanceKind.of(updated.id, updated.persona_id) is InstanceKind.PLACED:
        # Every placement announces the instance it made (owner RULED 2026-11-22); a profile's own channel is
        # not a placement.
        store.event("persona_instance.created", updated, {})
    with timed_span("event_append_ms"):
        store.event("persona_instance.chat_opened", updated, payload)
    return updated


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
    # The sessionless ask names the instance this call binds (the one derivation, agents' ``_bind_target_id``).
    instance_id = store.assert_bindable(persona_id=normalized_persona, persona_instance_id=persona_instance_id)
    root = session_id or persona_chat_session_id_for(instance_id)
    store.assert_bindable(persona_id=normalized_persona, session_id=root, persona_instance_id=instance_id)
    return bind_chat(
        store,
        persona_id=normalized_persona,
        persona_instance_id=instance_id,
        session_id=durable_chat_root(
            root, persona_id=normalized_persona, display_name=display_name, client_scope=client_scope,
        ),
        display_name=display_name,
    )


def add_instance(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    placement_id: str,
    display_name: str | None = None,
    session_id: str | None = None,
    workspace_id: str | None = None,
    realm_id: str | None = None,
    client_scope: str | None = None,
    correlation_id: str | None = None,
    without_chat: bool = False,
) -> PersonaInstance:
    # ``without_chat``: the seat alone; the caller moves a saved chat onto it.
    # ``correlation_id``: the placing gesture's token, handed to
    # ``bind_chat`` (correlation-id plan P2) — the argv
    # ``persona instance open-chat --add-instance`` door's half of the join.
    normalized_persona = _normalize_instance_source_persona(persona_id)
    normalized_placement = safe_assignment_token(placement_id)
    if not normalized_placement:
        raise ValueError("placement_id is required for an additional persona instance")
    # ONE id shape and one rule (owner ruling 2026-10-15,
    # RT-AGENT-CREATE-REFUSES-UNMARKED): every placement door already asked
    # this, but the store took any token, and that is how the unmarked
    # ``personainst_chara_a2_7b31d0e4`` ghost was minted. The doors keep
    # their typed refusals; this is the floor none of them can skip.
    from agent_runtime.vocabulary import (
        PLACEMENT_ID_NOT_DISCRIMINABLE_REASON,
        looks_like_deliberate_placement,
        placement_id_not_discriminable_message,
    )

    if not looks_like_deliberate_placement(normalized_placement):
        raise ValueError(
            f"{PLACEMENT_ID_NOT_DISCRIMINABLE_REASON}: "
            + placement_id_not_discriminable_message(normalized_placement)
        )
    instance_id = persona_instance_id_for_placement(normalized_placement)
    try:
        existing = store.get(instance_id)
    except Exception:
        existing = None
    if existing is not None and existing.persona_id != normalized_persona:
        raise ValueError(f"placement already belongs to {existing.persona_id}: {normalized_placement}")
    if without_chat:
        store.assert_bindable(persona_id=normalized_persona, persona_instance_id=instance_id)
        return existing or _seat_without_a_chat(
            store, instance_id, normalized_persona, name=safe_assignment_text(display_name, limit=120),
            workspace_id=workspace_id, realm_id=realm_id)
    normalized_session = safe_assignment_text(session_id, limit=200) if session_id is not None else None
    if normalized_session and _session_owned_by_other_instance(store, normalized_session, instance_id):
        normalized_session = None
    # The asked name titles the chat; with none asked, an existing seat's own name does.
    bound_display_name = safe_assignment_text(display_name, limit=120) or (
        safe_assignment_text(getattr(existing, "display_name", None), limit=120) if existing is not None else ""
    )
    root = normalized_session or persona_chat_session_id_for(instance_id)
    # See ``create_operator_chat``: every refusal this bind can raise is
    # decidable without writing, so it is decided before the root is made
    # durable rather than after.
    with timed_span("bindable_ms"):
        store.assert_bindable(
            persona_id=normalized_persona,
            session_id=root,
            persona_instance_id=instance_id,
        )
    # ``display_name`` names the seat only when this bind makes it (``bind_chat``).
    return bind_chat(
        store,
        persona_id=normalized_persona,
        persona_instance_id=instance_id,
        session_id=durable_chat_root(
            root,
            persona_id=normalized_persona,
            display_name=bound_display_name,
            client_scope=client_scope,
        ),
        display_name=display_name,
        workspace_id=workspace_id,
        realm_id=realm_id,
        correlation_id=correlation_id,
    )


def _seat_without_a_chat(store: PersonaInstanceStore, instance_id: str, persona_id: str, *, name: str,
                         workspace_id: str | None, realm_id: str | None) -> PersonaInstance:
    """A placed row that holds no chat yet: the first one bound to it stamps its chat head, as any first bind."""

    seat = _new_seat(instance_id, persona_id, name=name)
    seat.mode = InstanceMode.CHAT.value
    seat.workspace_id = safe_assignment_token(workspace_id) or None
    seat.realm_id = safe_assignment_token(realm_id) or None
    placed = store.update(seat)
    store.event("persona_instance.created", placed, {})
    return placed


def _session_owned_by_other_instance(store: PersonaInstanceStore, session_id: str, instance_id: str) -> bool:
    """Is this chat session already the default of a DIFFERENT instance?

    A uniqueness guard, so it answers by searching, so its negative is worth
    exactly what its enumeration is worth: an instance row that will not
    decode is an owner this loop cannot see, the guard answers ``False``, and
    a second binding lands on a session that already had one — the class-key
    fence's blind spot, one subsystem over. Refuses rather than answering
    ``False`` it cannot support.
    """
    scan = store.scan_all()
    if scan.unreadable:
        raise PersonaInstancesUnreadable(
            f"cannot establish sole ownership of chat session {session_id}: "
            f"{scan.unreadable} persona instance row(s) will not decode; "
            "repair or remove them before binding"
        )
    for instance in scan.instances:
        if instance.id != instance_id and instance.default_chat_session_id == session_id:
            return True
    return False

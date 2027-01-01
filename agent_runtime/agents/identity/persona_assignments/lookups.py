"""Identity answers that READ the roster: a chat session's owner persona, an
instance's display name, the sender-scope workspace, an instance's default chat
session, and persona comparison
(which resolves instance ids through the store).

Separate from ``identity`` because these construct a ``PersonaInstanceStore``;
``identity`` stays a leaf the store itself imports.
"""

from __future__ import annotations

import logging
from typing import Any

from agent_runtime.vocabulary import _PERSONA_CHAT_SESSION_PREFIX, canonical_chat_instance_id, normalize_persona_id
from agent_runtime.chats import chat_session_held_by, chat_session_is_held_elsewhere
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.vocabulary import is_profile_persona, safe_assignment_text, safe_assignment_token

__layer__ = "stores"

__all__ = [
    "_persona_comparison_key",
    "chat_session_owner_persona",
    "instance_runs_here",
    "normalize_persona_or_template_id",
    "persona_id_from_instance_id",
    "persona_instance_display_name",
    "personas_equal",
    "placed_instance_for",
    "resolve_default_chat_session_id_for_instance",
    "sender_scope_workspace_id",
]


def _chat_holder(session_id: str | None) -> str | None:
    """The instance holding the chat, by its id or, for one the session owner made (an id that names nobody), its row."""

    # MUTATION: drop the row and test_a_request_and_its_reply's asker, on the session owner, is no agent.
    return chat_session_held_by(session_id) or (_row_holder(str(session_id)) if session_id else None)


def _row_holder(session_id: str) -> str | None:
    from agent_runtime.chats import chat_agent

    return chat_agent(session_id)


def chat_session_owner_persona(session_id: str | None) -> tuple[str, str] | None:
    """``(persona_id, persona_instance_id)`` that owns a chat root, or ``None``.

    THE answer to "whose work is this" for anything that knows only a chat
    session id. One authority on purpose: the composition below —
    session → owning instance id → that instance's ``persona_id`` — used to be
    open-coded inside ``delivery_turn.sender_persona``, and the running-work
    projection then shipped ``owner: {persona_id: null, ...}`` on every
    delegation row rather than reach for it, which made an entire kind of work
    invisible on the operator's Activity surface. Both call sites now resolve
    here, so a delegation and a delivered dispatch can never disagree about who
    owns a thread.

    Absence is a real answer and is never softened: a session with no derivable
    owner, or an owner the instance store does not have, returns ``None``. The
    positive-ownership rule the delivery lane depends on (#64484) is exactly this
    — "no instance" means "do not deliver", never "deliver anyway" — and the
    projection's rule is its twin: an unresolved owner must be REPORTED unowned,
    never invented.

    Pure read: it opens no store it would have to create and writes nothing, so
    a read-only projection may call it.
    """

    try:
        instance_id = _chat_holder(session_id)
    except Exception:
        return None
    if not instance_id:
        return None
    try:
        instance = PersonaInstanceStore().get(instance_id)
    except Exception:
        return None
    persona_id = str(getattr(instance, "persona_id", "") or "")
    if not persona_id:
        return None
    return persona_id, instance_id


def persona_instance_display_name(persona_instance_id: Any) -> str:
    """The operator-facing NAME of an instance ("Neko Mission Lead"), or ``""``.

    THE answer to "what is this instance called" for anything that knows only an
    instance handle. It reads the same row and the same field every other naming
    surface reads — ``PersonaInstanceStore.get(...).display_name``, which is what
    ``operator_channels`` bulk-builds its ``display_names`` map out of and what
    ``persona_instance_summary`` publishes — so a delivered reply, a relayed
    message and the roster can never disagree about an agent's name.

    FAIL-SAFE BY CONSTRUCTION, and that is the whole reason it exists as a
    function rather than as three inline ``try`` blocks. Its callers are
    PRESENTATION paths: the forged delivery block (whose exceptions burn a
    delivery attempt against a cap) and the running-work projection (whose
    exceptions blank an operator's Activity lane). A name is a nicety; the
    delivery and the projection are not. So every failure — an absent row, an
    unreadable store, a home that does not hold this instance, an id that is not
    an instance handle at all — returns the empty string, and the caller falls
    back to the id it already had.

    Empty is therefore "I could not name it", never "it has no name": a caller
    must render the id rather than invent one, exactly as the relay attribution
    lane does when an instance does not resolve in the roster.

    The name comes back through :func:`safe_assignment_text` at the SAME 120-char
    bound ``operator_channels`` applies to its bulk ``display_names`` map, so a
    row carrying a novel-length name cannot widen a wire projection or a forged
    message body through this door.
    """

    handle = str(persona_instance_id or "").strip()
    if not handle:
        return ""
    try:
        instance = PersonaInstanceStore().get(handle)
    except Exception:
        # DEBUG, not WARNING: an unresolvable name is an ordinary outcome for a
        # retired instance or a cross-home read, and a delivery lane that logged
        # a warning per pass would drown the one that matters.
        logging.getLogger(__name__).debug(
            "persona_instance_display_name could not resolve instance=%s",
            handle,
            exc_info=True,
        )
        return ""
    return safe_assignment_text(getattr(instance, "display_name", None), limit=120)


def sender_scope_workspace_id(
    session_id: str | None,
    *,
    instance_store: PersonaInstanceStore | None = None,
    active_workspace_id: str | None = None,
) -> str | None:
    """The workspace scope a chat SENDER addresses a target from.

    The single impure derivation shared by every addressable-roster surface that
    resolves a target for a SENDER (mission-chat target guard, ``agent_chat``
    threads/open): session → the owning instance → that instance's own workspace
    pointer (falling back to the active workspace for a runtime-global sender).
    A session with no derivable owner, or no session at all (a bare operator/CLI
    invocation), scopes to the active workspace — so the resolver degrades to the
    active scene rather than hiding the whole roster.

    Pairs with the pure :mod:`agent_runtime.agents.workspace_scope` filters: this
    answers "which workspace am I addressing FROM"; those answer "which rows are
    addressable from that workspace". ``active_workspace_id`` /
    ``instance_store`` are injectable for tests and to reuse a caller's store.
    """

    from agent_runtime.agents.workspace_scope import effective_workspace_id

    if active_workspace_id is None:
        from agent_runtime.store import WorkspaceStore

        active_workspace_id = WorkspaceStore().active_id()
    scope_workspace_id = active_workspace_id
    sender_session = safe_assignment_text(session_id, limit=200)
    if not sender_session:
        return scope_workspace_id
    sender_instance_id = _chat_holder(sender_session)
    if not sender_instance_id:
        return scope_workspace_id
    if instance_store is None:
        instance_store = PersonaInstanceStore()
    try:
        sender_instance = instance_store.get(sender_instance_id)
    except Exception:
        sender_instance = None
    if sender_instance is None:
        return scope_workspace_id
    return effective_workspace_id(sender_instance, active_workspace_id=active_workspace_id)


def resolve_default_chat_session_id_for_instance(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    persona_instance_id: str | None = None,
) -> str | None:
    """Return the target's EXISTING default chat session id WITHOUT minting.

    Read the canonical instance pointer and return its bound session ONLY when it
    is a chat of this instance. Returns ``None`` when the target
    has never chatted (or its pointer is a task/worker session) — the honest
    "no thread yet" answer the read verbs (``agent_chat_threads`` /
    ``agent_chat_open``) surface instead of fabricating a session. Never writes.
    """
    instance_id = canonical_chat_instance_id(persona_id, persona_instance_id)
    if not instance_id:
        return None  # a bare agent names no instance, so it has no thread
    try:
        existing = store.get(instance_id)
    except Exception:
        existing = None
    if existing is not None:
        existing_session = safe_assignment_text(
            getattr(existing, "default_chat_session_id", None), limit=200
        )
        # Only this instance's own chat: never a task's or worker's session, nor a pointer naming a sibling's chat
        # (it folded ``personainst_qa`` onto its copy's lane, 2026-07-18), which the next send mints anew. An old
        # chat's id says whose it is, a move aside (``chat_moves``); a chat made on the session authority, its row.
        # MUTATION: ask the id alone and an agent's scheduled runs open a new chat each time.
        if existing_session and (
            not chat_session_is_held_elsewhere(existing_session, instance_id)
            if existing_session.startswith(_PERSONA_CHAT_SESSION_PREFIX)
            else _row_holder(existing_session) == instance_id
        ):
            return existing_session
    return None


def persona_id_from_instance_id(persona_instance_id: str) -> str:
    """Which persona does this instance id belong to? Row first, shape second."""

    token = safe_assignment_token(persona_instance_id)
    try:
        return PersonaInstanceStore().get(token).persona_id
    except Exception:
        pass
    if token.startswith("personainst_"):
        raw = token.removeprefix("personainst_")
        return normalize_persona_id(raw)
    try:
        return normalize_persona_id(token)
    except ValueError as exc:
        raise ValueError(f"unsupported persona instance {persona_instance_id!r}") from exc


def normalize_persona_or_template_id(persona_id: str) -> str:
    raw = str(persona_id or "").strip()
    if safe_assignment_token(raw).startswith("personainst_"):
        # Mission Control payloads, legacy SessionDB rows, and agent tool calls
        # routinely leak persona INSTANCE ids into persona-id slots. Resolve
        # them here — the one persona-id boundary — instead of rejecting, so
        # every chat entry point accepts either form.
        return persona_id_from_instance_id(raw)
    return normalize_persona_id(raw)


def _persona_comparison_key(value: Any) -> str:
    """Resolve an instance-shaped target before comparing canonical persona IDs."""

    try:
        canonical = normalize_persona_or_template_id(value)
    except Exception:
        canonical = value
    return safe_assignment_token(canonical)


def personas_equal(left: Any, right: Any) -> bool:
    """Compare through one owner; an absent identity never grants access."""

    left_key = _persona_comparison_key(left)
    if not left_key:
        return False
    return left_key == _persona_comparison_key(right)


def placed_instance_for(persona_id: str | None, instances: Any = None) -> Any:
    """The instance that answers for an agent named by its bare id, or ``None`` when it is placed nowhere.

    RT-FU-THE-LAST-READERS-THAT-GUESS-AN-AGENTS-HIDDEN-COPY-NAME-ASK-FOR-ITS-PLACED-INSTANCE: nothing
    mints the hidden copy ``personainst_<persona>`` any more (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-
    EVERY-AGENT), so a reader that derived that id answered "not found" for every agent. The ONE read-only
    answer instead: the agent's placed instances (a ``workspace_id`` set), the Default workspace's first,
    then the store's order. A profile's own channel ``personainst_profile_<name>`` keeps its id (it is the
    profile's, not a hidden copy) and is answered as itself. Never writes, never places: the operator's
    "reuse idle, else place" is ``agent_lifecycle.staff.reuse_or_place``.

    *instances* is the roster already read (any iterable of rows); ``None`` reads the store.
    """

    from agent_runtime.workspaces import DEFAULT_WORKSPACE_ID
    from agent_runtime.vocabulary import persona_instance_id_for

    persona = normalize_persona_id(str(persona_id or ""))
    if not persona:
        return None
    if is_profile_persona(persona):
        own = persona_instance_id_for(persona)
        if instances is not None:
            return next((row for row in instances if getattr(row, "id", None) == own), None)
        try:
            return PersonaInstanceStore().get(own)
        except Exception:  # a miss is an answer
            return None
    if instances is None:
        try:
            instances = PersonaInstanceStore().list_all()
        except Exception:
            return None
    rows = list(instances)
    placed = [
        row
        for row in rows
        if getattr(row, "persona_id", None) == persona and getattr(row, "workspace_id", None)
    ]
    # MUTATION: drop the Default-first order and test_the_default_workspaces_instance_answers_first reddens.
    placed.sort(key=lambda row: getattr(row, "workspace_id", None) != DEFAULT_WORKSPACE_ID)
    return placed[0] if placed else None


def instance_runs_here(runtime_root: str) -> bool:
    """The instance lives in THIS runtime's store (an instance of another machine is not runnable here)."""

    import os

    from agent_runtime.install_roots import path_here, roots

    def norm(value: Any) -> str:
        return os.path.normcase(os.path.abspath(str(value)))

    recorded = str(runtime_root or "").strip()
    # MUTATION: compare it as recorded and test_a_moved_account_goes_on's board has no agent to start.
    return bool(recorded) and norm(path_here(recorded)) == norm(roots.store_root())

"""ONE authority for *which* chat ``SessionDB`` is the operator-visible one.

Background: ``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/chat-session-presence-authority.md``
(stage P1 — "one acquisition, zero policy change"). This module is the single
place the runtime decides which ``state.db`` holds persona-chat transcripts, so
a new consumer can no longer re-decide it wrongly.

The live defect this retires (2026-07-27, the cockpit read-lane gap)
-------------------------------------------------------------------

The persona-instance store DELIBERATELY collapses a per-profile
``HERMES_HOME`` onto the shared runtime root: ``resolution._default_hermes_root``
maps ``<root>/profiles/<x>`` back to ``<root>``, so every profile shares ONE
``persona_instances/`` directory and therefore ONE
``default_chat_session_id`` per instance.

The chat ``SessionDB`` those pointers dereference did **not** collapse.
``agent_runtime.install_roots.profile_home.get_hermes_head_home()`` falls back to
``get_hermes_home()`` whenever no head authority is named — and only the
Launcher names one (``HERMES_HEAD_HOME=<root>/profiles/base``, set in
``mission_control_settings.dart``). So a CLI-lane turn running under a
profile home minted its transcript into ``<root>/profiles/<active>/state.db``
while writing the binding into the SHARED store. The Mission Control read lane
then opened the head DB, failed to find the session, and dropped the row as
``session_not_in_db``.

Live evidence at the time of writing: the three most recently updated
persona-instance bindings in ``X:\\Eternia\\.hermes\\agent-runtime`` pointed at
sessions that existed only in ``profiles/alice/state.db``; the cockpit — reading
``profiles/base/state.db`` — listed only the older bindings whose sessions
happened to live there.

Why chat history lives in ``agent-profile:base`` and not in the chat's own agent profile: this split
read. One head had to be pinned for every chat so the write lane and the read lane opened the same
``state.db``, and the Launcher already named ``profiles/base``; nothing per-agent was decided. That is
the ``agent-profile:base`` of the three "base"s (``agent_runtime/install_roots/namespace_layout.py`` docstring,
row RT-THREE-BASES — not the base-root, and not ``persona-instance:base``). Naming-map ruling 4 moves
each persona instance's chat head to its own agent profile (``RT-CHAT-HEAD-PER-PROFILE``).

The fix is to give the shared runtime root a **recorded head pointer**. The
process that legitimately knows the operator head (``harness serve``, which the
Launcher always starts with an explicit ``HERMES_HEAD_HOME``) publishes it once
into the shared store; every later process that names no head of its own reads
it instead of degrading to its own profile home. Env and relay context always
win over the pointer, so this can only ever *narrow* the ambient fallback.

Resolution ladder (highest first)
---------------------------------

======================  =====================================================
``RELAY_CONTEXT``       the ``_HERMES_HEAD_HOME`` ContextVar — a nested relay
                        turn can never escape the operator that started it,
                        except into a ``per_profile`` record's own home (below).
``ENV_HEAD_HOME``       ``HERMES_HEAD_HOME`` — what the Launcher supplies.
``INSTANCE_RECORDED``   the chat head the persona instance bound to this
                        conversation RECORDED at bind/turn time
                        (``PersonaInstance.chat_head_home``). Consulted only
                        when the caller names a ``session_id`` — the chat head
                        is a PER-CONVERSATION fact, so this rung answers for
                        one conversation, never for the process. Requires the
                        store root to be resolvable, which the machine root
                        anchor (``root_anchor.py``) guarantees for ambient
                        processes on an anchored machine.
``SHARED_ROOT_POINTER`` ``<store_root>/chat_head_home.json`` — published by an
                        explicitly-headed process for this runtime root.
``CONFIG_DECLARED``     ``agent_runtime.head_home`` in the runtime config the
                        resolver itself reads — DECLARED at ``harness serve``
                        boot by ``root_anchor.py`` into the platform-default
                        ``config.yaml``. AUTHORITATIVE: a recorded machine
                        fact written by a process that knew, not a guess.
                        Below the pointer, which is per-runtime-root and
                        republished every boot; above the ambient guess. It
                        earns its rung by being reachable where the pointer is
                        NOT — the pointer requires a resolvable store root
                        (that is how the 2026-08-12 shadow runtime hid), the
                        declaration is read straight from the config an
                        environment-less process already opens. See
                        :func:`declared_chat_head_home` for the one condition
                        that skips it.
``AMBIENT_HOME``        degraded: ``get_hermes_home()``. NOT authoritative;
                        this is the state the 2026-07-25 binding massacre and
                        the 2026-07-27 read-lane gap were both computed in.
======================  =====================================================

The ``INSTANCE_RECORDED`` rung does DOUBLE DUTY — resolve and verify. When an
AUTHORITATIVE rung other than the instance record names a DIFFERENT head than
the record (the explicit env/relay head above it, or the recorded rung below it
— the shared-root pointer, else the config declaration), the scope carries a
typed :class:`ChatScopeMismatch` instead of silently preferring one side: one
of the two authorities is wrong, and a read served from either could be
answering from the wrong store. Only the STRONGEST recorded rung present is
compared, because the mismatch names one disagreeing authority and the pointer
outranks the declaration. The AMBIENT guess disagreeing with the record is NOT
a mismatch — a guess losing to a recorded fact is this rung doing its job (that
rescue is the 2026-08-12 incident retired). Absence is not a mismatch either:
an instance predating the stamp (``chat_head_home is None``) falls through to
the pointer exactly as before.

A record stamped ``chat_head_kind == per_profile`` (chat-head-per-profile plan
§7.2 decisions 1 and 4) is the instance's OWN agent profile home, not a copy of
the process head, so it outranks ``ENV_HEAD_HOME`` for its conversation and is
never a mismatch against the env, the pointer or the declaration — they name
the PROCESS default, which is a different fact. It outranks ``RELAY_CONTEXT``
too (plan §2.5): the relay context records the OPERATOR who started a nested
turn — the process default for that turn's head-less reads — not the head of
the target's conversation. A ``per_profile`` record whose home is
gone does NOT fall through: falling back to the process head is a write into
the wrong store, the very split this module retires, so the scope carries
``refusal == CHAT_HEAD_MISSING`` and :func:`open_chat_session_db` opens nothing.
:func:`resolve_instance_chat_scope` is the same answer for a caller holding the
instance rather than a session id.

One divergence the mismatch machinery does NOT model, and why it is reported
separately: when the POINTER wins, a ``CONFIG_DECLARED`` value naming a
different directory is never compared — ``ChatScopeMismatch`` is about the
instance record versus the resolving rung, not about two recorded authorities
disagreeing with each other. Those two drift apart by design (the pointer is
rewritten on every explicitly-headed serve boot; the declaration is
write-once), so the losing declaration rides the scope as
``declared_head_home`` with a ``declaration_diverges`` flag, and surfaces in
the ``--json`` scope block. It does not change which rung wins.

Two postures ride the scope, and callers declare which one they need rather
than re-deriving a guard:

* ``authoritative`` — some authority named this head (anything but
  ``AMBIENT_HOME``). Enough to READ a transcript or MINT one.
* ``explicitly_named`` — THIS process named it (relay context or env). The
  destructive lane (``persona_assignments`` binding repair) requires this, so
  its behavior is byte-identical to the shipped ``8c3942a21`` guard: a recorded
  pointer must never be enough to clear a live binding.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import configured_head_home
from agent_runtime.chats.sessions.chat_head_records import (
    chat_head_pointer_path,
    declared_chat_head_home,
    home_in_this_root,
    recorded_chat_head_home,
)
from agent_runtime.chats.sessions.chat_scope_model import (
    CHAT_HEAD_MISSING,
    ChatHeadSource,
    ChatScopeMismatch,
    ChatSessionScope,
    InstanceChatHead,
    InstanceChatHeadStatus,
    _same_path,
)
from agent_runtime.vocabulary import register_process_state, write_json_atomic

__layer__ = "stores"

__all__ = [
    "bind_chat_head_instances",
    "configured_head_home",
    "publish_chat_head_home",
    "recorded_instance_chat_head",
    "resolve_chat_session_scope",
    "resolve_instance_chat_scope",
    "resolve_process_chat_scope",
]


def resolve_chat_session_scope(*, session_id: str) -> ChatSessionScope:
    """Resolve the chat-database scope FOR ONE CONVERSATION. Never raises.

    ``session_id`` is REQUIRED, and that is the entire point of this entry
    point: the ``INSTANCE_RECORDED`` rung is consulted between the explicit
    env/relay rungs and the shared-root pointer, and the returned scope carries
    the lookup result plus any :class:`ChatScopeMismatch` between authorities.

    It used to default to ``None``. That made the process ladder the path of
    least resistance: a caller holding a session id could omit it and resolve
    some OTHER frame of reference, and because a wrong root answers
    ``ok: true, count: 0`` rather than failing, the omission stayed invisible
    at every layer above. Callers with no conversation in hand now say so by
    name via :func:`resolve_process_chat_scope`, which turns every session-less
    resolution from an omission into a greppable decision.
    """

    if not isinstance(session_id, str) or not session_id.strip():
        # A blank id is the same omission wearing a different hat. This
        # function never raises, so resolve — but on the PROCESS ladder, never
        # with the instance rung: a blank id must not be able to adopt some
        # other conversation's recorded head.
        return _resolve_chat_scope(None)
    return _resolve_chat_scope(session_id)


def resolve_process_chat_scope() -> ChatSessionScope:
    """Resolve the PROCESS-level chat scope: env/relay → pointer → ambient.

    The ``INSTANCE_RECORDED`` rung is deliberately not consulted, so
    ``instance_head`` and ``mismatch`` are always ``None`` on the result.

    Three kinds of caller belong here, and nothing else does:

    * process-wide plumbing with no conversation in hand — log directories,
      default SessionDB acquisition, posture checks such as
      ``explicitly_named``;
    * observability stamping the PROCESS frame of reference, where a
      per-conversation stamp would be a different fact and would overstate
      what the envelope knows;
    * the binder that WRITES the instance record. A writer that consulted the
      rung it maintains would let a stale head re-affirm itself forever
      instead of being corrected by the pointer beneath it.
    """

    return _resolve_chat_scope(None)


def resolve_instance_chat_scope(instance: Any) -> ChatSessionScope:
    """The chat scope FOR ONE PERSONA INSTANCE — the door beside the process one.

    Plan §7.2 decision 4: a ``per_profile`` record whose home exists answers
    ``INSTANCE_RECORDED``; a ``per_profile`` record whose home is gone answers
    the typed :data:`CHAT_HEAD_MISSING` refusal; every other record answers the
    process scope. Above ``RELAY_CONTEXT`` too, exactly as on the ladder: a
    relay turn runs on its TARGET's head (plan §2.5). Never raises.
    """

    return _per_profile_scope(_instance_chat_head(instance)) or resolve_process_chat_scope()


def _per_profile_scope(instance_head: InstanceChatHead | None) -> ChatSessionScope | None:
    """The scope a ``per_profile`` record answers, or ``None`` for any other record."""

    if instance_head is None or not instance_head.per_profile or instance_head.head_home is None:
        return None
    missing = instance_head.status is InstanceChatHeadStatus.RECORDED_HOME_MISSING
    if not (missing or instance_head.recorded):
        return None
    return ChatSessionScope(
        instance_head.head_home,
        ChatHeadSource.INSTANCE_RECORDED,
        instance_head=instance_head,
        refusal=CHAT_HEAD_MISSING if missing else None,
    )


def _resolve_chat_scope(session_id: str | None) -> ChatSessionScope:
    """The shared ladder behind both public entry points. Never raises."""

    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_head_home, hermes_head_home_is_authoritative

    instance_head = (
        recorded_instance_chat_head(session_id) if session_id else None
    )

    def _mismatch_against(head: Path, source: ChatHeadSource) -> ChatScopeMismatch | None:
        if (
            instance_head is not None
            and instance_head.recorded
            and instance_head.head_home is not None
            and not _same_path(instance_head.head_home, head)
        ):
            return ChatScopeMismatch(
                recorded_head=instance_head.head_home,
                resolved_head=head,
                resolved_source=source,
            )
        return None

    try:
        explicit = bool(hermes_head_home_is_authoritative())
    except Exception:  # pragma: no cover - defensive
        explicit = False

    if explicit:
        try:
            head = Path(get_hermes_head_home())
        except Exception:  # pragma: no cover - defensive
            explicit = False
        else:
            source = _explicit_source(head)
            per_profile = _per_profile_scope(instance_head)
            if per_profile is not None:
                # A per-profile record outranks the env head AND the relay
                # context: both name the PROCESS default (the operator who
                # started the turn), the record this conversation's own home —
                # so a relay turn runs on its TARGET's head (plan §2.5).
                return per_profile
            # The explicit head still WINS resolution — env/relay outrank the
            # record — but a disagreeing record is surfaced, never dropped:
            # either the stamp is stale or the environment is wrong, and only
            # the caller's posture knows whether that must refuse.
            return ChatSessionScope(
                head,
                source,
                instance_head=instance_head,
                mismatch=_mismatch_against(head, source),
            )

    per_profile = _per_profile_scope(instance_head)
    if per_profile is not None:
        return per_profile

    pointer = recorded_chat_head_home()
    declared = declared_chat_head_home()

    if (
        instance_head is not None
        and instance_head.recorded
        and instance_head.head_home is not None
    ):
        # Verify against the STRONGEST recorded rung that answered: the
        # pointer if there is one, else the config declaration. Both are
        # authorities, so a disagreement with either is the same finding —
        # naming the stronger one keeps the mismatch about one authority
        # rather than an ambiguous set.
        if pointer is not None:
            mismatch = _mismatch_against(pointer, ChatHeadSource.SHARED_ROOT_POINTER)
        elif declared is not None:
            mismatch = _mismatch_against(declared, ChatHeadSource.CONFIG_DECLARED)
        else:
            mismatch = None
        return ChatSessionScope(
            instance_head.head_home,
            ChatHeadSource.INSTANCE_RECORDED,
            instance_head=instance_head,
            mismatch=mismatch,
        )

    if pointer is not None:
        # The pointer WINS — it is the fresher fact, republished every
        # explicitly-headed serve boot, while the declaration below is
        # write-once. But a declaration naming a different directory is a
        # standing divergence between two recorded authorities, and until now
        # it was compared against nothing: the mismatch machinery models
        # instance-record vs resolving rung only. Carry the loser so the
        # ``--json`` scope block can say so. Resolution is unchanged.
        return ChatSessionScope(
            pointer,
            ChatHeadSource.SHARED_ROOT_POINTER,
            instance_head=instance_head,
            declared_head_home=declared,
        )

    if declared is not None:
        return ChatSessionScope(
            declared, ChatHeadSource.CONFIG_DECLARED, instance_head=instance_head
        )

    try:
        ambient = Path(get_hermes_head_home())
    except Exception:  # pragma: no cover - defensive
        ambient = Path(get_hermes_home())
    return ChatSessionScope(
        ambient, ChatHeadSource.AMBIENT_HOME, instance_head=instance_head
    )


class _ChatHeadInstances:
    """Where the persona instances that record a chat's head are read from: the agents feature's instance store
    and its minted-owner reading, bound at the process start (``install_harness_globals``) so this store names no
    feature above it. Unbound, the instance rung cannot run and answers ``UNRESOLVABLE``."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        #: Every persona instance record (``PersonaInstanceStore().list_all``), read per lookup.
        self.list_all: Callable[[], list[Any]] | None = None
        #: The instance id a minted chat session belongs to (``chat_session_owner_instance_id``), or None.
        self.owner_of: Callable[[str], str | None] | None = None


_INSTANCES = _ChatHeadInstances()
register_process_state(__name__, _INSTANCES.reset, holds=("_INSTANCES",))


def bind_chat_head_instances(list_all: Callable[[], list[Any]], owner_of: Callable[[str], str | None]) -> None:
    """Bind the instance records and the minted-owner reading :func:`recorded_instance_chat_head` reads."""
    _INSTANCES.list_all, _INSTANCES.owner_of = list_all, owner_of


def recorded_instance_chat_head(session_id: str) -> InstanceChatHead:
    """The chat head the persona instance bound to *session_id* recorded.

    Reads the ONE persona-instance store (via :mod:`agent_runtime.install_roots.roots`'
    resolved store root — no parallel lookup path), matching the exact minted
    owner before the legacy ``default_chat_session_id`` binding. Independent
    conversations keep their owner's head when another chat is selected.
    Never raises; every failure mode is a
    typed :class:`InstanceChatHeadStatus`, because "the lookup could not run"
    must never masquerade as "no record exists".
    """

    normalized = str(session_id or "").strip()
    if not normalized:
        return InstanceChatHead(InstanceChatHeadStatus.NO_INSTANCE)
    list_all, owner_of = _INSTANCES.list_all, _INSTANCES.owner_of
    if list_all is None or owner_of is None:
        return InstanceChatHead(InstanceChatHeadStatus.UNRESOLVABLE)
    try:
        instances = list_all()
    except Exception:
        return InstanceChatHead(InstanceChatHeadStatus.UNRESOLVABLE)
    owner = owner_of(normalized)
    match = next((instance for instance in instances if instance.id == owner), None)
    if match is not None:
        return _instance_chat_head(match)
    for instance in instances:
        if getattr(instance, "default_chat_session_id", None) == normalized:
            match = instance
            break
    if match is None:
        return InstanceChatHead(InstanceChatHeadStatus.NO_INSTANCE)
    return _instance_chat_head(match)


def _instance_chat_head(match: Any) -> InstanceChatHead:
    """One instance record's chat head, typed — shared by the ladder and the instance door."""

    instance_id = str(getattr(match, "id", "") or "") or None
    recorded = str(getattr(match, "chat_head_home", None) or "").strip()
    head_kind = str(getattr(match, "chat_head_kind", None) or "").strip() or None
    if not recorded:
        return InstanceChatHead(
            InstanceChatHeadStatus.UNRECORDED, instance_id=instance_id
        )
    candidate = Path(recorded).expanduser()
    if (pointer := chat_head_pointer_path()) is not None:
        candidate = home_in_this_root(candidate, pointer.parent)
    try:
        home_exists = candidate.is_dir()
    except OSError:  # pragma: no cover - defensive
        home_exists = False
    if not home_exists:
        # The stale-pointer posture, mirrored: a recorded home that no longer
        # exists must not strand the conversation in a directory nothing
        # writes — but it falls through under its OWN name, never silently.
        return InstanceChatHead(
            InstanceChatHeadStatus.RECORDED_HOME_MISSING,
            head_home=candidate,
            instance_id=instance_id,
            head_kind=head_kind,
        )
    return InstanceChatHead(
        InstanceChatHeadStatus.RECORDED,
        head_home=candidate,
        instance_id=instance_id,
        head_kind=head_kind,
    )


def publish_chat_head_home(scope: ChatSessionScope | None = None) -> Path | None:
    """Record this process's EXPLICIT head home for the shared runtime root.

    The single writer of the pointer, called once from the long-running
    ``harness serve`` boot — the process the Launcher always starts with an
    explicit ``HERMES_HEAD_HOME``. Returns the published path, or ``None`` when
    nothing was published (no explicit head, no resolvable store root, or the
    pointer already says this).

    Best effort by contract: publishing is a convenience for OTHER processes and
    must never be able to fail the process that happens to know the answer.
    """

    resolved = scope or resolve_process_chat_scope()
    if not resolved.explicitly_named:
        return None
    path = chat_head_pointer_path()
    if path is None:
        return None
    existing = recorded_chat_head_home()
    if existing is not None and _same_path(existing, resolved.head_home):
        return None
    payload = {
        "head_home": str(resolved.head_home),
        "source": resolved.source.value,
    }
    try:
        from hermes_time import now

        payload["recorded_at"] = now().isoformat()
    except Exception:  # pragma: no cover - a timestamp is not load-bearing
        pass
    try:
        write_json_atomic(path, payload)
    except Exception:
        return None
    return resolved.head_home


# ── internals ───────────────────────────────────────────────────────────────


def _explicit_source(head: Path) -> ChatHeadSource:
    """Attribute an explicit head to the env when the env named exactly it.

    Deliberately derived by comparison rather than by reaching into
    ``hermes_constants``' private ContextVar: a relay head that differs from the
    env value is precisely the nesting case ``RELAY_CONTEXT`` exists to name.
    """

    configured = configured_head_home()
    if configured and _same_path(Path(configured).expanduser(), head):
        return ChatHeadSource.ENV_HEAD_HOME
    return ChatHeadSource.RELAY_CONTEXT

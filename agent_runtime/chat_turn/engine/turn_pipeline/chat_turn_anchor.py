"""Which chat a ``mission chat message`` turn targets and who is asking: anchor, target, named root, relay bind.

Separate because these steps decide the turn's caller, persona, instance and named root before anything is
written; ``chat_turn_root`` then makes or finds the root, and ``chat_turn_message`` runs the turn. Each step
returns its result, or raises ``TurnRefused`` once it has emitted a refusal.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import uuid
from dataclasses import dataclass, replace
from typing import Any
from agent_runtime.chats import (
    is_canonical_session_persistence,
)
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.running_work import (
    resolve_dispatch_session_decision,
    session_established_payload,
)
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.chats import ConversationOwnerError
from .chat_turn_instruments import (
    _bundle_cursor_after_plugin_discovery,
    _registry_probe_rounds,
    _visibility_bundle_builds,
)
from .chat_turn_setup import (
    _bind_mission_chat_delivery_capability,
    _normalize_deferred_thread_policy,
)
from agent_runtime.chat_turn.engine.persona_chat_events import (
    mission_chat_emit,
    publish_persona_chat_send_refused_event,
)
from .chat_request import (
    _resolve_mission_chat_clarify_binding,
)
from agent_runtime.chats import explicit_root_owner
from .chat_turn_target import (
    _session_target,
    bind_turn,
    caller_instance_pin,
    resolve_turn_instance,
    resolve_turn_persona,
)

__layer__ = "lanes"
__all__ = [
    "ResolvedTurn",
    "TurnAnchor",
    "TurnRefused",
    "anchor_turn",
    "bind_turn_relay",
    "check_explicit_root",
    "publish_pre_lease_refusal",
    "resolve_turn_target",
]


@dataclass(frozen=True)
class TurnAnchor:
    """What the first statements of the turn fix: its phase marks, caller principal and baselines."""

    phases: Any
    principal: Any
    peer: str | None
    bundle_cursor: Any


@dataclass(frozen=True)
class ResolvedTurn:
    """The turn's resolved target, carried between steps (``replace`` rewrites a field)."""

    cfg: Any
    persona: Any
    normalized_persona: str
    relay_chain_in: Any
    turn_relay_chain: Any
    relay_deadline: Any
    instance_store: Any
    persona_instance_id: str | None
    session_id: str | None
    stated_session_id: str | None
    clarify_binding: Any
    session_established: Any
    requested_by_session: str
    client_message_id: str



class TurnRefused(Exception):
    """A step refused the send and already emitted its refusal; ``exit_code`` is the verb's exit."""

    def __init__(self, exit_code: int) -> None:
        super().__init__(exit_code)
        self.exit_code = exit_code


def anchor_turn(args) -> TurnAnchor:
    """The turn's monotonic anchor, its per-turn baselines and the caller's principal bind.

    FIRST statement of the handler, ahead of the capability bind, the config load and every
    resolution, because everything after it is admission cost the operator is waiting through. The
    emitter's own ``ttft_ms`` clock starts far later (after replay checks, the native-history load,
    the turn-context build and the observability row), so on a cold turn it cannot see the profile
    bootstrap; this anchor closes that gap. ``ttft_ms`` keeps its meaning; these phases are a
    superset of it. One ``time.monotonic()`` read; see ``agent_runtime.chat_turn.engine.mission_chat_phases``
    for the honesty contract every mark obeys.

    A peer turn takes the root the dispatcher resolved (an owned root or a fresh mint) and never
    runs the ordinary default selection a second time on this side of the worker handoff.

    The baselines are DELTA near ends, sampled on the turn's own thread before any of its work runs,
    because each counter is thread-cumulative and serve reuses pooled threads: Stage 4's
    ``registry_probe_rounds``; the chat-lane visibility bundle's build count (before the
    turn-context build, where the first bundle lookup happens); and CP-7's moved-component cursor,
    which says WHICH keyed input moved when the counter says a rebuild happened. The per-request
    capability bind follows, so every path after it, refusals included, runs with the truthful
    answer bound.
    """
    from agent_runtime.chat_turn.engine.mission_chat_phases import TurnPhaseMarks
    from agent_runtime.chats import current_chat_principal, require_peer_chat

    turn_phases = TurnPhaseMarks()
    # h-prereq-window: the send_prep_receipt's join key, the one chat_turn_accept_to_anchor carries.
    turn_phases.receipt_turn = getattr(args, "client_message_id", None)
    # Home's ready chat is taken at the send's accept, before the ack (chat_turn._ready_on_first_message).
    principal = current_chat_principal()
    peer = principal.peer_install_id if principal else None
    if principal is not None:
        principal.require_live()
    if peer:
        args.session_id = principal.peer_session_id
        args.new_session = not args.session_id
        if args.session_id:
            require_peer_chat(args.session_id, peer)
    turn_phases.set_baseline("registry_probe_rounds", _registry_probe_rounds())
    turn_phases.set_baseline("visibility_bundle_builds", _visibility_bundle_builds())
    bundle_cursor = _bundle_cursor_after_plugin_discovery()
    _bind_mission_chat_delivery_capability()
    _normalize_deferred_thread_policy(args)
    return TurnAnchor(phases=turn_phases, principal=principal, peer=peer, bundle_cursor=bundle_cursor)


def resolve_turn_target(args, anchor: TurnAnchor) -> ResolvedTurn:
    """The turn's persona, instance and caller-named thread: ONE instance identity for the turn.

    Steps 1-3 are ``chat_turn_target``'s, the ONE resolver ``agent_chat_send``'s admission asks too
    (RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-…). ``stated_session_id`` is what the CALLER named before
    anything overwrites it, so the settlement can tell "answered in the right thread because they
    named it" from "inherited it"; the retired lease re-entry once forced it onto ``args``.

    CLARIFY CONTINUITY is resolved here, once, after the caller's session id is read and BEFORE the
    target decision, and both consequences are free: a ticket-supplied session flows through the
    EXISTING ``unknown_chat_session`` / ``foreign_chat_session`` guards (a token for another
    instance's thread is refused as foreign with no new guard code), and a bound turn never reaches
    the omitted-session branch, so it never mints, repoints the default-thread pointer or runs the
    pre-mint gate. (It too was once stashed on ``args`` for the retired re-entry, which settled a
    ticket twice.)

    ``session_established`` says how this turn's thread was established, carried in the reply
    envelope; it is decided here for the explicit-session lane and by policy in the omitted-session
    step. No ``policy=`` here: an explicit session id outranks deployment policy, and the resolver
    short-circuits before loading the root config.yaml UNCACHED for a field the
    ``explicit_session_id`` reason never reads.

    ``requested_by_session`` is the sender's chat root for workspace-scoped target resolution (an
    agent relay threads it through; a bare operator CLI send omits it). A generated
    ``client_message_id`` is written back so the serve lane and the turn store agree on it.

    The ambiguous-target guard and the omitted-session target are decided BEFORE the SessionDB open,
    so the open can resolve this instance's chat head (chat-head plan §7.2 decision 5). The target
    projection's reuse ends before authoritative admission and binding.
    """
    from agent_runtime.chat_turn.engine.preparation_reads import InstanceReadEpoch

    cfg = load_agent_runtime_config()
    turn_target, refusal = resolve_turn_persona(args, cfg)
    if refusal is not None:
        mission_chat_emit(args, refusal)
        raise TurnRefused(2)
    normalized_persona, persona = turn_target.normalized_persona, turn_target.persona
    relay_chain_in, turn_relay_chain = turn_target.relay_chain_in, turn_target.turn_relay_chain
    instance_read_epoch = InstanceReadEpoch()
    instance_store = PersonaInstanceStore(preparation_epoch=instance_read_epoch)
    persona_instance_id = caller_instance_pin(args, normalized_persona)
    session_id, persona_instance_id = _session_target(args, persona_instance_id, normalized_persona)
    stated_session_id = session_id
    clarify_binding = _resolve_mission_chat_clarify_binding(
        args, session_id=session_id
    )
    clarify_session_id = (
        safe_assignment_text((clarify_binding or {}).get("bound_session_id"), limit=240)
        if (clarify_binding or {}).get("bound_via") == "clarify_token"
        else ""
    )
    if clarify_session_id:
        session_id = clarify_session_id
        args.session_id = clarify_session_id
    session_established = None
    if session_id:
        session_established = session_established_payload(
            resolve_dispatch_session_decision(
                clarify_session_id=clarify_session_id or None, session_id=session_id
            ),
            fresh=False,
            predecessor_session_id=None,
        )
    requested_by_session = safe_assignment_text(
        getattr(args, "requested_by_session", None), limit=200
    )
    client_message_id = safe_assignment_text(
        getattr(args, "client_message_id", None), limit=200
    ) or f"agent-chat-send-{uuid.uuid4().hex[:12]}"
    args.client_message_id = client_message_id
    persona_instance_id, refusal = resolve_turn_instance(
        instance_store=instance_store,
        normalized_persona=normalized_persona,
        raw_persona_id=getattr(args, "persona_id", None),
        persona_instance_id=persona_instance_id,
        session_id=session_id,
        relay_chain=turn_relay_chain,
        requested_by_session=requested_by_session,
        instance_read_epoch=instance_read_epoch,
        relay_chain_in=relay_chain_in,
        place=True,
    )
    instance_read_epoch.close()
    if refusal is not None:
        mission_chat_emit(args, refusal)
        raise TurnRefused(2)
    return ResolvedTurn(
        cfg=cfg, persona=persona, normalized_persona=normalized_persona,
        relay_chain_in=relay_chain_in, turn_relay_chain=turn_relay_chain,
        relay_deadline=turn_target.relay_deadline, instance_store=instance_store,
        persona_instance_id=persona_instance_id, session_id=session_id,
        stated_session_id=stated_session_id, clarify_binding=clarify_binding,
        session_established=session_established, requested_by_session=requested_by_session,
        client_message_id=client_message_id,
    )


def check_explicit_root(args, turn: ResolvedTurn, session_db, anchor: TurnAnchor) -> ResolvedTurn:
    """An explicitly named root must exist, belong to the peer that named it and be owned by the target.

    Unknown and foreign roots are pre-lease refusals, durably recorded the same way ``chat_busy``
    is (``publish_persona_chat_send_refused_event``'s docstring): the send never reaches the lease,
    so the event is the only trace it leaves. Ownership is the chats feature's rule
    (``explicit_root_owner``); the turn adopts the owner it returns as its one instance identity.
    """
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState

    session_id, peer = turn.session_id, anchor.peer
    if (
        session_id
        and is_canonical_session_persistence(session_db)
        and session_record_row(session_db, session_id) is None
    ):
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.REJECTED,
            "error_kind": ChatErrorKind.UNKNOWN_CHAT_SESSION,
            "error": f"unknown explicit persona chat root: {session_id}",
            "session_id": session_id,
            "next_expected": "open a server-minted chat root before sending",
        }
        publish_pre_lease_refusal(turn, session_id, ChatErrorKind.UNKNOWN_CHAT_SESSION)
        mission_chat_emit(args, data)
        raise TurnRefused(2)
    if peer and session_id:
        from agent_runtime.chats import require_peer_owner

        if session_id != anchor.principal.peer_session_id:
            raise ConversationOwnerError("foreign_session")
        require_peer_owner(session_record_row(session_db, session_id), peer)
    if not (session_id and is_canonical_session_persistence(session_db)):
        return turn
    owner = explicit_root_owner(
        session_db, session_id, instance_store=turn.instance_store,
        persona_instance_id=turn.persona_instance_id, persona_id=turn.normalized_persona,
    )
    if owner is None:
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.REJECTED,
            "error_kind": ChatErrorKind.FOREIGN_CHAT_SESSION,
            "error": f"explicit chat root is not owned by the target instance: {session_id}",
            "session_id": session_id,
            "persona_instance_id": turn.persona_instance_id or None,
            "next_expected": "use the server-minted root returned for this exact persona instance",
        }
        publish_pre_lease_refusal(turn, session_id, ChatErrorKind.FOREIGN_CHAT_SESSION)
        mission_chat_emit(args, data)
        raise TurnRefused(2)
    return replace(turn, persona_instance_id=owner)


def publish_pre_lease_refusal(turn: ResolvedTurn, session_id, error_kind) -> None:
    publish_persona_chat_send_refused_event(
        session_id=session_id,
        client_message_id=turn.client_message_id,
        persona_id=turn.normalized_persona,
        persona_instance_id=turn.persona_instance_id,
        error_kind=error_kind,
    )


def bind_turn_relay(args, turn: ResolvedTurn) -> ResolvedTurn:
    """``bind_turn``'s relay chain for the resolved instance; refused after its refusal."""
    turn_relay_chain, refusal = bind_turn(
        relay_chain_in=turn.relay_chain_in, turn_relay_chain=turn.turn_relay_chain,
        persona_instance_id=turn.persona_instance_id, normalized_persona=turn.normalized_persona,
    )
    if refusal is not None:
        mission_chat_emit(args, refusal)
        raise TurnRefused(2)
    return replace(turn, turn_relay_chain=turn_relay_chain)

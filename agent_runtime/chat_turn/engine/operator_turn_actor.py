"""The operator chat's actor (its gateway session): opened on a writer of its own, reused from the resident
registry with the rebuild reasons recorded, or adopted by a turn the engine runs on it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from agent_runtime.chat_turn.engine.operator_turn_agent import apply_chat_speed
from agent_runtime.chat_turn.engine.resident_chat_agent import _prepare_resident_persona_chat_agent

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn

__layer__ = "lanes"

__all__ = ["open_owned_session", "bind_turn_rules", "adopt_actor", "acquire_session"]


def open_owned_session(turn: OperatorTurn) -> Any:
    """A new actor that no resident registry keeps: the gateway session still outlives this turn, so
    its agent is built on a writer of its own (pinned to the turn writer's store generation) and
    releases it when it closes. A writer no request owner leased stays the caller's."""

    from agent_runtime.chats import current_chat_session_writer_owner

    writer = getattr(turn.runner, "_session_db", None)
    owner = current_chat_session_writer_owner()
    if writer is None or owner is None or not owner.owns(writer):
        return turn.open_session()
    pin = owner.resident_pin(writer)
    turn.resident_writer = pin.db
    try:
        agent = turn.open_session()
    except BaseException:
        pin.close()
        raise
    finally:
        turn.resident_writer = None
    # Upstream's own-writer contract: the agent's close() ends its row and releases this handle.
    agent._owns_session_db = True
    return agent


def bind_turn_rules(turn: OperatorTurn, agent: Any) -> None:
    """The chat's standing rule and speed on ``agent`` for this turn (the old engine's actor and a session
    authority's agent alike)."""

    from agent_runtime.chats import bind_standing_rule

    # MUTATION: drop this call and the warm-agent rule rows redden.
    bind_standing_rule(agent, turn.request.root_chat_session_id)
    apply_chat_speed(turn, agent)


def adopt_actor(turn: OperatorTurn, agent: Any) -> None:
    """The engine's turn runs on ``agent``, the chat's actor: refresh it for this turn. The effort, the
    speed and the chat's standing rule are per TURN, not per actor: every turn converses through here, on a
    newly built actor and on a reused (prewarmed or resident) one alike."""

    turn.agent = agent
    _prepare_resident_persona_chat_agent(agent, turn.turn_state)
    agent.reasoning_config = turn.reasoning_kwargs.get("reasoning_config")
    bind_turn_rules(turn, agent)
    # A turn the engine started for this chat (an inline delivery) acquired nothing: it found the actor.
    turn.timing.setdefault("resident_actor_reused", 1)


def acquire_session(turn: OperatorTurn) -> None:
    """The chat's actor, built (a new gateway session) or reused from the resident registry."""

    from agent_runtime.chats import resolved_runtime_revision

    request, timing = turn.request, turn.timing
    if request.persona_chat_runtime_registry is None:
        turn.agent = open_owned_session(turn)
        # This run BUILT its agent — there was no resident registry to
        # ask (the default: `persona_chat.hot_sessions_enabled` is off
        # unless the root config turns it on). That is a fact this branch
        # KNOWS, not an unknown, and writing it is what lets the turn record
        # carry `agent_init_cold=true` instead of dropping the qualifier
        # entirely. Absent-never-zero cuts both ways: a fact that was
        # established must not read as unestablished. Live proof
        # (2026-08-23): with hot sessions off, every turn record lacked
        # `agent_init_cold` while every one of those turns had paid full
        # cold construction.
        timing["resident_actor_reused"] = 0
        # Why nothing was reused: there was nothing to reuse from (RT-TURN-AGENT-INIT-COLD-ALWAYS-TRUE).
        timing["resident_registry_absent"] = 1
        return
    active_id = request.session_id or request.root_chat_session_id
    runtime_revision = resolved_runtime_revision(turn.runtime)
    # The factory is now genuinely lazy: the registry calls it only
    # on a miss or a rebuild. On reuse nothing is constructed at all,
    # so `agent_construct_ms` is ABSENT rather than reporting the
    # cost of work that was thrown away — `resident_actor_reused`
    # says why, so the absence is typed, never silent.
    from agent_runtime.chats import current_chat_session_writer_owner
    from agent_runtime.chats import OwnedResidentActor

    writer = getattr(turn.runner, "_session_db", None)
    owner = current_chat_session_writer_owner()
    def owned_factory():
        if writer is None:
            return turn.open_session()
        if owner is None:
            raise RuntimeError("resident constructor writer has no request owner")
        pin = owner.resident_pin(writer)
        turn.resident_writer = pin.db
        try:
            return OwnedResidentActor(turn.open_session(), pin)
        except BaseException:
            pin.close()
            raise
        finally:
            turn.resident_writer = None

    entry, reused, rebuild_reason, signature_diff = (
        request.persona_chat_runtime_registry.acquire(
            root_session_id=request.root_chat_session_id,
            active_session_id=active_id,
            signature=f"{request.persona_chat_runtime_signature or 'default'}:{runtime_revision}",
            revision=request.persona_chat_native_revision or "unknown",
            factory=owned_factory,
            writer_generation=writer,
            signature_components={
                **(request.persona_chat_runtime_signature_components or {}),
                "resolved_runtime": runtime_revision,
            },
            prewarm=bool(request.prewarm_only),
            # The tool contract's enabled list, so a ``tool_contract``
            # rebuild names the toolsets that entered or left it.
            toolsets=request.enabled_toolsets,
        )
    )
    turn.agent = entry.agent
    timing["resident_actor_reused"] = 1 if reused else 0
    if rebuild_reason:
        timing[f"resident_rebuild_{rebuild_reason}"] = 1
    # One flag per moved component, inside the `resident_rebuild_*`
    # vocabulary the turn record already admits
    # (`mission_chat_turns.safe_turn_profile_timing`: `*_ms`,
    # `resident_actor_reused`, `resident_rebuild_*`, every value an
    # int). A joined string would be free text and would be dropped
    # at that gate by construction — so the diff rides as flags,
    # which is also what makes it queryable across turns. NAMES
    # only: no digest and no value ever reaches the record.
    for component in signature_diff:
        timing[f"resident_rebuild_component_{component}"] = 1
    # h-chatperf: this rebuild threw away an actor the chat-open prewarm
    # built and no turn had used -- the prewarm's cost bought nothing. Inside
    # the admitted ``resident_rebuild_*`` vocabulary, so it reaches the record.
    take_discard = getattr(request.persona_chat_runtime_registry, "take_prewarm_discard", None)
    if callable(take_discard) and take_discard(request.root_chat_session_id) is not None:
        timing["resident_rebuild_prewarm_discarded"] = 1


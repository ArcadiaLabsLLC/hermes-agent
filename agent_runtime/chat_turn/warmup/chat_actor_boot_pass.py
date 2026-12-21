"""The boot pass: queue Home's agent's one chat for a chat-actor prewarm when the serve boots."""

from __future__ import annotations

import logging
import time

from agent_runtime.chat_turn.warmup.persona_chat_actor_prewarm import PRIORITY_BOOT, request_chat_actor_prewarm

__layer__ = "lanes"

logger = logging.getLogger(__name__)


# ── the boot pass ────────────────────────────────────────────────────────────

#: One INFO line per boot pass, emitted when the pass has been QUEUED (not when
#: the last item finishes — the worker owns that, one line each). ``candidates``
#: is what the roster offered, ``queued`` what the cap and the dedupe let
#: through; the difference is the cap doing its job, stated rather than inferred.
CHAT_ACTOR_PREWARM_PASS_RECEIPT = (
    "persona_chat_actor_prewarm pass candidates=%d queued=%d skipped=%d elapsed_ms=%d"
)


def prewarm_chat_actors_on_boot() -> dict[str, int]:
    """Queue ONE chat at boot: Home's agent's ready chat, else that agent's most recent chat.

    Owner ruling 2026-11-24 (lane w1124e-hotagents, Eternia row
    ``MC-FU-HOMES-READY-CHAT-IS-WARM-ONLY-WHERE-HERMES-KEEPS-CHAT-AGENTS-RESIDENT``):
    "at boot, ready ONLY Home's default agent; load on demand; no preloading beyond that".
    Every other chat warms when it is asked for (chat open, Home's ready-chat ensure, a
    model pick), never at boot. Home's agent is ``readiness_demand.home_agent_persona_id``,
    the one ordering readiness already uses; nothing here names an agent.

    Runs on ``serve``'s existing prewarm thread, AFTER the read-model build and the
    provider warmup (ordering doctrine: ``serve.py``). Gated on ``hot_sessions_enabled``
    and nothing else (see :class:`agent_runtime.runtime_config.runtime_config.PersonaChatConfig`).

    Returns the pass's counts (also emitted as :data:`CHAT_ACTOR_PREWARM_PASS_RECEIPT`);
    it never raises, because a warm that did not happen costs latency and never correctness.
    """

    started = time.monotonic()
    counts = {"candidates": 0, "queued": 0, "skipped": 0}
    try:
        from agent_runtime.chats import persona_chat_runtime_registry

        if persona_chat_runtime_registry() is None:
            return counts
        roots = _boot_candidates()
        counts["candidates"] = len(roots)
        for root in roots:
            if request_chat_actor_prewarm(root, priority=PRIORITY_BOOT) == "started":
                counts["queued"] += 1
            else:
                counts["skipped"] += 1
    except Exception:  # pragma: no cover - a boot must never die on a warmup
        logger.debug("chat-actor boot prewarm pass did not complete", exc_info=True)
        return counts
    logger.info(
        CHAT_ACTOR_PREWARM_PASS_RECEIPT,
        counts["candidates"],
        counts["queued"],
        counts["skipped"],
        int(max(0.0, time.monotonic() - started) * 1000),
    )
    return counts


def _home_agent_id() -> str | None:
    """Home's agent: ``readiness_demand.home_agent_persona_id`` over the runtime personas."""

    from agent_runtime.agents import is_runtime_persona
    from agent_runtime.chat_turn.warmup.readiness_demand import home_agent_persona_id
    from agent_runtime.agents import AgentStore

    return home_agent_persona_id([agent for agent in AgentStore().list_all() if is_runtime_persona(agent)])


def _boot_candidates() -> list[str]:
    """At most ONE root: Home's agent's ready chat, else its most recently active bound chat.

    The ready chat (``home_next_chat``) is the chat Home's next first message lands in, so
    it is the one worth a construction; an install whose Home has not minted one yet warms
    the agent's most recent chat instead (recency is ``updated_at``, the field every
    instance write stamps). No Home agent, or none of its instances bound to a chat, is no
    candidate: this module never mints a chat root.
    """

    try:
        home = _home_agent_id()
    except Exception:
        return []
    if not home:
        return []
    from agent_runtime.chats import ready_session_ids_for

    try:
        ready = ready_session_ids_for(home)
    except Exception:
        ready = []
    # MUTATION: drop this return and test_the_boot_pass_warms_homes_ready_chat_first reddens.
    if ready:
        return ready[:1]
    from agent_runtime.agents import PersonaInstanceStore

    try:
        instances = list(PersonaInstanceStore().list_all())
    except Exception:
        return []
    dated: list[tuple[str, str]] = []
    for instance in instances:
        # MUTATION: drop this filter and test_the_boot_pass_warms_only_homes_agent reddens.
        if str(getattr(instance, "persona_id", "") or "") != home:
            continue
        root = str(getattr(instance, "default_chat_session_id", None) or "").strip()
        if root:
            dated.append((str(getattr(instance, "updated_at", "") or "").strip(), root))
    # ISO-8601 stamps sort lexicographically; an undated row sorts last, never dropped.
    dated.sort(key=lambda row: row[0], reverse=True)
    return [dated[0][1]] if dated else []


__all__ = [
    "CHAT_ACTOR_PREWARM_PASS_RECEIPT",
    "prewarm_chat_actors_on_boot",
]

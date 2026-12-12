"""The turn's skill preload: consume the queued skills, load the required and queued ones, wrap them in their envelope.

Holds :class:`MissionChatSkillPreload` (what was asked for, what loaded, what is missing) and the one resolve
that builds it, ``_resolve_skill_preload``, with ``_required_preload_skills`` (the resolver call that offers
CP-5's shared root map only to a resolver that takes it). Consuming the queue is a real mutation and happens
once per turn, here, ahead of every other resolution of the turn's context.

Pinned semantics (do not "tidy" these)
--------------------------------------
* **An admitted MCP surface's operating manual loads ON DEMAND** (owner ruling
  L1.13, 2026-10-10). The manuals (``mcp_admission.MCP_OPERATING_SKILLS``) stay in
  the chat lane's skill index (``chat_lane_bundle.operating_skills``) and are read
  with ``skill_view`` when a turn needs them; a 9k-token manual preloaded into
  every chat stayed in history for the life of the chat.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.vocabulary import (
    render_skill_preload_envelope,
    skill_preload_delivery,
    skill_preload_revision,
)

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = ["MissionChatSkillPreload", "_resolve_skill_preload"]


@dataclass(frozen=True, slots=True)
class MissionChatSkillPreload:
    """The turn's skill preload: what was asked for, what loaded, what is missing.

    ``prompt`` is already wrapped in its structural ``<skill_preload>`` envelope,
    because that envelope is what makes the persisted native row
    projection-safe — wrapping at the ONE producer means no downstream caller can
    forget. ``delivery`` is ``snapshot`` only when no matching snapshot survives
    in the effective native lineage (cold resume / post-compression re-anchor);
    otherwise a compact ``unchanged`` stub re-asserts the active skills.
    """

    prompt: str
    queued: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    loaded: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    revision: str = ""
    delivery: str = ""


def _required_preload_skills(
    resolvers: MissionChatTurnResolvers,
    skills: Sequence[Any],
    root_registries: dict[str, Any] | None,
) -> list[str]:
    """Call the preload resolver, passing CP-5's shared map only if it takes one.

    ``MissionChatTurnResolvers`` is an injection seam and its fakes are written
    across a dozen test modules against the old one-positional-argument shape.
    Widening the contract by force would red every one of them for a reason that
    has nothing to do with what they assert, so the keyword is offered and a
    resolver that does not accept it is called exactly as before. The production
    default accepts it, which is the path that matters for the walk count.
    """

    fn = resolvers.required_preload_skills
    if root_registries is None:
        return list(fn(skills))
    try:
        return list(fn(skills, root_registries=root_registries))
    except TypeError:
        return list(fn(skills))


def _resolve_skill_preload(
    *,
    persona: Any,
    session_id: str,
    native_history: Iterable[dict[str, Any]] | None,
    resolvers: MissionChatTurnResolvers,
    root_registries: dict[str, Any] | None = None,
    requested_skills: Sequence[str] = (),
) -> MissionChatSkillPreload:
    """Consume the queued skills, load the preload, wrap it in its envelope.

    Consuming the queue is a real mutation and happens exactly once per turn, in
    this one place, ahead of every other resolution — a second consume would
    silently swallow an operator's queued skill.

    ``required`` is the persona's own grants whose frontmatter declares
    ``load_policy: required_preload`` for this surface. An admitted MCP surface's
    operating manual is NOT here: it loads on demand through ``skill_view``
    (owner ruling L1.13, 2026-10-10); the skill index still lists it.
    """

    from agent_runtime.chat_verbs.queue_skill import require_loadable_turn_skills

    # Validate before consuming anything. This selection belongs to the durable
    # message, so another client or a queued follow-up cannot consume it.
    selected = require_loadable_turn_skills(requested_skills)
    queued = list(
        resolvers.consume_queued_skills(
            persona_id=str(getattr(persona, "id", "") or ""), session_id=session_id
        )
        or []
    )
    queued = list(dict.fromkeys([*queued, *selected]))
    required = list(
        dict.fromkeys(
            _required_preload_skills(resolvers, getattr(persona, "skills", []) or [], root_registries)
        )
    )
    to_preload = list(dict.fromkeys([*required, *queued]))

    prompt = ""
    loaded: list[str] = []
    missing: list[str] = []
    if to_preload:
        try:
            # h-chatperf: the loader resolves through upstream's ``skill_view``,
            # which takes no registry map; the scope hands it the turn's, so the
            # roots the policy just validated are not walked a second time.
            from agent_runtime.skills import skill_pointer_scope, skill_pointers, skill_root_registry_scope

            # A pointed name loads from the folder its pointer names (``skill_view`` resolves through the scope).
            with skill_root_registry_scope(root_registries), skill_pointer_scope(
                    skill_pointers(getattr(persona, "skills", None))):
                prompt, loaded, missing = resolvers.build_preloaded_skills_prompt(
                    to_preload,
                    task_id=session_id,
                    required_skill_names=set(required) if required else None,
                )
        except Exception:
            # A preload fault degrades the turn's skills; it never fails the
            # turn. The missing list is what the observability row reports.
            logger.debug("skill preload failed for this turn", exc_info=True)
            prompt, loaded, missing = "", [], list(to_preload)

    revision = skill_preload_revision(prompt)
    delivery = skill_preload_delivery(native_history, revision)
    return MissionChatSkillPreload(
        prompt=render_skill_preload_envelope(
            skill_names=loaded,
            skill_preload_content=prompt,
            revision=revision,
            delivery=delivery,
        ),
        queued=tuple(queued),
        required=tuple(required),
        loaded=tuple(loaded),
        missing=tuple(missing),
        revision=revision,
        delivery=delivery,
    )

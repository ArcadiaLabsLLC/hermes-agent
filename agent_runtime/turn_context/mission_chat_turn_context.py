"""What one chat turn's agent is told, assembled in one place: the skills to preload, the workspace's instructions, the
turn's folder, the capability account, the situational HUD with its snapshot/unchanged delivery, and the volatile tail.

:func:`build_mission_chat_turn_context` resolves each fact once and returns one frozen :class:`MissionChatTurnContext`;
the session owner's turn asks for it (``authority_given``). Its parts live beside it, one job each: the skill preload
(``mission_chat_skill_preload``), the workspace facts (``mission_chat_workspace_context``) and the volatile tail
(``mission_chat_tail_roster``). Every side effect and store read is a named field of
:class:`MissionChatTurnResolvers`, whose default is the canonical authority; a test passes fakes and drives the whole
builder without a runtime root. The chat lane's visibility is resolved once per turn (``chat_lane_bundle``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable

from agent_runtime.turn_context.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.turn_context.mission_chat_skill_preload import _resolve_skill_preload
from agent_runtime.turn_context.mission_chat_tail_roster import _compose_volatile_tail
from agent_runtime.turn_context.mission_chat_workspace_context import _turn_workspace, workspace_content
from agent_runtime.turn_context.hud.hud import render_situational_hud_block
from agent_runtime.turn_context.hud.fields import situational_hud_revision
from agent_runtime.turn_context.hud.capability import with_tool_surface
from agent_runtime.vocabulary import render_runtime_context_envelope, runtime_context_delivery
from agent_runtime.chat_turn import resolve_turn_wall_budget

__layer__ = "lanes"

logger = logging.getLogger(__name__)


# ── the assembled context ────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class MissionChatTurnContext:
    """Everything the turn needs to know, resolved exactly once.

    The runtime-context envelope is deliberately NOT a field: it needs the
    ``context_id`` minted by the observability row, which is built FROM this
    object. :meth:`runtime_context_envelope` closes that loop without inviting a
    second HUD/tail resolution.
    """

    situational_hud: dict[str, Any]
    situational_hud_revision: str
    situational_hud_delivery: str
    skill_preload_prompt: str
    volatile_tail: str
    #: The assigned slots' context (``persona_slots.SlotContext``), or None when the
    #: instance has no assignment.
    slot_context: Any = None
    #: The workspace's category context (``persona_slots.CategoryContext``), with or without an
    #: assignment; its sections follow the slots' in the system message.
    category_context: Any = None
    #: The turn's resolved workdir (``mission_chat_workdir.MissionChatWorkdir``): the ONE
    #: resolve. None only on a hand-built context.
    workdir: Any = None

    # — convenience projections the CLI body used to hold as locals —

    @property
    def workspace_agents_content(self) -> str | None:
        """Under an assignment, every assigned slot's sections, each headed by its slot name; then the categories'."""

        return workspace_content(self.slot_context, self.category_context)

    @property
    def slot_bindings(self) -> tuple[Any, ...]:
        """The assigned slots bound here: the env scope the turn's commands run under (H5c)."""

        return () if self.slot_context is None else self.slot_context.bindings

    def situational_hud_body(self) -> str:
        """The hashed HUD body for this turn (stable fields only)."""

        return render_situational_hud_block(self.situational_hud)

    def runtime_context_envelope(self, *, context_id: str) -> str:
        """The per-turn envelope: hashed body + always-emitted volatile tail."""

        return render_runtime_context_envelope(
            context_id=str(context_id),
            revision=self.situational_hud_revision,
            delivery=self.situational_hud_delivery,
            situational_hud_content=self.situational_hud_body(),
            volatile_content=self.volatile_tail,
        )


# ── the builder ──────────────────────────────────────────────────────────────


def build_mission_chat_turn_context(
    *,
    persona: Any,
    instance: Any,
    session_id: str,
    native_history: Iterable[dict[str, Any]] | None,
    max_seconds: Any,
    resolvers: MissionChatTurnResolvers,
    run_workdir: str | None = None,
) -> MissionChatTurnContext:
    """Resolve one chat turn's whole context. The order is load-bearing: the wall budget and the capability account
    before the HUD that carries them, the skill preload before the envelope whose delivery its revision decides."""

    # Materialised once: TWO delivery decisions scan the lineage (the skill preload's and the HUD's), and a one-shot
    # iterable would leave the second scan an empty history, which re-snapshots every turn.
    history = list(native_history or ())
    skills = _resolve_skill_preload(
        persona=persona, session_id=session_id, native_history=history, resolvers=resolvers)
    slot_context, workdir, category_context = _turn_workspace(
        resolvers, persona, instance, run_workdir, chat_session_id=session_id)
    # MUTATION: drop this branch (always resolve a budget) and
    # test_mission_chat_turn_context's "no wall clock" row reddens.
    wall_budget = None if max_seconds is None else resolve_turn_wall_budget(max_seconds=max_seconds)
    capability = _turn_capability(resolvers, persona, session_id=session_id)
    situational_hud = (
        resolvers.situational_hud(
            instance,
            turn_budget=wall_budget.hud_block() if wall_budget is not None else {},
            capability=capability,
        )
        or {}
    )
    revision = situational_hud_revision(situational_hud)
    return MissionChatTurnContext(
        situational_hud=situational_hud,
        situational_hud_revision=revision,
        situational_hud_delivery=runtime_context_delivery(history, revision),
        skill_preload_prompt=skills,
        volatile_tail=_compose_volatile_tail(
            persona=persona, session_id=session_id, wall_budget=wall_budget, capability=capability, resolvers=resolvers),
        slot_context=slot_context,
        category_context=category_context,
        workdir=workdir,
    )


def _turn_capability(resolvers: MissionChatTurnResolvers, persona: Any, *, session_id: str) -> dict[str, Any]:
    """This lane's capability account joined with the tool surface the chat's kept agent settled on.

    The account is memoized with the bundle and never computes a preview surface, so the deferred / unavailable split
    is the settled receipt of the agent this turn reuses. No receipt yet: no deferred line, never a failed turn.
    """

    capability = resolvers.capability_block(persona, session_id=session_id) or {}
    try:
        capability = with_tool_surface(capability, resolvers.settled_tool_surface())
    except Exception:  # pragma: no cover - a context line must never fail a turn
        logger.debug("settled tool surface unavailable for this turn", exc_info=True)
    return capability


__all__ = [
    "MissionChatTurnContext",
    "build_mission_chat_turn_context",
]

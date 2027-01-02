"""What one chat turn's agent is told, assembled in one place: the skills to preload, the workspace's instructions, the
turn's folder, the capability account, the situational HUD with its snapshot/unchanged delivery, and the volatile tail.

:func:`build_mission_chat_turn_context` resolves each fact once and returns one frozen :class:`MissionChatTurnContext`;
the session owner's turn asks for it (``authority_given``). Its parts live beside it, one job each: the pieces of the
turn's note (``turn_pieces``) and the workspace facts (``mission_chat_workspace_context``). Every side effect and store read is a named field of
:class:`MissionChatTurnResolvers`, whose default is the canonical authority; a test passes fakes and drives the whole
builder without a runtime root. The chat lane's visibility is resolved once per turn (``chat_lane_bundle``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from agent_runtime.turn_context.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.turn_context.mission_chat_workspace_context import _turn_workspace, workspace_content
from agent_runtime.turn_context.turn_pieces import PIECES, TurnFacts, TurnTalk, unread_line, written
from agent_runtime.turn_context.hud.hud import render_situational_hud_block
from agent_runtime.turn_context.hud.fields import situational_hud_revision
from agent_runtime.turn_context.hud.capability import with_tool_surface
from agent_runtime.vocabulary import render_runtime_context_envelope, runtime_context_delivery
from agent_runtime.chat_turn import resolve_turn_wall_budget

__layer__ = "lanes"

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
    volatile_tail: str
    #: The situation's hashed body (stable fields only).
    situation: str = ""
    #: The blocks that stand before the situation, by their piece's name, in order.
    own_blocks: dict[str, str] = field(default_factory=dict)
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

    @property
    def skill_preload_prompt(self) -> str:
        return self.own_blocks.get("skills", "")

    def situational_hud_body(self) -> str:
        return self.situation

    def note(self, *, context_id: str) -> str:
        """The turn's whole note: the blocks of their own, then the situation with this turn's lines."""

        return "\n\n".join([*self.own_blocks.values(), self.runtime_context_envelope(context_id=context_id)])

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
    talk: TurnTalk = TurnTalk(),
    record: Mapping[str, Any] | None = None,
) -> MissionChatTurnContext:
    """Resolve one chat turn's whole context. The order is load-bearing: the wall budget and the capability account
    before the HUD that carries them. What the note is made of, piece by piece: ``turn_pieces.PIECES``."""

    facts = TurnFacts(
        persona=persona, instance=instance, session_id=session_id, resolvers=resolvers, talk=talk, record=record,
        # Materialised once: every block's delivery scans the lineage, and a one-shot iterable would leave the second
        # scan an empty history, which re-snapshots every turn.
        history=list(native_history or ()))
    own_blocks = written(facts, (piece for piece in PIECES if piece.tag))
    slot_context, workdir, category_context = _turn_workspace(
        resolvers, persona, instance, run_workdir, chat_session_id=session_id)
    # MUTATION: drop this branch (always resolve a budget) and
    # test_mission_chat_turn_context's "no wall clock" row reddens.
    facts.wall_budget = None if max_seconds is None else resolve_turn_wall_budget(max_seconds=max_seconds)
    facts.capability = _turn_capability(facts)
    hud, revision, body = facts.read("situation", lambda: _situation(facts), ({}, "hud_unavailable", ""))
    lines = [*written(facts, (piece for piece in PIECES if not piece.tag)).values(),
             unread_line([*facts.unread, *hud.get("unread", ())])]
    return MissionChatTurnContext(
        situational_hud=hud,
        situational_hud_revision=revision,
        situational_hud_delivery=runtime_context_delivery(facts.history, revision),
        situation=body,
        own_blocks=own_blocks,
        volatile_tail="\n".join(filter(None, lines)),
        slot_context=slot_context,
        category_context=category_context,
        workdir=workdir,
    )


def _situation(facts: TurnFacts) -> tuple[dict[str, Any], str, str]:
    """``(the HUD, its revision, its hashed body)``."""

    budget = facts.wall_budget
    hud = facts.resolvers.situational_hud(
        facts.instance, turn_budget=budget.hud_block() if budget is not None else {}, capability=facts.capability) or {}
    return hud, situational_hud_revision(hud), render_situational_hud_block(hud)


def _turn_capability(facts: TurnFacts) -> dict[str, Any]:
    """This lane's capability account joined with the tool surface the chat's kept agent settled on.

    The account is memoized with the bundle and never computes a preview surface, so the deferred / unavailable split
    is the settled receipt of the agent this turn reuses. No receipt yet: no deferred line, never a failed turn.
    """

    resolvers = facts.resolvers
    capability = facts.read(
        "tool limits", lambda: resolvers.capability_block(facts.persona, session_id=facts.session_id)) or {}
    return facts.read(
        "deferred tools", lambda: with_tool_surface(capability, resolvers.settled_tool_surface()), capability)


__all__ = [
    "MissionChatTurnContext",
    "build_mission_chat_turn_context",
]

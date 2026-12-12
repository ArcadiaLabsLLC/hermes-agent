"""Everything one mission-chat turn must KNOW, assembled in one testable place.

Why this module exists
----------------------
A mission-chat turn carries far more than the operator's sentence. Before the
model is called the harness must resolve, in order: this turn's wall budget, the
skills to preload (and their delivery envelope), the workspace ``AGENTS.md``, the
resident-actor runtime signature, this lane's capability account, the situational
HUD and its snapshot/unchanged delivery, and the volatile tail the agent reads
every single turn.

All of that lived inside ``_cmd_mission_chat_message`` in
``hermes_cli/harness_parts/persona_commands.py`` — a command part that was
``exec``-loaded into ``harness.py``'s globals until lane H1 (lane H3 split it
into ``harness_parts/persona/``). That had a specific, expensive consequence: the assembly
was not reachable by a unit test. Everything guarding it had to be an AST
source-shape assertion ("this function calls ``render_capability_block`` and
puts the result in a list named ``volatile_lines``"), which pins the SHAPE of the
code and says nothing about the BYTES the agent receives. A refactor that kept
the shape and broke the output would pass; a refactor that changed the shape and
kept the output would fail. Both are the wrong answer.

This module is the extraction. :func:`build_mission_chat_turn_context` performs
the whole per-turn assembly and returns one frozen
:class:`MissionChatTurnContext`; the CLI body keeps only composition — gather
inputs, call the builder, feed the result to the runtime, send. The assembly is
now unit-testable end to end, and the AST guards that duplicated it are replaced
by tests that assert the composed OUTPUT.

Pinned semantics (do not "tidy" these)
--------------------------------------
* **One resolve, one object.** The wall budget the agent is told about is the
  same object the runner's clamp enforces; the capability account recorded for
  the operator is the same object rendered for the agent. Resolving either twice
  is how the two views drift.
* **The chat lane's visibility is resolved ONCE per turn**
  (``chat_lane_bundle``). Four of the resolvers below — the capability account,
  the admission line, the admitted operating manuals, the tool contract and the
  permission state — used to walk ``permission_options_for_chat`` →
  ``effective_toolsets``/``all_registered_toolsets`` → the registry's
  ``check_fn`` sweep INDEPENDENTLY, and ``mission_chat_reply`` then walked it a
  fourth time for the request it assembles. Live receipt for the cost:
  ``registry_probe_rounds=27`` inside one 1,313 ms context build. They now read
  one bundle, memoized on the lane's own identity; the AUTHORITIES are
  unchanged and are exactly the functions the bundle calls. See
  :mod:`agent_runtime.chat_tools.chat_lane_bundle` for the key and its staleness surface. That
  receipt is HISTORICAL since 2026-09-02: ``all_registered_toolsets`` stopped
  asking for an availability verdict it discarded, so this walk resolves no
  probe at all; the once-per-turn resolution stands on the composition it saves.

Its parts live beside it, one job each: the skill preload (``mission_chat_skill_preload``), the workspace
facts (``mission_chat_workspace_context``), the resident actor's reuse key (``mission_chat_actor_reuse_key``)
and the volatile tail's roster (``mission_chat_tail_roster``); this module holds the frozen
:class:`MissionChatTurnContext`, the builder that resolves it in order, and the capability account it joins.

Impurity is confined to :class:`MissionChatTurnResolvers`
---------------------------------------------------------
The assembly genuinely has side effects and store reads (consuming the queued
skill list, reading the skill catalog, loading a file, reading persona/permission
state). Rather than scatter them, every one is a named field on a resolvers value
object whose default binds the canonical authority. Production passes nothing and
gets the canonical wiring; a unit test passes fakes and drives the whole builder
without a runtime root. There is no second authority — the defaults ARE the
authorities the turn itself uses.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.chat_turn.engine.mission_chat_actor_reuse_key import (
    mission_chat_runtime_signature_components,
    mission_chat_runtime_signature_digests,
    mission_chat_runtime_signature_from_components,
)
from agent_runtime.chat_turn.engine.mission_chat_skill_preload import MissionChatSkillPreload, _resolve_skill_preload
from agent_runtime.chat_turn.engine.mission_chat_tail_roster import _compose_volatile_tail
from agent_runtime.chat_turn.engine.mission_chat_workspace_context import (
    _turn_workspace,
    _workspace_agents_path,
    workspace_content,
)
from agent_runtime.console import (
    render_situational_hud_block,
    situational_hud_revision,
    with_tool_surface,
)
from agent_runtime.vocabulary import render_runtime_context_envelope, runtime_context_delivery
from agent_runtime.chat_turn.engine.turn_budget import TurnWallBudget, resolve_turn_wall_budget
from agent_runtime.chat_turn.engine.volatile_tail import VolatileTail
from agent_runtime.workspaces import LaneWorkspace

__layer__ = "lanes"

logger = logging.getLogger(__name__)


#: chat-turn-prep Stage 6 item 2: the sub-spans this builder measures, in the
#: order it performs them. ``context_built`` is ONE number on the phase block —
#: 468–1,813 ms live, 136–1,171 ms in the §0.3 sandbox — and the profile said
#: 984 of a cold 1,171 was the skill-root walk behind ``_resolve_skill_preload``
#: and ~90 was the HUD's roster of 11. Neither is readable from the mark.
#:
#: The keys are the handler's, not this module's: it folds them into the turn's
#: ``profile_timing`` beside ``session_db_open_ms``, where the store's
#: ``safe_turn_profile_timing`` bounds them. They are INSTRUMENTS — nothing
#: downstream may branch on one.
CONTEXT_TIMING_KEYS: tuple[str, ...] = (
    "context_skill_preload_ms",
    "context_hud_ms",
    "context_signature_ms",
)


def _elapsed_ms(started: float) -> int:
    """Whole milliseconds since ``started``, clamped at zero.

    ``time.monotonic`` by construction (never a wall clock): these spans are
    subtracted from each other and compared against the turn's own monotonic
    marks, and an NTP step inside a turn must not be able to produce a negative
    "duration" on a durable record.
    """

    return max(0, int((time.monotonic() - float(started)) * 1000))


# ── the assembled context ────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class MissionChatTurnContext:
    """Everything the turn needs to know, resolved exactly once.

    The runtime-context envelope is deliberately NOT a field: it needs the
    ``context_id`` minted by the observability row, which is built FROM this
    object. :meth:`runtime_context_envelope` closes that loop without inviting a
    second HUD/tail resolution.
    """

    #: ``None`` — the turn runs with no wall clock (an attended turn that stated no budget).
    wall_budget: TurnWallBudget | None
    capability: dict[str, Any]
    situational_hud: dict[str, Any]
    situational_hud_revision: str
    situational_hud_delivery: str
    skills: MissionChatSkillPreload
    workspace_agents: Any
    workspace_agents_receipt: dict[str, Any] | None
    runtime_signature: str
    volatile_tail: VolatileTail
    #: One digest per :func:`mission_chat_runtime_signature` component, in the
    #: same composition the composite above was folded from. Carried so a
    #: rebuild can NAME the input that moved instead of only reporting that the
    #: composite did — see :func:`mission_chat_runtime_signature_digests`.
    #: Defaulted so a caller that only wants the composite (and every test that
    #: constructs this object by hand) is unchanged.
    runtime_signature_digests: dict[str, str] = field(default_factory=dict)
    #: chat-turn-prep Stage 6 item 2 — :data:`CONTEXT_TIMING_KEYS` → elapsed ms,
    #: for the sub-spans this build actually performed. An INSTRUMENT the
    #: handler folds onto ``profile_timing``: no consumer may branch on it, and
    #: an empty mapping is what a hand-constructed context (or one built through
    #: a resolver set that skipped a step) honestly reports.
    timings: dict[str, int] = field(default_factory=dict)
    #: The assigned slots' context (``persona_slots.SlotContext``), or None when the
    #: instance has no assignment and the one-release ``--agents-file`` alias applies.
    slot_context: Any = None
    #: The workspace's category context (``persona_slots.CategoryContext``), with or without an
    #: assignment; its sections follow the slot (or alias) content in the system message.
    category_context: Any = None
    #: The workspace this turn is in, as Hermes resolved it from the lane's own
    #: pointer (else the active workspace). The context record is stamped from
    #: THIS, never from what a client sent: a client can only say which
    #: workspace it was showing, which is not where the turn ran.
    lane_workspace: LaneWorkspace = field(default_factory=LaneWorkspace)
    #: The turn's resolved workdir (``mission_chat_workdir.MissionChatWorkdir``): the ONE
    #: resolve, handed to ``mission_chat_reply(workdir=)``. None only on a hand-built context.
    workdir: Any = None

    # — convenience projections the CLI body used to hold as locals —

    @property
    def skill_preload_prompt(self) -> str:
        return self.skills.prompt

    @property
    def workspace_agents_content(self) -> str | None:
        """Under an assignment, every assigned slot's sections, each headed by its slot name; then the categories'."""

        return workspace_content(self.slot_context, self.workspace_agents, self.category_context)

    @property
    def slot_bindings(self) -> tuple[Any, ...]:
        """The assigned slots bound here: the env scope the turn's commands run under (H5c)."""

        return () if self.slot_context is None else self.slot_context.bindings

    @property
    def primary_slot_path(self) -> str | None:
        """Workdir rung 2 under an assignment: the PRIMARY slot's bound path (OWNER full-stack)."""

        return None if self.slot_context is None else self.slot_context.primary_path

    @property
    def workspace_agents_path(self) -> str | None:
        """The loaded ``AGENTS.md``'s own path — the workspace POINTER (G6).

        Only a file that actually LOADED points at a real workspace root: an
        invalid / missing / oversized selection must not ground the turn
        somewhere it never read.
        """

        return _workspace_agents_path(self.slot_context, self.workspace_agents)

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
            volatile_content=self.volatile_tail.content,
        )


# ── the builder ──────────────────────────────────────────────────────────────


def build_mission_chat_turn_context(
    *,
    persona: Any,
    instance: Any,
    config: Any,
    session_id: str,
    native_history: Iterable[dict[str, Any]] | None,
    model_selection: dict[str, Any],
    session_model_config: dict[str, Any] | None = None,
    max_seconds: Any,
    relay_deadline_epoch: float | None,
    relay_chain: Iterable[str] = (),
    min_relay_seconds: float,
    agents_file: Any = None,
    surface_prompt: str = "",
    resolvers: MissionChatTurnResolvers,
    root_registries: dict[str, Any] | None = None,
    run_workdir: str | None = None,
    requested_skills: Sequence[str] = (),
) -> MissionChatTurnContext:
    """Resolve one mission-chat turn's whole context. Order is load-bearing.

    The wall budget is resolved BEFORE the HUD because the HUD carries its
    projection; the capability account is resolved before the HUD for the same
    reason; the skill preload is resolved before the envelope because the
    envelope's delivery is chosen against the CONTENT's revision. Each fact is
    resolved once and only once — a second resolve is how the operator's
    recorded view and the agent's rendered view start describing different
    turns.
    """

    # Materialised once: TWO delivery decisions scan the lineage (the skill
    # preload's and the HUD's), and a one-shot iterable would leave the second
    # scan looking at an empty history — which reads as "no matching snapshot
    # survives" and silently re-snapshots every turn.
    history = list(native_history or ())

    #: Stage 6 item 2's accumulator. Filled as each sub-span closes, so a build
    #: that raises part-way carries nothing rather than a half-attributed span.
    timings: dict[str, int] = {}

    _started = time.monotonic()
    skills = _resolve_skill_preload(
        persona=persona,
        session_id=session_id,
        native_history=history,
        resolvers=resolvers,
        root_registries=root_registries,
        requested_skills=requested_skills,
    )
    timings["context_skill_preload_ms"] = _elapsed_ms(_started)

    slot_context, workspace_agents, workspace_agents_receipt, workdir, category_context = _turn_workspace(
        resolvers, persona, instance, agents_file, run_workdir, chat_session_id=session_id)

    # Composed ONCE and folded two ways (``_turn_signature``).
    _started = time.monotonic()
    runtime_signature, runtime_signature_digests = _turn_signature(
        persona=persona,
        instance=instance,
        config=config,
        session_id=session_id,
        session_model_config=session_model_config or {},
        model_selection=model_selection,
        workspace_agents_receipt=workspace_agents_receipt,
        surface_prompt=surface_prompt,
        resolvers=resolvers,
    )
    # The composition AND both folds, as one span: they read the same components
    # dict and splitting them would bill a hash separately from the resolve that
    # produced its input. The tool contract and permission state inside the
    # components come through the chat-lane bundle, so on a turn that rebuilt
    # the bundle this span is where that rebuild is paid.
    timings["context_signature_ms"] = _elapsed_ms(_started)

    # Wall budget for this turn, resolved ONCE (single authority: the same object
    # arms the runner's checkpoint clamp and renders the agent's budget line). A
    # relayed hop inherits the chain deadline, so the TARGET's HUD shows the
    # SHARED remaining budget — that is how a supervisor learns what window a
    # dispatch actually has instead of briefing 50 minutes of work into a
    # 9-minute hop (live incident 2026-07-26).
    #
    # ``max_seconds=None`` with no inherited chain deadline is a turn with NO wall
    # clock (RT-CHAT-TURN-FOUR-MINUTE-CLOCK, owner 2026-11-12: an attended turn that
    # states no budget — the caller decides that through
    # ``config.resolve_mission_chat_turn_seconds``): no budget object, so no budget
    # line, no HUD block, no checkpoint and no hard wall.
    # MUTATION: drop this branch (always resolve a budget) and
    # test_mission_chat_turn_context's "no wall clock" row reddens.
    wall_budget: TurnWallBudget | None = None
    if max_seconds is not None or relay_deadline_epoch is not None:
        wall_budget = resolve_turn_wall_budget(
            max_seconds=max_seconds,
            relay_deadline_epoch=relay_deadline_epoch,
            relay_chain=relay_chain,
            min_relay_seconds=min_relay_seconds,
        )

    # This lane's capability account, resolved ONCE (G5): the typed chat-lane
    # drops plus the terminal envelope's grant/refusal posture for this role. It
    # rides the HUD dict for operator parity (the CONTEXT peek shows exactly what
    # the agent was told) AND the volatile tail for the agent — never the hashed
    # body.
    capability = _turn_capability(resolvers, persona, session_id=session_id, runtime_signature=runtime_signature)

    _started = time.monotonic()
    situational_hud = (
        resolvers.situational_hud(
            instance,
            turn_budget=wall_budget.hud_block() if wall_budget is not None else {},
            capability=capability,
        )
        or {}
    )
    timings["context_hud_ms"] = _elapsed_ms(_started)
    revision = situational_hud_revision(situational_hud)
    delivery = runtime_context_delivery(history, revision)

    volatile_tail = _compose_volatile_tail(
        persona=persona,
        session_id=session_id,
        wall_budget=wall_budget,
        capability=capability,
        resolvers=resolvers,
    )

    return MissionChatTurnContext(
        wall_budget=wall_budget,
        capability=capability,
        situational_hud=situational_hud,
        situational_hud_revision=revision,
        situational_hud_delivery=delivery,
        skills=skills,
        workspace_agents=workspace_agents,
        workspace_agents_receipt=workspace_agents_receipt,
        runtime_signature=runtime_signature,
        volatile_tail=volatile_tail,
        runtime_signature_digests=runtime_signature_digests,
        timings=timings,
        slot_context=slot_context,
        category_context=category_context,
        lane_workspace=resolvers.lane_workspace(instance) or LaneWorkspace(),
        workdir=workdir,
    )


def _turn_signature(**components_kwargs: Any) -> tuple[Any, Any]:
    """``(runtime signature, per-component digests)``, both folded from ONE composition.

    Composed once, then folded two ways: the composite is the reuse key the registry
    compares, the per-component digests are what let a mismatch name the input that
    moved. Deriving them from the same components dict is what keeps the diff honest.
    """

    components = mission_chat_runtime_signature_components(**components_kwargs)
    return (
        mission_chat_runtime_signature_from_components(components),
        mission_chat_runtime_signature_digests(components),
    )


def _turn_capability(
    resolvers: MissionChatTurnResolvers, persona: Any, *, session_id: str, runtime_signature: Any
) -> dict[str, Any]:
    """This lane's capability account joined with the settled tool surface of the reused actor.

    The deferred / unavailable split is the SETTLED receipt of the actor this turn reuses
    (after MCP admission and the constructor's extras), joined here per turn — the account
    is memoized with the bundle and never computes a preview surface. No receipt yet
    ⇒ no deferred line; never a failed turn.
    """

    capability = resolvers.capability_block(persona, session_id=session_id) or {}
    try:
        capability = with_tool_surface(
            capability, resolvers.settled_tool_surface(session_id, signature=runtime_signature)
        )
    except Exception:  # pragma: no cover - a context line must never fail a turn
        logger.debug("settled tool surface unavailable for this turn", exc_info=True)
    return capability


__all__ = [
    "CONTEXT_TIMING_KEYS",
    "MissionChatTurnContext",
    "build_mission_chat_turn_context",
]

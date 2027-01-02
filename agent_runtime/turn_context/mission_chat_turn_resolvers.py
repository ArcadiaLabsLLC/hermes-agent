"""The impure seams one mission-chat turn's context is assembled through, each bound to its ONE authority.

Moved out of ``mission_chat_turn_context`` (``FH-SIZE-CEILING-TWO-FILES-OVER-800``): that module assembles
the context and is pure given a :class:`MissionChatTurnResolvers`; this one is the only impure surface —
the default of every seam is the same function the turn itself would have called inline, imported on use.
Tests override fields to drive ``build_mission_chat_turn_context`` without a runtime root. The one
seam owned by a higher feature (the context-file loader) has no default: the composer hands it in.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

__layer__ = "lanes"
__all__ = ["PRELOAD_SURFACE", "MissionChatTurnResolvers"]

#: Surface name the required-skill preload policy keys on.
PRELOAD_SURFACE = "mission_chat"


def _default_required_preload_skills(skills: Sequence[Any]) -> list[str]:
    from agent_runtime.skills import required_preload_skill_ids

    return list(
        required_preload_skill_ids(
            list(skills or []),
            surface=PRELOAD_SURFACE,
            root_node_mode=False,
        )
    )


def _default_build_preloaded_skills_prompt(
    names: Sequence[str], *, task_id: str, required_skill_names: set[str] | None
) -> tuple[str, list[str], list[str]]:
    """The loader's answer, with only the skills that failed as missing: it also counts those a person switched off, and
    every one where skills are off as a whole."""

    from agent.skill_commands import build_preloaded_skills_prompt
    from agent.skill_utils import get_disabled_skill_names
    from agent.safe_worker_policy import safe_worker_enabled
    from tools.context import host_feature_enabled

    prompt, loaded, missing = build_preloaded_skills_prompt(list(names), task_id=task_id)
    prompt = str(prompt or "")
    loaded = list(loaded or [])
    required = [name for name in loaded if name in (required_skill_names or ())]
    if prompt and required:
        # Upstream's per-skill preload note already marks each skill active for the
        # session; the "required on this surface" emphasis is one fork line on top of
        # it (lane DOORS-A 2026-09-24 — it used to be a parameter threaded into
        # upstream's ``build_preloaded_skills_prompt``).
        quoted = ", ".join(f'"{name}"' for name in required)
        prompt = (f"[IMPORTANT: Runtime policy requires the {quoted} skill"
                  f"{'s' if len(required) > 1 else ''} on this surface. Their instructions "
                  "are active for this turn.]\n\n" + prompt)
    # MUTATION: name every one and test_a_skill_switched_off_is_not_missing is told of it.
    off = set(names) if safe_worker_enabled() or not host_feature_enabled("skills") else get_disabled_skill_names()
    # A name that stands for two skills comes back as a sentence about it.
    failed = [name for name in names if name not in off and any(
        said == name or f" {name}: " in said for said in missing or ())]
    return prompt, loaded, failed


def _default_mission_chat_workdir(
    persona: Any, *, primary_slot_path: str | None, chat_folder_path: str | None = None,
) -> Any:
    from agent_runtime.chat_turn import mission_chat_workdir_for_persona

    return mission_chat_workdir_for_persona(
        persona, primary_slot_path=primary_slot_path, chat_folder_path=chat_folder_path,
    )


def _default_capability_block(persona: Any, *, session_id: str | None) -> dict[str, Any]:
    # Through the bundle, which resolves ``capability_block_for_persona``.
    from agent_runtime.chat_tools import resolve_chat_lane_bundle as chat_lane_bundle

    return chat_lane_bundle(persona, session_id=session_id).capability()


def _default_settled_tool_surface() -> dict[str, Any] | None:
    # The tool form's owner: the receipt it settled on the agent this turn reuses.
    from agent_runtime.chat_tools import settled_surface_receipt

    return settled_surface_receipt()


def _default_situational_hud(
    instance: Any, *, turn_budget: dict[str, Any], capability: dict[str, Any]
) -> dict[str, Any]:
    from agent_runtime.turn_context.hud.ambient import situational_hud_for_instance

    return situational_hud_for_instance(
        instance, turn_budget=turn_budget, capability=capability
    )


def _default_admission_line(persona: Any, *, session_id: str | None) -> str:
    # Through the bundle, which resolves ``mission_chat_admission_line``.
    from agent_runtime.chat_tools import resolve_chat_lane_bundle as chat_lane_bundle

    return chat_lane_bundle(persona, session_id=session_id).admission_line


@dataclass(frozen=True, slots=True, kw_only=True)
class MissionChatTurnResolvers:
    """The impure seams the assembly needs, each bound to its ONE authority.

    Every default is the same function the turn itself would have called
    inline — this object relocates the calls, it does not reinterpret them.
    Tests override fields to drive :func:`build_mission_chat_turn_context`
    without a runtime root.

    :attr:`load_workspace_agents` has no default: it is prompt-observability's, a feature
    above this one, so the harness hands it in. A composer that leaves it out cannot build
    the resolvers, so the turn fails loudly.
    """

    #: The context-file loader (``AGENTS.md``, declared slot files) and its receipt; the slot
    #: and category contexts read through it too.
    load_workspace_agents: Callable[..., Any]
    required_preload_skills: Callable[..., list[str]] = (
        _default_required_preload_skills
    )
    build_preloaded_skills_prompt: Callable[..., tuple[str, list[str], list[str]]] = (
        _default_build_preloaded_skills_prompt
    )
    #: The instance's repo-slot context (build plan §3.3); None = no assignment. Unset, read
    #: through ``agent_runtime.workspaces`` with :attr:`load_workspace_agents` (:meth:`slot_context`).
    load_slot_context: Callable[[Any], Any] | None = None
    #: The instance's workspace's listed documents; None = nothing to offer.
    #: Its own field: it reaches an UNASSIGNED instance too.
    load_category_context: Callable[[Any], Any] | None = None
    #: Where the turn runs (G6 workdir ladder), resolved ONCE per turn (D1.12 S1).
    mission_chat_workdir: Callable[..., Any] = _default_mission_chat_workdir
    capability_block: Callable[..., dict[str, Any]] = _default_capability_block
    #: The cost layer's settled receipt for the agent this turn reuses, or None (no settle yet).
    settled_tool_surface: Callable[..., dict[str, Any] | None] = _default_settled_tool_surface
    situational_hud: Callable[..., dict[str, Any]] = _default_situational_hud
    admission_line: Callable[..., str] = _default_admission_line

    def slot_context(self, instance: Any) -> Any:
        """The instance's repo-slot context, through the override or ``workspaces`` with this turn's loader."""

        if self.load_slot_context is not None:
            return self.load_slot_context(instance)
        from agent_runtime.workspaces import load_slot_context

        return load_slot_context(instance, self.load_workspace_agents)

    def category_context(self, instance: Any) -> Any:
        """The instance's workspace categories, through the override or ``workspaces`` with this turn's loader."""

        if self.load_category_context is not None:
            return self.load_category_context(instance)
        from agent_runtime.workspaces import load_category_context

        return load_category_context(instance, self.load_workspace_agents)

"""``mission-chat queue-skill`` / ``runtime.chat.queue_skill`` — load skills on the next turn only.

Every skill is resolved and checked for mission-chat compatibility BEFORE the
queue is touched, so one unloadable skill refuses the whole request and nothing
is half-queued.
"""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from typing import Any, Mapping

__layer__ = "lanes"
__all__ = ["rejected_chat_skills",
           "require_loadable_turn_skills", "skills_refusal", "turn_skill_names"]

#: Why a skill does not load, by the resolver's or the compatibility check's word, and what to do about it.
_WHY = {
    "missing": "this agent has no skill of that name; add it to the agent's skills or the shared ones, or pick another",
    "collision": "two of this agent's skill folders hold a skill of that name; rename or remove one of them",
    "invalid_source": "it is a shared skill, and this agent has a copy of its own; remove that copy",
    "disabled": "it is turned off for this agent; turn it on in the agent's skills, or pick another",
    "surface_not_supported": "it is not made for chats; pick another",
    "mode_not_supported": "it is not made for chats; pick another",
}


def rejected_chat_skills(skills: list[str], home: Path | None = None) -> dict[str, str]:
    """Each of ``skills`` that would not load, and in words why and what to do. Asked where they load: ``home`` is the
    agent's profile (``agents.agent_home``), None the one bound here. The app's picker lists the same folders."""

    from agent_runtime.install_roots import process_home_scope

    # MUTATION: ask in the serve's own home and test_a_row_lent_the_agents_own_skills is refused each of them.
    with process_home_scope(home) if home is not None else nullcontext():
        reasons = {skill: _unloadable(skill) for skill in skills}
    return {skill: _WHY.get(reason, "it cannot be read; pick another") for skill, reason in reasons.items() if reason}


def _unloadable(skill: str) -> str | None:
    from agent.skill_utils import get_disabled_skill_names

    from agent_runtime.skills import resolve_skill, skill_manifest_compatibility

    found = resolve_skill(skill)
    if found.candidate is None:
        return found.status
    name, verdict = skill_manifest_compatibility(found.candidate.skill_md, surface="mission_chat")
    if {name, skill} & set(get_disabled_skill_names()):
        return "disabled"
    return None if verdict["compatible"] else verdict["reason"]


def skills_refusal(rejected: Mapping[str, str]) -> str:
    """The one sentence a refusal of :func:`rejected_chat_skills`' answer carries."""

    return "; ".join(f"{skill} cannot be loaded: {why}" for skill, why in rejected.items())


def turn_skill_names(raw: Any) -> list[str]:
    """Normalize a message-bound selection without silently discarding a name."""
    from agent_runtime.vocabulary import safe_assignment_token

    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)) or any(
        not isinstance(name, str) or not safe_assignment_token(name) for name in raw
    ):
        raise ValueError("skills must be a list of non-empty skill names")
    return list(dict.fromkeys(safe_assignment_token(name) for name in raw))


def require_loadable_turn_skills(raw: Any) -> list[str]:
    """The next-turn verb and message-bound selections share one resolver."""
    names = turn_skill_names(raw)
    rejected = rejected_chat_skills(names) if names else {}
    if rejected:
        raise ValueError(skills_refusal(rejected))
    return names


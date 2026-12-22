"""``mission-chat queue-skill`` / ``runtime.chat.queue_skill`` — load skills on the next turn only.

Every skill is resolved and checked for mission-chat compatibility BEFORE the
queue is touched, so one unloadable skill refuses the whole request and nothing
is half-queued.
"""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from typing import Any, Iterable, Mapping

__layer__ = "lanes"
__all__ = ["QUEUE_SKILL_CAPABILITY", "queue_skills_next_turn", "rejected_chat_skills",
           "require_loadable_turn_skills", "skills_refusal", "turn_skill_names"]

QUEUE_SKILL_CAPABILITY = "mission.chat.queue_skill_for_next_turn"


def _skill_tokens(skills: Iterable[Any]) -> list[str]:
    from agent_runtime.vocabulary import safe_assignment_token

    return list(dict.fromkeys(token for item in skills if (token := safe_assignment_token(item))))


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


def queue_skills_next_turn(
    *, persona_id: Any, session_id: Any, skills: Iterable[Any], persona_instance_id: Any = None,
    client_scope: str | None = None,
) -> dict:
    """The verb's row. Refusals: ``invalid_request`` (a missing persona,
    session or skill), ``skills_not_loadable`` (with ``rejected_skills``:
    slug -> why, and what to do) and the one owner rule's
    (``persona_chat_history.messages.chat_owner_refusal``): a scoped caller queues onto its
    account's chat or an untagged one and is refused another account's
    (``conversation_owner_changed``), nothing queued."""
    from agent_runtime.agents import agent_home
    from agent_runtime.chats.sessions.persona_chat_history.messages import chat_owner_refusal
    from agent_runtime.vocabulary import safe_assignment_token
    from agent_runtime.skills import queue_skills_for_next_turn

    persona = safe_assignment_token(persona_id)
    session = safe_assignment_token(session_id)
    # "Flag absent" and "flag given empty" reach the same refusal: at least one
    # skill must survive tokenising, and no store can tell the two apart.
    tokens = _skill_tokens(skills)
    if not persona or not session or not tokens:
        return {"ok": False, "error_kind": "invalid_request",
                "error": "persona, session-id, and at least one skill are required"}
    # MUTATION: skip this check and test_chat_owner_reach's other-account queue answers ok, red.
    if (refused := chat_owner_refusal(session, client_scope)) is not None:
        return refused
    rejected = rejected_chat_skills(tokens, agent_home(persona))
    if rejected:
        return {"ok": False, "error_kind": "skills_not_loadable",
                "error": skills_refusal(rejected), "rejected_skills": rejected}
    queued = queue_skills_for_next_turn(
        persona_id=persona, session_id=session, persona_instance_id=persona_instance_id, skills=tokens)
    return {
        "ok": True,
        "capability_id": QUEUE_SKILL_CAPABILITY,
        "persona_id": persona,
        "persona_instance_id": safe_assignment_token(persona_instance_id),
        "session_id": session,
        "skills": tokens,
        "queued_skills": queued.get("skills", []),
        "next_expected": "send the next Mission Control chat message; queued skills will be preloaded for that turn only",
    }

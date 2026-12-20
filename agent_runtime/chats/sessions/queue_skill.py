"""``mission-chat queue-skill`` / ``runtime.chat.queue_skill`` — load skills on the next turn only.

Every skill is resolved and checked for mission-chat compatibility BEFORE the
queue is touched, so one unloadable skill refuses the whole request and nothing
is half-queued.
"""

from __future__ import annotations

from typing import Any, Iterable

__layer__ = "lanes"
__all__ = ["QUEUE_SKILL_CAPABILITY", "queue_skills_next_turn",
           "require_loadable_turn_skills", "turn_skill_names"]

QUEUE_SKILL_CAPABILITY = "mission.chat.queue_skill_for_next_turn"


def _skill_tokens(skills: Iterable[Any]) -> list[str]:
    from agent_runtime.vocabulary import safe_assignment_token

    return list(dict.fromkeys(token for item in skills if (token := safe_assignment_token(item))))


def rejected_chat_skills(skills: list[str]) -> dict[str, str]:
    from agent_runtime.skills import resolve_skill, skill_runtime_compatibility

    resolutions = {skill: resolve_skill(skill) for skill in skills}
    rejected = {skill: result.status for skill, result in resolutions.items() if result.status != "resolved"}
    for skill, result in resolutions.items():
        compatibility = skill_runtime_compatibility(result.candidate, surface="mission_chat", root_node_mode=False)
        if not compatibility["compatible"]:
            rejected[skill] = compatibility["reason"]
    return rejected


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
        detail = ", ".join(f"{name}: {reason}" for name, reason in rejected.items())
        raise ValueError(f"Selected skills are not loadable ({detail})")
    return names


def queue_skills_next_turn(
    *, persona_id: Any, session_id: Any, skills: Iterable[Any], persona_instance_id: Any = None,
    client_scope: str | None = None,
) -> dict:
    """The verb's row. Refusals: ``invalid_request`` (a missing persona,
    session or skill), ``skills_not_loadable`` (with ``rejected_skills``:
    slug -> the resolver's or the compatibility check's reason) and the one owner rule's
    (``persona_chat_history.messages.chat_owner_refusal``): a scoped caller queues onto its
    account's chat or an untagged one and is refused another account's
    (``conversation_owner_changed``), nothing queued."""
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
    rejected = rejected_chat_skills(tokens)
    if rejected:
        return {"ok": False, "error_kind": "skills_not_loadable",
                "error": "one or more skills are not loadable", "rejected_skills": rejected}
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

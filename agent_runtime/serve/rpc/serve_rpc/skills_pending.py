"""``runtime.skills.pending.list`` / ``.approve`` / ``.reject`` — staged skill writes (RT-REVIEW-STAGED-SKILL-DOOR).

A background review's write to a SHARED skill is staged in the agent profile's
``pending/skills/`` (:mod:`agent_runtime.skills.review_gate`); these three methods are the
owner's door onto every profile's staged writes from Mission Control. The argv twin is
``hermes harness skills pending list|approve|reject``; both call
:mod:`agent_runtime.skills.review_pending`.

=========  =====================================================================
verb       params -> result
=========  =====================================================================
list       {profile?} -> {pending: [{profile, id, summary, origin, turn, action, skill,
           created_at, diff, diff_truncated}], count, profiles_scanned}
approve    {profile, id} -> {profile, id, applied: true, result} (upstream's replay,
           ``apply_skill_pending``; the record is dropped only when it applied)
reject     {profile, id} -> {profile, id, rejected: true}
=========  =====================================================================

``list`` rows also carry ``turn`` (the chat and turn the review came from, or null). Beside them,
``runtime.skills.changes.list`` (method-lane only) lists applied skill changes with their diffs and
the review's chat and turn (RT-SKILL-CHANGE-RECORD, ``agent_runtime/skills/review_changes.py``).

Tier ``console`` for all three: a diff carries skill text, and approve writes the shared
skill every agent of the account loads. Every refusal carries ``data.reason`` (a
``SkillPendingRefusal`` value).
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import artifact_reader
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = [
    "_runtime_skills_changes_list",
    "_runtime_skills_pending_approve",
    "_runtime_skills_pending_list",
    "_runtime_skills_pending_reject",
]


def _pending_call(rid: Any, body: Callable[[], dict]) -> dict:
    from agent_runtime.skills import SkillPendingError, SkillPendingRefusal

    try:
        return ok(rid, body())
    except SkillPendingError as exc:
        code = {
            SkillPendingRefusal.NOT_FOUND: ERR_NOT_FOUND,
            SkillPendingRefusal.UNKNOWN_PROFILE: ERR_NOT_FOUND,
            SkillPendingRefusal.INVALID_ID: ERR_INVALID_PARAMS,
        }.get(exc.code, ERR_HANDLER_FAILED)
        return err(rid, code, "The staged skill write was refused.",
                   {"reason": exc.code.value, "detail": exc.detail})


@method("runtime.skills.pending.list", tier=TIER_CONSOLE)
def _runtime_skills_pending_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.skills import list_staged

    profile = (params or {}).get("profile")
    reader = artifact_reader(params or {}, context)
    return _pending_call(rid, lambda: list_staged(reader=reader, profile=str(profile) if profile else None))


@method("runtime.skills.pending.approve", tier=TIER_CONSOLE)
def _runtime_skills_pending_approve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.skills import approve_staged

    params = params or {}
    admin = artifact_reader(params, context).unbounded
    return _pending_call(rid, lambda: approve_staged(
        admin=admin, profile=params.get("profile"), pending_id=params.get("id"),
    ))


@method("runtime.skills.pending.reject", tier=TIER_CONSOLE)
def _runtime_skills_pending_reject(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.skills import reject_staged

    params = params or {}
    admin = artifact_reader(params, context).unbounded
    return _pending_call(rid, lambda: reject_staged(
        admin=admin, profile=params.get("profile"), pending_id=params.get("id"),
    ))


@method("runtime.skills.changes.list", tier=TIER_CONSOLE)
def _runtime_skills_changes_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Applied skill changes with diffs and the review's chat and turn, plus staged writes (RT-SKILL-CHANGE-RECORD).

    ``{profile?, skill?, chat_session_id?, turn_id?, limit?}`` -> ``{changes: [{profile, entry_id, skill, action,
    actor, at, review, turn: {chat_session_id, turn_id} | null, files, diff, diff_truncated}], staged: [{profile,
    pending_id, skills, action, at, turn, status: pending | approved | rejected | gone}], truncated,
    profiles_scanned}`` (``agent_runtime.skills.review_changes.list_changes``). Method-lane only.
    """
    from agent_runtime.skills import list_changes

    params = params or {}
    keys = ("profile", "skill", "chat_session_id", "turn_id")
    if any(params.get(key) is not None and not isinstance(params[key], str) for key in keys):
        return err(rid, ERR_INVALID_PARAMS, "The skill change read was refused.",
                   {"reason": "invalid_params", "detail": "profile, skill, chat_session_id and turn_id are strings"})
    try:
        reader = artifact_reader(params, context)
        return _pending_call(rid, lambda: list_changes(
            reader=reader, limit=params.get("limit"), **{key: params.get(key) for key in keys},
        ))
    except ValueError as exc:
        return err(rid, ERR_INVALID_PARAMS, "The skill change read was refused.",
                   {"reason": "invalid_params", "detail": str(exc)})

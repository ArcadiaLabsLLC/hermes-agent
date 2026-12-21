"""``hermes harness skills pending list|approve|reject`` — the argv twin of ``runtime.skills.pending.*``.

Both lanes call :mod:`agent_runtime.skill_review.review_pending` (RT-REVIEW-STAGED-SKILL-DOOR); a
refusal prints ``{ok: false, reason, detail}`` and exits 1. Both envelopes carry the
``resolution`` block (``agent_runtime/install_roots/root_observability.py``): the listing answers from the
namespace's profiles, so an empty one must say which store root it scanned.
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.vocabulary import emit_json
from agent_runtime.install_roots import attach_root_observability

__layer__ = "lanes"
__all__ = [
    "_cmd_skills_pending_approve",
    "_cmd_skills_pending_list",
    "_cmd_skills_pending_reject",
]

_REFUSED = 1


def _emit_pending_command(args, body: Callable[[], dict[str, Any]], plain: Callable[[dict[str, Any]], None]) -> int:
    from agent_runtime.skill_review import SkillPendingError

    try:
        payload = body()
    except SkillPendingError as exc:
        print(emit_json(attach_root_observability({"ok": False, "reason": exc.code.value, "detail": exc.detail})))
        return _REFUSED
    if getattr(args, "json", False):
        print(emit_json(attach_root_observability({"ok": True, **payload})))
    else:
        plain(payload)
    return 0


def _print_listing(payload: dict[str, Any]) -> None:
    if not payload["pending"]:
        print(f"No staged skill writes ({len(payload['profiles_scanned'])} profiles scanned).")
    for row in payload["pending"]:
        print(f"{row['profile']}  {row['id']}  [{row['origin']}]  {row['summary']}")


def _cmd_skills_pending_list(args) -> int:
    from agent_runtime.chats import ArtifactReader
    from agent_runtime.skill_review import list_staged

    reader = ArtifactReader(None, operator=True)
    return _emit_pending_command(args, lambda: list_staged(reader=reader, profile=getattr(args, "profile", None)),
                                 _print_listing)


def _cmd_skills_pending_approve(args) -> int:
    from agent_runtime.skill_review import approve_staged

    return _emit_pending_command(args, lambda: approve_staged(admin=True, profile=args.profile, pending_id=args.id),
                                 lambda payload: print(f"Applied staged skill write {payload['id']} ({payload['profile']})."))


def _cmd_skills_pending_reject(args) -> int:
    from agent_runtime.skill_review import reject_staged

    return _emit_pending_command(args, lambda: reject_staged(admin=True, profile=args.profile, pending_id=args.id),
                                 lambda payload: print(f"Rejected staged skill write {payload['id']} ({payload['profile']})."))

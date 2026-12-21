"""The owner's door onto staged skill writes, across every profile of the namespace (RT-REVIEW-STAGED-SKILL-DOOR).

:mod:`agent_runtime.skill_review.review_gate` stages a background review's write to a SHARED skill in
the AGENT PROFILE's ``pending/skills/`` (upstream's write-approval store,
``approval.write_approval``). Upstream's only door onto it is the interactive ``/skills
pending|diff|approve|reject`` run under that profile's home, so the owner could not see or
act on a staged write from Mission Control. This module is that door, one level up:

* :func:`list_staged` walks the default home and every ``profiles/<name>`` home and returns
  each staged skill write with its profile, id, summary, origin, action, skill name, time and
  the unified diff upstream's ``/skills diff`` would print (bounded), and the chat and turn the review
  came from (``turn``, :mod:`agent_runtime.skill_review.review_changes`; null when unrecorded);
* :func:`approve_staged` replays one record through ``tools.skill_manager_tool.apply_skill_pending``
  under that profile's home — upstream's own replay, the same one ``/skills approve`` runs — and
  drops the record only when the replay succeeded;
* :func:`reject_staged` drops one record unapplied.

Each read and write runs inside :func:`agent_runtime.install_roots.process_home_scope` for the
record's profile, so it resolves the store (and the skill a replay writes) exactly as the turn that
staged it did. The method lane is ``runtime.skills.pending.*`` (``rpc_methods/skills_pending.py``);
the argv twin is ``hermes harness skills pending list|approve|reject``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from agent_runtime.skill_review.review_words import (
    SkillPendingError,
    SkillPendingRefusal,
    _home_of,
    review_homes,
)

__layer__ = "lanes"
__all__ = [
    "DIFF_LIMIT",
    "approve_staged",
    "list_staged",
    "reject_staged",
]

#: Bound on one record's diff in a listing (characters).
DIFF_LIMIT = 20000
_PENDING_ID_RE = re.compile(r"^[0-9a-f]{8}$")


def _checked_id(pending_id: Any) -> str:
    text = str(pending_id or "").strip()
    if not _PENDING_ID_RE.match(text):
        raise SkillPendingError(SkillPendingRefusal.INVALID_ID, "a pending id is 8 hex characters")
    return text


def _pending_skill_row(profile: str, record: dict[str, Any], turn) -> dict[str, Any]:
    from approval import write_approval as wa

    payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    try:
        diff = wa.skill_pending_diff(record)
    except Exception:  # a diff is a convenience; the record still lists
        diff = ""
    return {
        "profile": profile,
        "id": str(record.get("id") or ""),
        "summary": str(record.get("summary") or ""),
        "origin": str(record.get("origin") or ""),
        "action": str(record.get("action") or payload.get("action") or ""),
        "skill": str(payload.get("name") or ""),
        "created_at": record.get("created_at"),
        "diff": diff[:DIFF_LIMIT],
        "diff_truncated": len(diff) > DIFF_LIMIT,
        "turn": turn,
    }


def list_staged(*, profile: str | None = None, reader) -> dict[str, Any]:
    """Every staged skill write in the namespace (or one profile's), oldest first per profile."""

    from agent_runtime.install_roots import process_home_scope
    from approval import write_approval as wa

    from agent_runtime.skill_review.review_changes import review_visible, turn_of_pending

    homes = review_homes(profile, reader)
    rows: list[dict[str, Any]] = []
    scanned = []
    for name, home in homes:
        with process_home_scope(home):
            visible = []
            for record in wa.list_pending(wa.SKILLS):
                turn = turn_of_pending(str(record.get("id") or ""))
                if review_visible(turn, reader):
                    visible.append(_pending_skill_row(name, record, turn))
        if visible or reader.unbounded:
            scanned.append(name)
        rows.extend(visible)
    return {"pending": rows, "count": len(rows), "profiles_scanned": scanned}


def require_profile_admin(admin: bool) -> None:
    if admin is not True:
        raise SkillPendingError(SkillPendingRefusal.ADMIN_REQUIRED, "Profile administration is required.")


def approve_staged(*, admin: bool, profile: str, pending_id: str) -> dict[str, Any]:
    """Replay one staged write under its profile's home; drop the record only when it applied."""

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.skill_review.review_changes import record_staged_outcome
    from approval import write_approval as wa

    require_profile_admin(admin)
    name, home = _home_of(profile)
    record_id = _checked_id(pending_id)
    with process_home_scope(home):
        record = wa.get_pending(wa.SKILLS, record_id)
        if record is None:
            raise SkillPendingError(SkillPendingRefusal.NOT_FOUND, "no staged skill write with that id")
        from tools.skill_manager_tool import apply_skill_pending

        try:
            result = json.loads(apply_skill_pending(record.get("payload") or {}))
        except Exception as exc:
            raise SkillPendingError(SkillPendingRefusal.APPLY_FAILED, type(exc).__name__) from exc
        if not isinstance(result, dict) or not result.get("success"):
            error = result.get("error") if isinstance(result, dict) else ""
            raise SkillPendingError(SkillPendingRefusal.APPLY_FAILED, str(error or "the replay did not succeed"))
        wa.discard_pending(wa.SKILLS, record_id)
        record_staged_outcome(record_id, "approved")
    return {"profile": name, "id": record_id, "applied": True, "result": result}


def reject_staged(*, admin: bool, profile: str, pending_id: str) -> dict[str, Any]:
    """Drop one staged write unapplied."""

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.skill_review.review_changes import record_staged_outcome
    from approval import write_approval as wa

    require_profile_admin(admin)
    name, home = _home_of(profile)
    record_id = _checked_id(pending_id)
    with process_home_scope(home):
        if not wa.discard_pending(wa.SKILLS, record_id):
            raise SkillPendingError(SkillPendingRefusal.NOT_FOUND, "no staged skill write with that id")
        record_staged_outcome(record_id, "rejected")
    return {"profile": name, "id": record_id, "rejected": True}

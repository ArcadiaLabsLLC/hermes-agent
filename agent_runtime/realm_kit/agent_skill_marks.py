"""Which of a realm's shared skills an agent of this computer changed since they were last published.

One small file per change, ``realm_sync_state/<realm>.agent-skills/<path>.json`` (the path under the realm's skills
folder, percent-encoded; ``{at, chat_session_id}``): two agents never write one file, so nothing is locked. Written
BEFORE the change, by whoever lets it through (``skill_review.skill_modes``). A mark that does not read still counts,
with nobody's name, and a folder of marks that does not read counts for every skill (:func:`agent_changed`).
Never published: it says what happened here.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from agent_runtime.install_roots import roots

__layer__ = "stores"
__all__ = ["agent_changed", "forget_settled_agent_marks", "mark_agent_change"]

#: A mark this young may be for a write still under way: it stays although the skill is as published.
_UNDER_WAY = timedelta(minutes=10)


def _folder(realm_id: str) -> Path:
    return roots.store_root() / "realm_sync_state" / f"{roots.safe_path_token(realm_id)}.agent-skills"


def _place(path: str) -> tuple[str, str] | None:
    """``(realm, path under its skills folder)`` of a path in a realm's skills folder (``<repository>/realms/<realm>/
    skills/…``), else None."""
    parts = Path(path).parts
    for at in range(len(parts) - 4, -1, -1):
        if (parts[at], parts[at + 2]) == ("realms", "skills") and (Path(*parts[:at]) / ".git").exists():
            return parts[at + 1], "/".join(parts[at + 3:])
    return None


def mark_agent_change(path: Path | str, *, chat_session_id: str = "") -> None:
    """Note that an agent is about to change ``path``. Nothing to note outside a realm's skills folder. Raises
    ``OSError`` when it cannot be written: the change must not go ahead then."""
    from utils import atomic_json_write

    # The path as spelled and as it resolves: either may be the one inside the realm's folder.
    for realm, inside in {place for spelled in (Path(path), Path(path).resolve()) if (place := _place(str(spelled)))}:
        file = _folder(realm) / f"{quote(inside, safe='')[:200]}.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(file, {"at": datetime.now(UTC).isoformat(), "chat_session_id": chat_session_id})


def _marks(realm_id: str) -> dict[str, tuple[Path, dict[str, Any]]] | None:
    """``{path under the skills folder: (file, mark)}``; an unreadable mark reads ``{}``, an unreadable folder None."""
    folder = _folder(realm_id)
    try:
        files = [file for file in folder.iterdir() if file.suffix == ".json"]
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    found = {}
    for file in files:
        try:
            mark = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            mark = None
        found[unquote(file.stem)] = (file, mark if isinstance(mark, dict) else {})
    return found


def _is_in(skill: str, path: str) -> bool:
    return path == skill or path.startswith(f"{skill}/") or skill.startswith(f"{path}/")


def agent_changed(realm_id: str, skills: list[str]) -> dict[str, dict[str, Any]]:
    """Of the changed ``skills``, those an agent changed: ``{skill: {at, chat_session_id}}``, the latest mark of each,
    its values None where nothing says."""
    marks = _marks(realm_id)
    if marks is None:
        # MUTATION: answer {} and test_a_mark_that_does_not_read_counts_as_an_agents_change reddens.
        return {skill: {"at": None, "chat_session_id": None} for skill in skills}
    changed = {}
    for skill in skills:
        own = [mark for path, (_file, mark) in marks.items() if _is_in(skill, path)]
        if own:
            latest = max(own, key=lambda mark: str(mark.get("at") or ""))
            changed[skill] = {"at": latest.get("at"), "chat_session_id": latest.get("chat_session_id") or None}
    return changed


def forget_settled_agent_marks(realm_id: str, skills: list[str]) -> None:
    """Drop the marks of skills that are not among the changed ``skills`` any more: published, or taken back."""
    oldest = (datetime.now(UTC) - _UNDER_WAY).isoformat()
    for path, (file, mark) in (_marks(realm_id) or {}).items():
        if not any(_is_in(skill, path) for skill in skills) and str(mark.get("at") or "") < oldest:
            file.unlink(missing_ok=True)

"""What this computer knows of the changes in a realm's shared skills: which the person made, and which agent made others.

Three folders of small files under ``realm_sync_state/``, one file a skill or path, so two writers never share one and
nothing is locked:

- ``<realm>.known-skills/<skill>.json`` ``{content}``: what the skill held after the person last saved it through
  Eternia (:func:`note_person_saved`). A changed skill with any other content is not known to be theirs: missing and
  unreadable records say so too (:func:`person_saved`).
- ``<realm>.agent-skills/<path>.json`` ``{at, chat_session_id, content}``: an agent's write (:func:`mark_agent_change`
  before it, :func:`note_agent_wrote` after). It only names the agent, and only while its content still stands.
- ``<realm>.skill-origins/<skill>.json`` ``{pointer, content}``: the person's own skill, or another realm's, that this
  one was copied from, and what it held then (:func:`note_skill_origin`).

``content`` is ``realm_git.skill_folder_content``, which the callers read. Never published: it says what happened here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import SkillPointer, read_json_dict

__layer__ = "stores"
__all__ = ["agent_wrote", "copied_skills", "forget_settled_marks", "mark_agent_change", "note_agent_wrote", "note_person_adjusted",
           "note_person_saved", "note_skill_origin", "own_skill_copies", "person_saved", "skill_place"]

#: A mark this young may be for a write still under way: it stays although the skill is as published.
_UNDER_WAY = timedelta(minutes=10)


def _folder(realm_id: str, kind: str) -> Path:
    return roots.store_root() / "realm_sync_state" / f"{roots.safe_path_token(realm_id)}.{kind}"


def _file(realm_id: str, kind: str, path: str) -> Path:
    return _folder(realm_id, kind) / f"{quote(path, safe='')[:200]}.json"


def _write(file: Path, body: dict[str, Any]) -> None:
    from utils import atomic_json_write

    file.parent.mkdir(parents=True, exist_ok=True)
    atomic_json_write(file, body)


def skill_place(path: Path | str) -> tuple[str, str] | None:
    """``(realm, path under its skills folder)`` of a path in a realm's skills folder (``<repository>/realms/<realm>/
    skills/…``), as spelled or as it resolves; else None."""
    for spelled in (Path(path), Path(path).resolve()):
        parts = spelled.parts
        for at in range(len(parts) - 4, -1, -1):
            if (parts[at], parts[at + 2]) == ("realms", "skills") and (Path(*parts[:at]) / ".git").exists():
                return parts[at + 1], "/".join(parts[at + 3:])
    return None


def note_person_saved(realm_id: str, skill: str, content: str | None) -> None:
    """The person just saved ``skill`` through Eternia and it holds ``content`` now."""
    if content is not None:
        _write(_file(realm_id, "known-skills", skill), {"content": content})


def person_saved(realm_id: str, skill: str, content: str | None) -> bool:
    """Whether ``content`` is what the person last saved."""
    # MUTATION: answer True where nothing is known and test_a_change_nobody_is_known_for_waits reddens.
    return content is not None and (read_json_dict(_file(realm_id, "known-skills", skill)) or {}).get("content") == content


def note_skill_origin(realm_id: str, skill: str, origin: SkillPointer, content: str | None) -> None:
    """The realm's ``skill`` was just copied from ``origin``, which held ``content``."""
    _write(_file(realm_id, "skill-origins", skill), {"pointer": str(origin), "content": content})


def copied_skills(realm_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Each skill the realm got as a copy on this computer, with its origin's ``{pointer, content}`` at that time."""
    return [(skill, record) for skill, _file, record in _records(realm_id, "skill-origins") if record]


def own_skill_copies(realm_id: str) -> dict[str, str]:
    """``{own pointer: the realm's}`` of the person's own skills the realm holds a copy of."""
    origins = [(str(record.get("pointer")), str(SkillPointer(skill, realm_id))) for skill, record in copied_skills(realm_id)]
    return {own: copy for own, copy in origins if own.startswith("local/")}


def mark_agent_change(path: Path | str, *, chat_session_id: str = "") -> None:
    """An agent is about to change ``path``. Nothing to note outside a realm's skills folder."""
    if place := skill_place(path):
        _write(_file(place[0], "agent-skills", place[1]),
               {"at": datetime.now(UTC).isoformat(), "chat_session_id": chat_session_id, "content": None})


def note_agent_wrote(path: Path | str, skill: str, content: str | None) -> None:
    """The write :func:`mark_agent_change` announced is done and its ``skill`` holds ``content`` now."""
    if place := skill_place(path):
        file = _file(place[0], "agent-skills", place[1])
        if mark := read_json_dict(file):
            _write(file, mark | {"skill": skill, "content": content})


def note_person_adjusted(realm_id: str, skill: str, before: str | None, after: str | None, *, unchanged: bool) -> None:
    """Eternia changed one line of ``skill`` for the person. The whole is theirs only where it was before: ``unchanged``
    since the last publish, or known. Anyone else's change stays that one's."""
    # MUTATION: note it as saved whatever it was and test_a_mode_switch_makes_no_one_elses_change_the_persons reddens.
    if unchanged or person_saved(realm_id, skill, before):
        note_person_saved(realm_id, skill, after)
        return
    for _path, file, mark in _marks(realm_id):
        if before is not None and (mark.get("skill"), mark.get("content")) == (skill, before):
            _write(file, mark | {"content": after})


def _marks(realm_id: str) -> list[tuple[str, Path, dict[str, Any]]]:
    return _records(realm_id, "agent-skills")


def _records(realm_id: str, kind: str) -> list[tuple[str, Path, dict[str, Any]]]:
    try:
        files = [file for file in _folder(realm_id, kind).iterdir() if file.suffix == ".json"]
    except OSError:
        return []
    return [(unquote(file.stem), file, (read_json_dict(file) or {})) for file in files]


def agent_wrote(realm_id: str, skill: str, content: str | None) -> dict[str, Any] | None:
    """The mark of the agent whose write left ``skill`` as it is now, else None: nobody knows who changed it last."""
    own = [mark for _path, _file, mark in _marks(realm_id)
           if content is not None and (mark.get("skill"), mark.get("content")) == (skill, content)]
    return max(own, key=lambda mark: str(mark.get("at") or ""), default=None)


def forget_settled_marks(realm_id: str, skills: list[str]) -> None:
    """Drop the marks of skills that are not among the changed ``skills`` any more: published, or taken back."""
    oldest = (datetime.now(UTC) - _UNDER_WAY).isoformat()
    for path, file, mark in _marks(realm_id):
        if str(mark.get("at") or "") < oldest and not any(path == s or path.startswith(f"{s}/") for s in skills):
            file.unlink(missing_ok=True)

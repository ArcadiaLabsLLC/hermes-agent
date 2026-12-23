"""A realm's shared skills that an agent changed and nobody published yet: who, when and what.

Such a change goes out only with a publish that names it (``publish_realm_sync(agent_skills=True)``), which is the
person's yes; every other publish leaves it where it is and takes the rest. The marks are realm-kit's
(``agent_skill_marks``); whether a skill is changed at all is git's answer (``drift.skill_store_drift_items``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realm_git import sync_git
from agent_runtime.realm_kit import SyncFamily, agent_changed, forget_settled_agent_marks
from agent_runtime.realm_sync.drift_items import StoreDriftItem

__layer__ = "stores"
__all__ = ["agent_changed_skills", "agent_skill_rows", "paths_without_agent_skills"]

#: What one skill's row shows of its change; the rest is in the skill's folder.
_DIFF_FILES, _DIFF_CHARS = 20, 20_000


def agent_changed_skills(realm_id: str, items: list[StoreDriftItem]) -> dict[str, dict[str, Any]]:
    """Of the drifted ``items``, the skills an agent changed (``realm_kit.agent_changed``)."""
    return agent_changed(realm_id, [item.item_key for item in items if item.family == SyncFamily.SKILL])


def agent_skill_rows(realm_id: str, repo: Path, items: list[StoreDriftItem]) -> list[dict[str, Any]]:
    """One row per skill an agent changed: ``{skill, at, agent_id, agent_name, files, diff}``. ``files`` counts the
    changed files, ``diff`` holds the first of them as ``realm_git.PathDiff`` rows. Marks of settled skills go."""
    forget_settled_agent_marks(realm_id, [item.item_key for item in items if item.family == SyncFamily.SKILL])
    rows = []
    for skill, mark in agent_changed_skills(realm_id, items).items():
        agent_id, agent_name = _agent_of(mark["chat_session_id"])
        paths = sorted(change.path for change in sync_git(repo).changed([_skill_rel(realm_id, skill)], untracked_all=True))
        diff, room = [], _DIFF_CHARS
        for row in sync_git(repo).diff(paths[:_DIFF_FILES]):
            shown = row.as_dict() | {"path": row.path.removeprefix(f"{_skill_rel(realm_id, skill)}/")}
            if len(row.text) > room:
                shown |= {"body": "too_large", "text": ""}
            room -= len(shown["text"])
            diff.append(shown)
        rows.append({"skill": skill, "at": mark["at"], "agent_id": agent_id, "agent_name": agent_name,
                     "files": len(paths), "diff": diff})
    return rows


def paths_without_agent_skills(realm_id: str, repo: Path, items: list[StoreDriftItem], held: dict[str, Any]) -> list[str]:
    """The changed places of the realm's subtree a publish that holds ``held`` back commits, each to be staged whole."""
    subtree = f"realms/{roots.safe_path_token(realm_id)}"
    git = sync_git(repo)
    head = git.resolve("HEAD")
    tops = {path.split("/")[2] for path in (git.tree_paths(head) if head else ()) if path.startswith(f"{subtree}/")}
    tops |= {child.name for child in (repo / subtree).iterdir()} if (repo / subtree).is_dir() else set()
    skills = [item.item_key for item in items if item.family == SyncFamily.SKILL and item.item_key not in held]
    places = [f"{subtree}/{top}" for top in sorted(tops - {"skills"})] + [_skill_rel(realm_id, skill) for skill in skills]
    return [place for place in places if git.changed([place])]


def _skill_rel(realm_id: str, skill: str) -> str:
    return f"realms/{roots.safe_path_token(realm_id)}/skills/{skill}"


def _agent_of(chat_session_id: str | None) -> tuple[str | None, str | None]:
    """The agent whose chat it was, as it is called today; nobody for a chat that no longer says."""
    from agent_runtime.agents import persona_instance_display_name
    from agent_runtime.chats import recorded_instance_chat_head

    owner = recorded_instance_chat_head(chat_session_id).instance_id if chat_session_id else None
    return owner, (persona_instance_display_name(owner) or None) if owner else None

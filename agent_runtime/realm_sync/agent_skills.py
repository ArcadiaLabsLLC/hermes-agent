"""A realm's shared skills with a change nobody published yet that is not known to be the person's: who, when and what.

Such a change goes out only with a publish that names the skill AND the content the person was shown
(``publish_realm_sync(agent_skills={skill: content})``); every other publish leaves it where it is and takes the rest.
What is known is realm-kit's record (``skill_change_record``); whether a skill is changed at all is git's answer
(``drift.skill_store_drift_items``), so a pull and a change taken back are none.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realm_git import skill_folder_content, sync_git
from agent_runtime.realm_kit import RealmSyncError, SyncFamily, agent_wrote, forget_settled_marks, person_saved
from agent_runtime.realm_sync.drift_items import StoreDriftItem

__layer__ = "stores"
__all__ = ["agent_skill_rows", "changed_places", "refuse_changed_meanwhile", "skills_to_ask_about", "skills_with_content"]

#: What one skill's row shows of its change; the rest is in the skill's folder.
_DIFF_FILES, _DIFF_CHARS = 20, 20_000


def skills_with_content(realm_id: str, repo: Path, items: list[StoreDriftItem]) -> dict[str, str | None]:
    """The changed skills among the drifted ``items``, each with what it holds now."""
    return {item.item_key: skill_folder_content(repo / _skill_rel(realm_id, item.item_key))
            for item in items if item.family == SyncFamily.SKILL}


def skills_to_ask_about(realm_id: str, contents: Mapping[str, str | None], seen: Mapping[str, str]) -> list[str]:
    """Of the changed skills, those a publish leaves here: not known to be the person's, and not what they saw."""
    # MUTATION: leave the content out of the comparison and test_a_yes_holds_for_what_was_shown reddens.
    return sorted(skill for skill, content in contents.items()
                  if not person_saved(realm_id, skill, content) and (content is None or seen.get(skill) != content))


def agent_skill_rows(realm_id: str, repo: Path, items: list[StoreDriftItem]) -> list[dict[str, Any]]:
    """One row per skill to ask about: ``{skill, content, by_agent, agent_id, agent_name, at, still_seconds, files,
    diff}``. ``by_agent`` is False when nobody knows who changed it last. ``still_seconds`` is how long none of its files
    was saved. ``files`` counts the changed files, ``diff`` holds the first of them as ``realm_git.PathDiff`` rows."""
    contents = skills_with_content(realm_id, repo, items)
    forget_settled_marks(realm_id, list(contents))
    rows = []
    for skill in skills_to_ask_about(realm_id, contents, {}):
        rel, mark = _skill_rel(realm_id, skill), agent_wrote(realm_id, skill, contents[skill]) or {}
        agent_id, agent_name = _agent_of(mark.get("chat_session_id"))
        paths = sorted(change.path for change in sync_git(repo).changed([rel], untracked_all=True))
        diff, room = [], _DIFF_CHARS
        for row in sync_git(repo).diff(paths[:_DIFF_FILES]):
            shown = row.as_dict() | {"path": row.path.removeprefix(f"{rel}/")}
            if len(row.text) > room:
                shown |= {"body": "too_large", "text": ""}
            room -= len(shown["text"])
            diff.append(shown)
        rows.append({"skill": skill, "content": contents[skill], "by_agent": bool(mark), "agent_id": agent_id,
                     "agent_name": agent_name, "at": mark.get("at"), "still_seconds": _still_for(repo, paths),
                     "files": len(paths), "diff": diff})
    return rows


def changed_places(realm_id: str, repo: Path, contents: Mapping[str, str | None], held: list[str]) -> list[str]:
    """The changed places of the realm's subtree a publish commits, each to be staged whole: everything but the skills
    in ``held`` and any skill that is not in ``contents``, which changed since they were read."""
    subtree = f"realms/{roots.safe_path_token(realm_id)}"
    git = sync_git(repo)
    head = git.resolve("HEAD")
    paths = {path for path in (git.tree_paths(head) if head else ()) if path.startswith(f"{subtree}/")}
    for folder in (repo / subtree, repo / subtree / "skills"):
        paths |= {child.relative_to(repo).as_posix() for child in folder.iterdir()} if folder.is_dir() else set()
    tops = {"/".join(path.split("/")[:3]) for path in paths} - {f"{subtree}/skills"}
    # A file beside the skills belongs to none.
    loose = {path for path in paths if path.startswith(f"{subtree}/skills/") and path.count("/") == 3
             and not (repo / path).is_dir() and not any(other.startswith(f"{path}/") for other in paths)}
    skills = [_skill_rel(realm_id, skill) for skill in contents if skill not in held]
    changed = {change.path.lstrip('"') for change in git.changed([subtree], untracked_all=True)}
    return [place for place in [*sorted(tops | loose), *skills]
            if any(path == place or path.startswith(f"{place}/") for path in changed)]


def refuse_changed_meanwhile(realm_id: str, repo: Path, contents: Mapping[str, str | None], held: list[str]) -> None:
    """Raise when a skill that goes out no longer holds what was read before it was staged."""
    for skill, content in contents.items():
        if skill not in held and skill_folder_content(repo / _skill_rel(realm_id, skill)) != content:
            raise RealmSyncError("sync_skill_changed", f"The skill {skill!r} changed while it was being published; publish again.",
                                 retryable=True, safe_details={"skill": skill})


def _skill_rel(realm_id: str, skill: str) -> str:
    return f"realms/{roots.safe_path_token(realm_id)}/skills/{skill}"


def _still_for(repo: Path, paths: list[str]) -> int:
    saved = [(repo / path).lstat().st_mtime for path in paths if (repo / path).exists() or (repo / path).is_symlink()]
    # A deletion has no file to ask: its folder's time stands for it.
    saved += [folder.stat().st_mtime for path in paths if not (repo / path).exists()
              for folder in [next(parent for parent in (repo / path).parents if parent.is_dir())]]
    return max(0, int(time.time() - max(saved))) if saved else 0


def _agent_of(chat_session_id: str | None) -> tuple[str | None, str | None]:
    """The agent whose chat it was, as it is called today; nobody for a chat that no longer says."""
    from agent_runtime.agents import persona_instance_display_name
    from agent_runtime.chats import recorded_instance_chat_head

    owner = recorded_instance_chat_head(chat_session_id).instance_id if chat_session_id else None
    return owner, (persona_instance_display_name(owner) or None) if owner else None

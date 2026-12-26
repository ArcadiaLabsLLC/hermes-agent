"""Puts a version of the person's that gave way back where it stood, on this computer.

A pull moves the person's version of a realm's skill that both sides changed to the archive, and so does taking the realm's
text into the person's own skill; both are told for a while (``realm_sync.kept_skills``). Put back, a realm's skill is the
person's unpublished change again, which the realm's next publish sends, and the person's own skill is as it was.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_git import realm_skills_dir, skill_folder_content
from agent_runtime.realm_kit import note_person_saved
from agent_runtime.realms.membership.skill_links import swap_and_keep
from agent_runtime.realms.membership.skill_share import staged_package
from agent_runtime.skills import SkillGrantReason, SkillGrantRefused
from agent_runtime.vocabulary import Realm

__layer__ = "stores"
__all__ = ["KeptVersion", "kept_version", "put_kept_back"]


@dataclass(frozen=True, slots=True)
class KeptVersion:
    """A version in the archive, and the skill it was of: ``place`` in the folder ``skills``, where nothing may stand now."""

    realm_id: str
    archived_to: str
    own: bool
    skills: Path
    place: str

    @property
    def folder(self) -> Path:
        return get_shared_skills_dir() / self.archived_to

    @property
    def target(self) -> Path:
        return self.skills / self.place


def kept_version(realm: Realm, archived_to: str) -> KeptVersion:
    """The version ``kept_skills`` tells of at ``archived_to``; any other path is ``skill_not_found``."""
    from agent_runtime.realm_sync import kept_skills, put_back_interrupted

    for row in kept_skills(realm.id):
        if row["archived_to"] == archived_to:
            own = row.get("own") is True
            kept = KeptVersion(realm.id, archived_to, own, get_shared_skills_dir() if own else realm_skills_dir(realm), row["skill"])
            if kept.folder.is_dir() and not kept.target.is_file():
                put_back_interrupted(kept.skills)
                return kept
    raise SkillGrantRefused(SkillGrantReason.SKILL_NOT_FOUND, "no such kept version of a skill")


def put_kept_back(kept: KeptVersion, verify: Callable, kept_tree: list, held_tree: list | None) -> str | None:
    """The skill holds the kept version. Answers where the archive keeps what it held, None when it was gone."""
    from agent_runtime.realm_sync import forget_kept

    content, replaced = skill_folder_content(kept.folder), None
    if held_tree is None:
        with staged_package(kept.folder, kept.target, lambda folder: verify(folder, kept_tree)):
            pass
    else:
        replaced = swap_and_keep(kept.skills, kept.place, kept.folder, verify, kept_tree, held_tree)
    if not kept.own:
        note_person_saved(kept.realm_id, kept.place, content)
    forget_kept(kept.realm_id, kept.archived_to)
    return replaced

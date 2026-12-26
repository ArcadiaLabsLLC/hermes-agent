"""The skills a realm holds as copies of another realm's, and how far each has moved from its origin.

A copy is linked by the origin this computer recorded when it was made (``realm_kit.note_skill_origin``: the pointer, and what
the skill held then), so a link is known only where the copy was made. A copy that is gone is no link any more.
One side is brought in step with the other only on a press (:func:`replace_linked`), on this computer alone: the realm's
own publish sends it.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from agent_runtime.realm_git import changed_files, realm_skills_dir, shown_diff, skill_folder_content
from agent_runtime.realm_kit import copied_skills, note_person_saved, note_skill_origin
from agent_runtime.realms.membership.skill_share import holds_the_persons_text, package_to_share
from agent_runtime.skills import (
    SkillGrantReason, SkillGrantRefused, resolve_skill_pointer, share_refusal, skill_pointer_folder,
)
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import SkillPointer, SkillPointerError, parse_skill_pointer, skill_pointer_row

__layer__ = "stores"
__all__ = ["LinkSides", "LinkState", "link_sides", "linked_skills", "replace_linked"]


class LinkState(StrEnum):
    """What a copy and its origin hold now, against what both held when they last were the same."""

    SAME = "same"
    ORIGIN_CHANGED = "origin_changed"
    COPY_CHANGED = "copy_changed"
    BOTH_CHANGED = "both_changed"
    ORIGIN_GONE = "origin_gone"
    #: A folder does not read, or the admission scan refuses the skill.
    UNREADABLE = "unreadable"


def linked_skills(readable: Callable[[str], bool | None]) -> dict[str, Any]:
    """``{links: [{copy, origin, state}], complete}``: ``copy`` and ``origin`` are pointer rows. ``readable`` says
    whether the asker may read the realm of an id now, None when that cannot be told. A link of which either realm is
    not the asker's to read is left out; ``complete`` is False only where it could not be told."""
    may_read, links, complete = functools.cache(readable), [], True
    for realm in RealmStore().list_all(include_archived=True):
        for skill, record in copied_skills(realm.id):
            try:
                copy, origin = SkillPointer(skill, realm.id), parse_skill_pointer(str(record.get("pointer")))
            except SkillPointerError:
                continue
            if origin.realm_id is None:
                continue  # this list is of links between two realms
            # MUTATION: ask for the copy's realm alone and test_paired_account_writes' stranger hears of it
            answers = {may_read(realm.id), may_read(origin.realm_id or "")}
            if answers != {True}:
                complete = complete and False in answers
            elif (state := _link_state(copy, origin, record.get("content"))) is not None:
                links.append({"copy": skill_pointer_row(copy), "origin": skill_pointer_row(origin), "state": state.value})
    return {"links": sorted(links, key=lambda link: link["copy"]["pointer"]), "complete": complete}


def _skill_holds(pointer: SkillPointer) -> tuple[bool, str | None]:
    """Whether the skill is there, and what it holds (None when it does not read)."""
    _whole(pointer)
    resolution = resolve_skill_pointer(pointer)
    candidate = resolution.candidate
    if candidate is None or candidate.skill_dir is None:
        return resolution.status != "missing", None
    return True, skill_folder_content(candidate.skill_dir)


def _whole(pointer: SkillPointer) -> None:
    """The folder ``pointer`` leads into misses no skill that a sync cut off halfway took away."""
    from agent_runtime.realm_sync import put_back_interrupted

    if (skills := skill_pointer_folder(pointer)) is not None:
        put_back_interrupted(skills)


def _link_state(copy: SkillPointer, origin: SkillPointer, then: Any) -> LinkState | None:
    (copy_there, copy_holds), (origin_there, origin_holds) = _skill_holds(copy), _skill_holds(origin)
    if not copy_there:
        return None
    if not origin_there:
        return LinkState.ORIGIN_GONE
    if copy_holds is None or origin_holds is None:
        return LinkState.UNREADABLE
    if copy_holds == origin_holds:
        return LinkState.SAME
    if copy_holds == then:
        return LinkState.ORIGIN_CHANGED
    return LinkState.COPY_CHANGED if origin_holds == then else LinkState.BOTH_CHANGED


@dataclass(frozen=True, slots=True)
class LinkSides:
    """A link as a sync sees it: the skill it takes from and its folder, the skill it writes and its folder, and which
    of the two is the copy that carries the record."""

    pointer: SkillPointer
    source: Path
    held: SkillPointer
    target: Path
    copy: SkillPointer
    origin: SkillPointer

    def difference(self, source: list, target: list) -> dict[str, Any]:
        """``{files, diff}``: what the written side changes by, from both folders' ``tree_digest``."""
        new, old = dict(source), dict(target)
        paths = [path for path in sorted(new.keys() | old.keys()) if new.get(path) != old.get(path)]
        return {"files": len(paths), "diff": shown_diff(changed_files(self.target, self.source, paths))}


def link_sides(pointer: SkillPointer, realm_id: str) -> LinkSides:
    """The link between the skill ``pointer`` names and the realm's skill of that name, whichever is the copy.

    Refused, nothing changed: no such link (``skill_not_linked``), either skill not there (``skill_not_found``), and a
    package that may not leave its realm (``skill_stays_local``)."""
    held = SkillPointer(pointer.skill, realm_id)
    for copy, origin in ((held, pointer), (pointer, held)):
        record = dict(copied_skills(copy.realm_id or "")).get(copy.skill) or {}
        if record.get("pointer") == str(origin):
            break
    else:
        raise SkillGrantRefused(SkillGrantReason.SKILL_NOT_LINKED, "these two skills are not linked copies")
    _whole(pointer)
    _whole(held)
    source, target = package_to_share(pointer), package_to_share(held)
    refusal = share_refusal(pointer.skill, source)
    if refusal is not None:
        raise SkillGrantRefused(SkillGrantReason.SKILL_STAYS_LOCAL, refusal.message, detail=refusal.code)
    return LinkSides(pointer, source, held, target, copy, origin)


def replace_linked(sides: LinkSides, verify: Callable, source_tree: list, target_tree: list) -> None:
    """The written side holds the other's files, or what it held when anything fails (``realm_sync.swap_skill_folder``)."""
    from agent_runtime.realm_sync import swap_skill_folder

    skills = realm_skills_dir(RealmStore().get(sides.held.realm_id or ""))
    skill = sides.target.relative_to(skills).as_posix()
    # Read before the swap: what somebody writes right after it is no longer what was shown.
    persons, content = holds_the_persons_text(sides.pointer, sides.source), skill_folder_content(sides.source)
    swap_skill_folder(skills, skill, sides.source, verify_new=lambda folder: verify(folder, source_tree),
                      verify_old=lambda folder: verify(folder, target_tree))
    # MUTATION: note it as the person's whatever it was and test_a_sync_brings_one_side_in_step_and_publishes_nothing
    # asks nobody about an agent's text.
    if persons:
        note_person_saved(sides.held.realm_id or "", skill, content)
    note_skill_origin(sides.copy.realm_id or "", sides.copy.skill, sides.origin, content)

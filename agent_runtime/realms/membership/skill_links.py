"""The skills a realm holds as copies of another realm's, and how far each has moved from its origin.

A copy is linked by the origin this computer recorded when it was made (``realm_kit.note_skill_origin``: the pointer, and what
the skill held then), so a link is known only where the copy was made. A copy that is gone is no link any more.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from enum import StrEnum
from typing import Any

from agent_runtime.realm_git import skill_folder_content
from agent_runtime.realm_kit import copied_skills
from agent_runtime.skills import resolve_skill_pointer
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import SkillPointer, SkillPointerError, parse_skill_pointer, skill_pointer_row

__layer__ = "stores"
__all__ = ["LinkState", "linked_skills"]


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
            # MUTATION: ask for the copy's realm alone and test_paired_account_writes' stranger hears of it
            answers = {may_read(realm.id), may_read(origin.realm_id or "")}
            if answers != {True}:
                complete = complete and False in answers
            elif (state := _link_state(copy, origin, record.get("content"))) is not None:
                links.append({"copy": skill_pointer_row(copy), "origin": skill_pointer_row(origin), "state": state.value})
    return {"links": sorted(links, key=lambda link: link["copy"]["pointer"]), "complete": complete}


def _skill_holds(pointer: SkillPointer) -> tuple[bool, str | None]:
    """Whether the skill is there, and what it holds (None when it does not read)."""
    resolution = resolve_skill_pointer(pointer)
    candidate = resolution.candidate
    if candidate is None or candidate.skill_dir is None:
        return resolution.status != "missing", None
    return True, skill_folder_content(candidate.skill_dir)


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

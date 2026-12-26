"""The skills a realm holds as copies of the person's own or of another realm's, and how far each moved from its origin.

A copy is linked by the origin this computer recorded when it was made (``realm_kit.note_skill_origin``: the pointer, and what
the skill held then), so a link is known only where the copy was made. A copy that is gone is no link any more.
One side is brought in step with the other only on a press (:func:`replace_linked`, :func:`take_into_own`), on this
computer alone: the realm's own publish sends it. A press can also keep a difference (:func:`keep_own`): the copy's text
then counts as seen until it changes again.
"""

from __future__ import annotations

import functools
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from agent_runtime.realm_git import changed_files, realm_skills_dir, shown_diff, skill_folder_content
from agent_runtime.realm_kit import copied_skills, note_person_saved, note_skill_origin, person_saved
from agent_runtime.realms.membership.skill_share import holds_the_persons_text, package_to_share, refuse_keys
from agent_runtime.skills import (
    SkillGrantReason, SkillGrantRefused, resolve_skill_pointer, share_refusal, skill_pointer_folder,
)
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import SkillPointer, SkillPointerError, parse_skill_pointer, skill_pointer_row

__layer__ = "stores"
__all__ = [
    "LinkSides", "LinkState", "folder_difference", "keep_own", "link_sides", "linked_skills", "own_link_sides", "replace_linked",
    "swap_and_keep", "take_into_own"]


class LinkState(StrEnum):
    """What a copy and its origin hold now, against what both held when they last were the same."""

    SAME = "same"
    ORIGIN_CHANGED = "origin_changed"
    COPY_CHANGED = "copy_changed"
    BOTH_CHANGED = "both_changed"
    ORIGIN_GONE = "origin_gone"
    #: A folder does not read, or the admission scan refuses the skill.
    UNREADABLE = "unreadable"


def linked_skills(readable: Callable[[str | None], bool | None]) -> dict[str, Any]:
    """``{links: [{copy, origin, state, copy_saved_here}], complete}``: ``copy`` and ``origin`` are pointer rows, and
    ``copy_saved_here`` says that the copy holds what the person last saved in it. ``readable`` says whether the asker
    may read the realm of an id now (None: the person's own skills), None when that cannot be told. A link of which
    either side is not the asker's to read is left out; ``complete`` is False only where it could not be told."""
    may_read, links, complete = functools.cache(readable), [], True
    for realm in RealmStore().list_all(include_archived=True):
        for skill, record in copied_skills(realm.id):
            try:
                copy, origin = SkillPointer(skill, realm.id), parse_skill_pointer(str(record.get("pointer")))
            except SkillPointerError:
                continue
            # MUTATION: ask for the copy's realm alone and test_paired_account_writes' stranger hears of it
            answers = {may_read(realm.id), may_read(origin.realm_id)}
            if answers != {True}:
                complete = complete and False in answers
            elif (state := _link_state(copy, origin, record.get("content"))) is not None:
                links.append({"copy": skill_pointer_row(copy), "origin": skill_pointer_row(origin), "state": state.value,
                              "copy_saved_here": person_saved(realm.id, skill, _skill_holds(copy)[1])})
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
        """What the written side changes by, from both folders' ``tree_digest``."""
        return folder_difference(self.target, self.source, target, source)


def folder_difference(old: Path, new: Path, old_tree: list | None, new_tree: list) -> dict[str, Any]:
    """``{files, diff}`` of the folder ``old`` going to what ``new`` holds."""
    before, after = dict(old_tree or ()), dict(new_tree)
    paths = [path for path in sorted(before.keys() | after.keys()) if before.get(path) != after.get(path)]
    return {"files": len(paths), "diff": shown_diff(changed_files(old, new, paths))}


def _is_link(copy: SkillPointer, origin: SkillPointer) -> bool:
    if copy.realm_id is None:  # the person's own skill is an origin, never a copy
        return False
    return (dict(copied_skills(copy.realm_id)).get(copy.skill) or {}).get("pointer") == str(origin)


def _not_linked() -> SkillGrantRefused:
    return SkillGrantRefused(SkillGrantReason.SKILL_NOT_LINKED, "these two skills are not linked copies")


def _folder(pointer: SkillPointer) -> Path:
    _whole(pointer)
    return package_to_share(pointer)


def own_link_sides(own: SkillPointer, realm_id: str) -> LinkSides:
    """The link between the person's own skill and the realm's copy of it, as taking the copy sees it. Refused, nothing
    changed: no such link (``skill_not_linked``), and either skill not there (``skill_not_found``)."""
    copy = SkillPointer(own.skill, realm_id)
    if own.realm_id is not None or not _is_link(copy, own):
        raise _not_linked()
    return LinkSides(copy, _folder(copy), own, _folder(own), copy, own)


def link_sides(pointer: SkillPointer, realm_id: str) -> LinkSides:
    """The link between the skill ``pointer`` names and the realm's skill of that name, whichever is the copy.

    Refused, nothing changed: no such link (``skill_not_linked``), either skill not there (``skill_not_found``), and a
    package that may not leave its realm (``skill_stays_local``)."""
    held = SkillPointer(pointer.skill, realm_id)
    for copy, origin in ((held, pointer), (pointer, held)):
        if _is_link(copy, origin):
            break
    else:
        raise _not_linked()
    source, target = _folder(pointer), _folder(held)
    refusal = share_refusal(pointer.skill, source)
    if refusal is not None:
        raise SkillGrantRefused(SkillGrantReason.SKILL_STAYS_LOCAL, refusal.message, detail=refusal.code)
    refuse_keys(pointer.skill, source, realm_id)
    return LinkSides(pointer, source, held, target, copy, origin)


def replace_linked(sides: LinkSides, verify: Callable, source_tree: list, target_tree: list) -> None:
    """The written side holds the other's files, or what it held when anything fails (``realm_sync.swap_skill_folder``)."""
    from agent_runtime.realm_sync import swap_skill_folder

    skills = realm_skills_dir(RealmStore().get(sides.held.realm_id or ""))
    skill = sides.target.relative_to(skills).as_posix()
    # Read before the swap: what somebody writes right after it is no longer what was shown.
    persons = sides.pointer.realm_id is None or holds_the_persons_text(sides.pointer, sides.source)
    content = skill_folder_content(sides.source)
    swap_skill_folder(skills, skill, sides.source, verify_new=lambda folder: verify(folder, source_tree),
                      verify_old=lambda folder: verify(folder, target_tree))
    # MUTATION: note it as the person's whatever it was and test_a_sync_brings_one_side_in_step_and_publishes_nothing
    # asks nobody about an agent's text.
    if persons:
        note_person_saved(sides.held.realm_id or "", skill, content)
    note_skill_origin(sides.copy.realm_id or "", sides.copy.skill, sides.origin, content)


def take_into_own(sides: LinkSides, verify: Callable, source_tree: list, target_tree: list) -> str:
    """The person's own skill holds what the realm's copy holds. Answers where the archive keeps what it held before,
    which is told with what pulls replaced (``realm_sync.kept_skills``) and can be put back as they can."""
    from agent_runtime.realm_sync import tell_kept

    skills, content = skill_pointer_folder(sides.held), skill_folder_content(sides.source)
    place = sides.target.relative_to(skills).as_posix()
    kept = swap_and_keep(skills, place, sides.source, verify, source_tree, target_tree)
    note_skill_origin(sides.copy.realm_id or "", sides.copy.skill, sides.origin, content)
    tell_kept(sides.copy.realm_id or "", place, kept, own=True)
    return kept


def swap_and_keep(skills: Path, place: str, source: Path, verify: Callable, source_tree: list, target_tree: list) -> str:
    """The skill at ``place`` in the folder ``skills`` holds what ``source`` holds; what it held goes to the archive,
    where the answer says."""
    from agent_runtime.realm_sync import swap_skill_folder
    from agent_runtime.skills import keep_skill

    kept = []

    def archive(folder: Path) -> None:
        verify(folder, target_tree)
        with tempfile.TemporaryDirectory(prefix="own-skill-") as tmp:  # a copy: the folder comes back when the swap fails
            # MUTATION: archive nothing and test_the_realms_changed_copy_is_taken_or_not finds the replaced words nowhere.
            kept.append(keep_skill(Path(shutil.copytree(folder, Path(tmp, "skill"), symlinks=True)), place))

    swap_skill_folder(skills, place, source, verify_new=lambda folder: verify(folder, source_tree), verify_old=archive)
    return kept[0]


def keep_own(sides: LinkSides) -> None:
    """Both skills stay as they are, and the copy's present text counts as seen: it is told of again once it changes."""
    note_skill_origin(sides.copy.realm_id or "", sides.copy.skill, sides.origin, skill_folder_content(sides.source))

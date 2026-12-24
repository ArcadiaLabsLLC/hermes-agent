"""A realm's folder skills: read what the realm's skills folder holds, and share a skill into it.

Sharing moves the skill's folder from this machine's shared skills folder into the realm's skills folder
(``realm_sync.realm_skills_dir``) and repoints every pointer that named it: each workspace's list here (this
feature owns workspace lists) and every agent's through the ``repoint_agents`` callable its caller hands in
(the agents feature depends on this one, never the other way). The moved folder is an uncommitted change in the
realm's clone; the realm's next publish commits it (row
``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``, slice 3).

A skill that already lives in a realm is copied instead (owner ruling 2026-12-20: a realm owns its folder and its
members differ): the first realm keeps its folder, every pointer stays, and this computer records where the copy came
from (``realm_kit.note_skill_origin``). The record is not published: it would tell one realm's members of the other.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from contextlib import contextmanager
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_runtime.skills import cached_skill_frontmatter
from agent_runtime.skills import resolve_skill_pointer, skill_pointer_folder
from agent_runtime.skills import share_refusal
from agent_runtime.skills import SkillGrantReason, SkillGrantRefused
from agent_runtime.skills import iter_skill_packages
from agent_runtime.realm_git import skill_folder_content
from agent_runtime.realm_kit import note_person_saved, note_skill_origin, person_saved
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.vocabulary import NotFound, Realm, SkillPointer, SkillPointerError, skill_pointer_row

__layer__ = "stores"


@dataclass(frozen=True, slots=True)
class SkillShared:
    """A shared skill: where its pointers pointed and point now, and how many records were repointed."""

    old: SkillPointer
    new: SkillPointer
    agents_repointed: int
    workspaces_repointed: int


def repointed_skill_list(entries: Iterable[str], old: SkillPointer, new: SkillPointer) -> list[str] | None:
    """A stored skill list with ``old``'s text replaced by ``new``'s where it stood, ``new`` kept once; None when
    ``old`` is not on it (nothing to write)."""
    entries = list(entries)
    if str(old) not in entries:
        return None
    result: list[str] = []
    for entry in entries:
        text = str(new) if entry == str(old) else entry
        if text == str(new) and text in result:
            continue
        result.append(text)
    return result


def _realm_or_refused(realm_id: str) -> Realm:
    try:
        return RealmStore().get(str(realm_id or ""))
    except (NotFound, ValueError):
        raise SkillGrantRefused(SkillGrantReason.REALM_NOT_FOUND, f"no such realm: {realm_id!r}") from None


def realm_folder_skills(realm_id: str) -> list[dict[str, Any]]:
    """Every skill package in the realm's skills folder, by name: its pointer row, its frontmatter description and
    ``changed`` (the realm's clone holds an uncommitted change to it, which the next publish commits). An unknown
    realm is ``realm_not_found``; a realm this machine holds no clone of has no folder skills."""
    # Realm sync's door, read at call time: realm sync imports this feature, so never at import.
    from agent_runtime.realm_sync import skill_store_drift_items
    from agent_runtime.realm_git import is_skill_folder_junk, realm_has_clone, realm_skills_dir

    realm = _realm_or_refused(realm_id)
    if not realm_has_clone(realm):
        return []
    # MUTATION: answer an empty set here and test_the_realm_folder_read_lists_each_skill_with_its_pointer_and_change
    # reddens.
    changed = {item.item_key for item in skill_store_drift_items(realm.id)}
    rows: list[dict[str, Any]] = []
    for slug, package_dir in iter_skill_packages(realm_skills_dir(realm)):
        if is_skill_folder_junk(slug.split("/")):
            continue
        try:
            pointer = SkillPointer(slug.rsplit("/", 1)[-1], realm.id)
        except SkillPointerError:
            continue
        description = cached_skill_frontmatter(package_dir / "SKILL.md").get("description")
        rows.append({**skill_pointer_row(pointer), "description": str(description or ""),
                     "changed": slug in changed})
    return rows


def package_to_share(pointer: SkillPointer) -> Path:
    """The folder of the skill ``pointer`` names, or ``skill_not_found``."""
    resolution = resolve_skill_pointer(pointer)
    candidate = resolution.candidate
    if candidate is None or candidate.skill_dir is None:
        raise SkillGrantRefused(SkillGrantReason.SKILL_NOT_FOUND,
                                f"no skill package at {str(pointer)!r} on this machine")
    return candidate.skill_dir


def _repoint_workspaces(old: SkillPointer, new: SkillPointer) -> int:
    store, changed = WorkspaceStore(), 0
    for workspace in store.list_all(include_archived=True):
        skills = repointed_skill_list(workspace.skills or (), old, new)
        if skills is not None:
            workspace.skills = skills
            store.save(workspace)
            changed += 1
    return changed


def skill_share_plan(pointer: SkillPointer, realm_id: str):
    """Where the skill ``pointer`` names lies, where it goes in the realm's skills folder, and its pointer there.

    Refused, nothing changed: an unknown realm
    (``realm_not_found``), a realm with no clone on this machine (``realm_not_cloned``), no such package
    (``skill_not_found``), a package that may not leave this machine (``skill_stays_local``, the share check's
    code in ``detail``), a name the realm's folder already holds (``skill_name_taken``)."""
    from agent_runtime.realm_git import realm_has_clone

    realm = _realm_or_refused(realm_id)
    if not realm_has_clone(realm):
        raise SkillGrantRefused(SkillGrantReason.REALM_NOT_CLONED,
                                f"this machine holds no clone of realm {realm.id!r}; pull it first")
    source = package_to_share(pointer)
    # MUTATION: skip this check and test_a_package_holding_a_secret_stays_on_this_machine reddens.
    refusal = share_refusal(pointer.skill, source)
    if refusal is not None:
        raise SkillGrantRefused(SkillGrantReason.SKILL_STAYS_LOCAL, refusal.message, detail=refusal.code)
    new = SkillPointer(pointer.skill, realm.id)
    folder = skill_pointer_folder(new)
    destination = folder / pointer.skill
    # MUTATION: skip this check and test_a_name_the_realm_folder_holds_is_not_shared_over reddens.
    if destination.exists() or resolve_skill_pointer(new).status != "missing":
        raise SkillGrantRefused(SkillGrantReason.SKILL_NAME_TAKEN,
                                f"realm {realm.id!r} already holds a skill named {pointer.skill!r}")
    return source, destination, new


@contextmanager
def _staged_package(source, destination, verify, *, keep_source=False):
    """The old package stays in place until its replacement and every repoint are verified; a copy's always does."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".sharing-"))
    retired = source.with_name(directory.name)
    cleanup = [directory]
    try:
        staged = directory / "package"
        shutil.copytree(source, staged, symlinks=True)
        verify(staged)
        verify(source)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError
        staged.rename(destination)
        try:
            yield
            verify(destination)
            verify(source)
            if not keep_source:
                source.rename(retired)
                cleanup.append(retired)
        except Exception:
            verify(destination)
            destination.rename(staged)
            raise
    finally:
        # Once the source is retired, pointer rollback would orphan the live package.
        for scratch in cleanup:
            try:
                shutil.rmtree(scratch)
            except OSError:
                logging.getLogger(__name__).warning("Skill share cleanup pending for %s", scratch.name)


def share_skill_into_realm(pointer: SkillPointer, realm_id: str, *, repoint_agents: Callable, verify: Callable,
                           expected_counts: tuple[int, int]) -> SkillShared:
    source, destination, new = skill_share_plan(pointer, realm_id)
    with _staged_package(source, destination, verify):
        workspaces = _repoint_workspaces(pointer, new)
        # MUTATION: skip this call and test_sharing_a_local_skill_moves_it_and_every_agent_pointing_at_it_follows
        # reddens.
        agents = repoint_agents(pointer, new)
        if (agents, workspaces) != expected_counts:
            raise ValueError("The reviewed references changed")
    note_person_saved(realm_id, destination.name, skill_folder_content(destination))
    return SkillShared(pointer, new, agents, workspaces)


def as_published(pointer: SkillPointer, package: Path) -> bool:
    """Whether the realm skill in ``package`` is as its realm's last version holds it (the drift walk's answer)."""
    from agent_runtime.realm_git import realm_skills_dir
    from agent_runtime.realm_sync import skill_store_drift_items

    realm = _realm_or_refused(pointer.realm_id or "")
    slug = package.relative_to(realm_skills_dir(realm)).as_posix()
    return all(item.item_key != slug for item in skill_store_drift_items(realm.id))


def holds_the_persons_text(pointer: SkillPointer, package: Path) -> bool:
    """Whether the realm skill in ``package`` is as it was published, or as the person last saved it."""
    from agent_runtime.realm_git import realm_skills_dir

    realm = _realm_or_refused(pointer.realm_id or "")
    return as_published(pointer, package) or person_saved(
        realm.id, package.relative_to(realm_skills_dir(realm)).as_posix(), skill_folder_content(package))


def copy_skill_into_realm(pointer: SkillPointer, realm_id: str, *, verify: Callable) -> SkillShared:
    """The skill ``pointer`` names in one realm becomes the other realm's own too, and every pointer stays."""
    source, destination, new = skill_share_plan(pointer, realm_id)
    persons = holds_the_persons_text(pointer, source)
    with _staged_package(source, destination, verify, keep_source=True):
        content = skill_folder_content(destination)
    # MUTATION: note it as the person's whatever it was and test_an_agents_unpublished_change_is_not_published_by_a_copy
    # reddens.
    if persons:
        note_person_saved(realm_id, destination.name, content)
    note_skill_origin(realm_id, destination.name, pointer, content)
    return SkillShared(pointer, new, 0, 0)


__all__ = ["SkillShared", "as_published", "copy_skill_into_realm", "holds_the_persons_text", "package_to_share", "realm_folder_skills", "repointed_skill_list", "share_skill_into_realm", "skill_share_plan"]

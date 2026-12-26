"""A realm's folder skills: read what the realm's skills folder holds, and share a skill into it.

Sharing copies the skill's folder into the realm's skills folder (``realm_sync.realm_skills_dir``), whether it was the
person's own or another realm's; the skill it came from is never touched (owner rulings 2026-12-20 and 2026-12-25). This
computer records where the copy came from (``realm_kit.note_skill_origin``); the record is not published, since it would
tell one realm's members of the other. The copy is an uncommitted change in the realm's clone, which its next publish
commits. Who then points at the copy is the caller's plan (``skill_repoint``).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from contextlib import contextmanager
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from agent_runtime.skills import cached_skill_frontmatter
from agent_runtime.skills import resolve_skill_pointer, skill_pointer_folder
from agent_runtime.skills import share_refusal
from agent_runtime.skills import SkillGrantReason, SkillGrantRefused
from agent_runtime.skills import iter_skill_packages
from agent_runtime.realm_git import LookedFiles, file_mark, skill_folder_content
from agent_runtime.realm_kit import note_person_saved, note_skill_origin, person_saved
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import NotFound, Realm, SkillPointer, SkillPointerError, skill_pointer_row

__layer__ = "stores"

#: How many files a refusal names.
_SHOWN = 20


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


def refuse_keys(skill: str, package: Path, realm_id: str) -> None:
    """Refuse (``skill_stays_local``) a package whose files look like they hold a password or a key, naming each with its
    line, but for those the person looked at for this realm. ``contents`` marks each file as it is now, but none that is
    refused for its name."""
    from agent_runtime.realm_kit import file_contains_secret_assignment, file_key_line, path_refusal

    looked, found, lines, contents = LookedFiles(realm_id), [], {}, {}
    for path in sorted(item for item in package.rglob("*") if item.is_file()):
        rel = path.relative_to(package).as_posix()
        if path_refusal(f"{skill}/{rel}") is not None:
            found.append(rel)
            continue
        line = file_key_line(path)
        # A publish and a member's pull ask this too, so it is asked here first.
        if line is None and not file_contains_secret_assignment(path):
            continue
        if looked.lets(data := path.read_bytes(), leaving=True):
            continue
        found.append(rel)
        contents[rel] = file_mark(data)
        if line is not None:
            lines[rel] = line
    if not found:
        return
    shown = found[:_SHOWN]
    named = ", ".join(f"{rel} (line {lines[rel]})" if rel in lines else rel for rel in shown)
    raise SkillGrantRefused(
        SkillGrantReason.SKILL_STAYS_LOCAL,
        f"{skill!r} cannot go to a realm: {named} {'looks like it holds' if len(found) == 1 else 'look like they hold'} a "
        "password or a key.", detail="package_refused",
        safe_details={"paths": shown, "lines": {rel: lines[rel] for rel in shown if rel in lines},
                      "contents": {rel: contents[rel] for rel in shown if rel in contents}})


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
    # MUTATION: skip this and test_a_package_with_a_key_is_not_shared_and_names_the_line reddens.
    refuse_keys(pointer.skill, source, realm.id)
    new = SkillPointer(pointer.skill, realm.id)
    folder = skill_pointer_folder(new)
    destination = folder / pointer.skill
    # MUTATION: skip this check and test_a_name_the_realm_folder_holds_is_not_shared_over reddens.
    if destination.exists() or resolve_skill_pointer(new).status != "missing":
        raise SkillGrantRefused(SkillGrantReason.SKILL_NAME_TAKEN,
                                f"realm {realm.id!r} already holds a skill named {pointer.skill!r}")
    return source, destination, new


@contextmanager
def staged_package(source, destination, verify):
    """The copy stands under its name only once it is verified, and goes again when what follows fails."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".sharing-"))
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
        except Exception:
            destination.rename(staged)
            raise
    finally:
        try:
            shutil.rmtree(directory)
        except OSError:
            logging.getLogger(__name__).warning("Skill share cleanup pending for %s", directory.name)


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


def share_skill_into_realm(pointer: SkillPointer, realm_id: str, *, repoint: Callable[[], None], verify: Callable) -> SkillPointer:
    """The skill ``pointer`` names becomes the realm's own too, linked to where it came from. ``repoint`` runs once the
    copy stands."""
    source, destination, new = skill_share_plan(pointer, realm_id)
    persons = pointer.realm_id is None or holds_the_persons_text(pointer, source)
    with staged_package(source, destination, verify):
        content = skill_folder_content(destination)
        repoint()
    # MUTATION: note it as the person's whatever it was and test_an_agents_unpublished_change_is_not_published_by_a_copy
    # reddens.
    if persons:
        note_person_saved(realm_id, destination.name, content)
    note_skill_origin(realm_id, destination.name, pointer, content)
    return new


__all__ = ["as_published", "holds_the_persons_text", "package_to_share", "realm_folder_skills", "refuse_keys", "repointed_skill_list", "share_skill_into_realm", "skill_share_plan", "staged_package"]

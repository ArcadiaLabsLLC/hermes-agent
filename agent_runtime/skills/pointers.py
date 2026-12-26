"""Which folder a skill pointer names, and the skill it resolves to there.

``local/<skill>`` is this machine's shared skills folder; ``realm/<realm>/<skill>`` is that realm's synced
folder, found by realm sync's own location rule (``realm_skills_dir``), never a second path rule here. A
pointer is resolved in its one folder only, so a local and a realm skill with one name never collide
(row ``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``, owner ruling 2026-12-11).

A realm's folder is written by other members' publishes, so a realm package is admitted here, at resolution:
one the realm-sync admission scan refuses (:func:`agent_runtime.realm_kit.sync_admission.refuse_package`: a secret or a
forbidden path among its files) resolves ``refused`` and no agent loads it, and so does a bare ``<name>.md``
file there (the realm folder holds packages only).
"""

from __future__ import annotations

import contextvars
import logging
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from agent_runtime.skills.content_hash import skill_package_content_hash
from agent_runtime.skills.policy import skill_runtime_compatibility
from agent_runtime.skills.resolution import SkillResolution, pointer_lookup_scope, resolve_skill_unscoped
from agent_runtime.skills.root_registry import clear_root_registry_cache, last_registry, skill_root_registry, unchanged_since
from agent_runtime.skills.scan import resolved_path
from agent_runtime.vocabulary import NotFound, SkillPointer, SkillPointerError, parse_skill_pointer, register_process_state

if TYPE_CHECKING:
    from agent_runtime.realm_kit import Refusal

__layer__ = "stores"

logger = logging.getLogger(__name__)

#: The realm and content hash of each skill package the admission scan let pass. One per process on purpose: the
#: scan reads every file of the package, and a pointer resolves on every turn that loads it (and the skills
#: inventory checks every shared package Share could move); the key is the package's content, so an edit or a
#: pull that changes it misses and is scanned again. (The content hash leaves out dot-prefixed and excluded
#: files, which no agent loads and a publish never commits.) Cleared whole when it reaches
#: ``_ADMISSION_CACHE_MAX``.
_ADMISSION_CACHE: set[str] = set()

_ADMISSION_CACHE_MAX = 1024


def clear_admission_cache() -> None:
    """Forget every package let pass; the next resolution scans again."""
    _ADMISSION_CACHE.clear()


register_process_state(__name__, clear_admission_cache, holds=("_ADMISSION_CACHE",))


def skill_pointer_folder(pointer: SkillPointer) -> Path | None:
    """The folder ``pointer`` names on this machine; None when it names a realm this machine does not know."""
    if pointer.realm_id is None:
        from agent_runtime import install_roots  # read through the door each call (the shared folder may move)

        return install_roots.get_shared_skills_dir()
    # Imported here: a stored list's pointers are read (``skill_pointers``) on paths that never open a realm.
    from agent_runtime.realm_git import realm_skills_dir
    from agent_runtime.store import RealmStore

    try:
        realm = RealmStore().get(pointer.realm_id)
    except NotFound:
        return None
    return realm_skills_dir(realm)


def package_admission_refusal(skill: str, package_dir: Path, realm_id: str | None = None) -> "Refusal | None":
    """The realm-sync admission scan's refusal of the skill package ``package_dir`` (a secret or a forbidden path
    among its files), or None; only that None is remembered, by the package's content hash. In the realm ``realm_id`` a file a member looked at
    and said holds no secret is none."""
    content = f"{realm_id or ''}/{skill_package_content_hash(package_dir, package_dir / 'SKILL.md')}"
    if content in _ADMISSION_CACHE:
        return None
    from agent_runtime.realm_kit import refuse_package

    refusal = refuse_package(skill, package_dir, _looked_at(realm_id) if realm_id else None)
    if refusal is not None:
        # MUTATION: remember it and test_a_name_no_realm_takes_is_answered_before_any_content reddens.
        return refusal  # the person may take the file out, or look at it, and share at once
    if len(_ADMISSION_CACHE) >= _ADMISSION_CACHE_MAX:
        _ADMISSION_CACHE.clear()
    _ADMISSION_CACHE.add(content)
    return None


def _looked_at(realm_id: str) -> Callable[[bytes], bool]:
    """Whether a member said a file with these bytes holds no secret, asked only about a file that looks like it does."""
    from agent_runtime.realm_git import LookedFiles, realm_skills_dir
    from agent_runtime.store import RealmStore

    def looked(data: bytes) -> bool:
        return LookedFiles(realm_id, subtree=realm_skills_dir(RealmStore().get(realm_id)).parent).lets(data, leaving=False)

    return looked


def _where_last_found(pointer: SkillPointer, folder: Path) -> SkillResolution | None:
    """The pointer's skill as ``folder``'s last walk found it, when its file is there unchanged; else None, and the
    folder is walked. What this can miss, a second skill of the same name, the walk after the turn finds."""
    registry = last_registry(folder)
    if registry is None:
        return None
    found = resolve_skill_unscoped(
        pointer.skill, roots=[folder], _root_registries={str(resolved_path(folder)): registry})
    # MUTATION: skip ``unchanged_since`` and test_a_changed_skill_is_seen_by_the_next_message reddens.
    return found if found.candidate is not None and unchanged_since(registry, found.candidate.skill_md) else None


def walk_pointed_folders() -> threading.Thread:
    """After a turn: walk the folders its pointers name once, so the next turn knows what came and went. Beside the
    turn, on a thread of its own that ends with the walk: 1,150 skills take about 40 ms, 5,000 about 160."""
    walk = threading.Thread(target=contextvars.copy_context().run, args=(_walk_pointed_folders,),
                            name="skill-folders-after-turn", daemon=True)
    walk.start()
    return walk


def _walk_pointed_folders() -> None:
    try:
        for folder in {skill_pointer_folder(pointer) for pointer in current_skill_pointers()} - {None}:
            skill_root_registry(folder)
    except Exception:  # the turn is answered; the next one walks before it goes
        clear_root_registry_cache()
        logger.warning("the skill folders could not be walked after the turn", exc_info=True)


def resolve_skill_pointer(
    pointer: SkillPointer, *, _root_registries: dict | None = None, for_turn: bool = False,
) -> SkillResolution:
    """The skill ``pointer`` names, looked up in its own folder alone: ``missing`` for an unknown realm,
    ``refused`` for a realm package the admission scan refuses. ``_root_registries`` is a caller's shared
    per-root registry map (one walk per folder across many pointers). ``for_turn``: a message is waiting, so a skill
    that is where the last walk found it, unchanged, needs no walk."""
    folder = skill_pointer_folder(pointer)
    if folder is None:
        return SkillResolution(str(pointer), "missing", ())
    resolution = (_where_last_found(pointer, folder) if for_turn else None) or resolve_skill_unscoped(
        pointer.skill, roots=[folder], _root_registries=_root_registries)
    candidate = resolution.candidate
    if pointer.realm_id is not None and candidate is not None:
        # A realm's skills folder holds packages only (its publish, pull, status and drift all count folders), so
        # a bare ``<name>.md`` file there is no realm skill: it never passed the package scan and does not load.
        # MUTATION: answer ``resolution`` here and test_a_flat_realm_skill_file_does_not_resolve reddens.
        if candidate.skill_dir is None:
            return SkillResolution(str(pointer), "refused", ())
        # MUTATION: drop this gate and test_a_realm_pointer_to_a_package_holding_a_secret_does_not_resolve reddens.
        refusal = package_admission_refusal(pointer.skill, candidate.skill_dir, pointer.realm_id)
        if refusal is not None:
            logger.warning("realm skill package refused at resolution: %s (%s)", pointer.skill, refusal.code)
            return SkillResolution(str(pointer), "refused", ())
    return resolution


def skill_pointers(entries: Iterable[object] | None) -> tuple[SkillPointer, ...]:
    """The pointers in a stored skill list, in order, each once. An entry that is not pointer text (a bare
    name from before pointers) is dropped, never guessed: it stops resolving and the user re-assigns it
    (owner ruling 2026-12-11: no converter for old lists)."""
    found: dict[SkillPointer, None] = {}
    for entry in entries or ():
        if isinstance(entry, SkillPointer):
            found.setdefault(entry, None)
            continue
        try:
            found.setdefault(parse_skill_pointer(str(entry)), None)
        except SkillPointerError:
            # MUTATION: read the entry as local/<entry> here and test_a_bare_name_on_a_persona_list_no_longer_loads
            # reddens.
            continue
    return tuple(found)


#: The pointers of the agent whose turn is running: a name one of them points at resolves in its folder.
_TURN_POINTERS: ContextVar[tuple[SkillPointer, ...]] = ContextVar("skill_turn_pointers", default=())


@contextmanager
def skill_pointer_scope(pointers: Iterable[SkillPointer]) -> Iterator[tuple[SkillPointer, ...]]:
    """Bind the running agent's skill pointers: inside, ``resolve_skill`` resolves a pointed name in the folder
    its pointer names, and a name two of them point at is a collision."""
    bound = skill_pointers(pointers)
    token = _TURN_POINTERS.set(bound)
    try:
        with pointer_lookup_scope(pointed_skill_resolution):
            yield bound
    finally:
        _TURN_POINTERS.reset(token)


def current_skill_pointers() -> tuple[SkillPointer, ...]:
    """The pointers bound by the innermost :func:`skill_pointer_scope`; empty outside one."""
    return _TURN_POINTERS.get()


def pointed_skill_resolution(name: str) -> SkillResolution | None:
    """Resolve the exact pointer in scope, or leave an unpointed name to the normal catalog."""
    """The scope's answer for ``name``: None when no bound pointer names it (it resolves as before)."""
    pointed = [pointer for pointer in _TURN_POINTERS.get() if pointer.skill == name]
    if not pointed:
        return None
    if len(pointed) > 1:
        candidates = tuple(c for pointer in pointed for c in resolve_skill_pointer(pointer, for_turn=True).candidates)
        return SkillResolution(name, "collision", candidates)
    resolution = resolve_skill_pointer(pointed[0], for_turn=True)
    return SkillResolution(name, resolution.status, resolution.candidates)



class PointedPackage(NamedTuple):
    """The one package a write to a name of the running agent's reaches. ``package`` is None where two of its pointers
    share the name or nothing is there. ``writable`` is False for a package no turn loads (a refused one), and for a
    shared one that holds a link: another member made it, and a write would follow it out of the package."""

    package: Path | None
    shared: bool
    writable: bool


def pointed_package(name: str) -> PointedPackage | None:
    """The package the running agent means by ``name``: the one it reads. None when none of its pointers names it."""
    pointed = [pointer for pointer in current_skill_pointers() if pointer.skill == name]
    if not pointed:
        return None
    shared = any(pointer.realm_id is not None for pointer in pointed)
    folder = skill_pointer_folder(pointed[0]) if len(pointed) == 1 else None
    if folder is None:
        return PointedPackage(None, shared, False)
    # Not through the admission scan: a write that is taken back must find the package it broke.
    found = resolve_skill_unscoped(name, roots=[folder]).candidate
    package = found.skill_dir if found is not None else None
    if package is None or resolve_skill_pointer(pointed[0]).candidate is None:
        return PointedPackage(package, shared, False)
    return PointedPackage(package, shared, not shared or not any(
        path.is_symlink() for path in (package, *package.rglob("*"))))


__all__ = [
    "PointedPackage", "clear_admission_cache", "current_skill_pointers", "package_admission_refusal", "pointed_package",
    "required_preload_skill_ids",
    "resolve_skill_pointer", "skill_pointer_folder",
    "skill_pointer_scope", "skill_pointers", "walk_pointed_folders",
]


def required_preload_skill_ids(
    identifiers: list[str],
    *,
    surface: str,
    root_node_mode: bool = False,
) -> list[str]:
    """Return the names of the assigned skills whose resolved policy requires model loading.

    ``identifiers`` is a stored skill list: each entry a pointer (``local/<skill>``, ``realm/<realm>/<skill>``),
    resolved in the folder it names; an entry that is not a pointer (a bare name) is dropped, never guessed.
    """

    required: list[str] = []
    for pointer in skill_pointers(identifiers):
        resolution = resolve_skill_pointer(pointer, for_turn=True)
        compatibility = skill_runtime_compatibility(
            resolution.candidate,
            surface=surface,
            root_node_mode=root_node_mode,
        )
        if (
            resolution.status == "resolved"
            and compatibility.get("compatible")
            and compatibility.get("load_policy") == "required_preload"
            and pointer.skill not in required
        ):
            required.append(pointer.skill)
    return required

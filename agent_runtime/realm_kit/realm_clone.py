"""Where a realm's synced clone is on this machine, and its skills folder: the reads other features make of the clone.

Split out of realm sync's ``sync_repo`` (which makes and keeps the clone) so skills, workspaces and the sync engine
read where the clone is without importing a sync verb. ``_review_checkout`` is the private review copy a realm
preview runs in (``realm_sync.preview``): one ContextVar, read here, set there.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextvars import ContextVar
from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit.git_program import _looks_like_remote
from agent_runtime.realm_kit.realm_locations import realm_sync_clone_dir
from agent_runtime.vocabulary import Realm

__layer__ = "stores"
__all__ = [
    "_realm_subtree",
    "_review_checkout",
    "is_skill_folder_junk",
    "realm_has_clone",
    "realm_skills_dir",
    "sync_repo_path",
]


_review_checkout = ContextVar("realm_review_checkout", default=None)


def sync_repo_path(realm: Realm) -> Path:
    """The realm's OWN clone (RT-REALM-SYNC-ONE-CLONE-PER-REALM), or the member's pinned local-path repo. A read:
    it moves nothing. A clone left at the retired shared location (``realm_sync/<server or "local">``) is not
    looked at: the realm clones fresh."""

    review = _review_checkout.get()
    if review and review[0] == realm.id:
        return review[1]
    ref = str(realm.sync_manifest_ref or "").strip()
    if ref and not _looks_like_remote(ref):
        return Path(ref).expanduser()
    return realm_sync_clone_dir(realm.id)


def _realm_subtree(repo: Path, realm_id: str) -> Path:
    return repo / "realms" / roots.safe_path_token(realm_id)


def realm_skills_dir(realm: Realm) -> Path:
    """The realm's skills folder on this machine, inside its synced clone (``<subtree>/skills``): a
    ``realm/<realm>/<skill>`` pointer resolves here (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES).
    A read: it finds the clone through :func:`sync_repo_path` and moves nothing."""

    return _realm_subtree(sync_repo_path(realm), realm.id) / "skills"


def realm_has_clone(realm: Realm) -> bool:
    """Does this machine hold the realm's synced clone (the repository its skills folder lives in)? A read: it
    finds the clone through :func:`sync_repo_path` and moves nothing."""

    return (sync_repo_path(realm) / ".git").exists()


def is_skill_folder_junk(rel_parts: Sequence[str]) -> bool:
    """Is a path in a realm's skills folder (its parts below ``skills/``) junk that never publishes: a dot-prefixed
    part or one of ``agent.skill_utils.EXCLUDED_SKILL_DIRS`` (``__pycache__``, ``node_modules``, ``.venv`` …),
    the same names a skill package's hash and listings leave out."""

    from agent.skill_utils import EXCLUDED_SKILL_DIRS

    return any(part.startswith(".") or part in EXCLUDED_SKILL_DIRS for part in rel_parts)

"""The QA provider pool: the head home every QA namespace in one QA folder signs its providers in at.

Owner ruling 2026-11-06 (row ``RT-QA-SHARED-PROVIDER-POOL``); read by the CLI's namespace pre-parse
(``namespace_bootstrap.env_updates``), which binds the pool's head home as this process's shared-auth home.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from agent_runtime.install_roots import (
    KIND_PROFILE,
    LAUNCHER_ENV,
    ORIGIN_LAUNCHER_PROFILE,
    QA_POOL_DIR_ENV,
    QA_POOL_ENV,
    QA_PREFIX,
    Layout,
    NamespaceRefused,
    Reason,
    ensure_manifest,
    is_inside,
    launcher_spawned,
    namespace_kind,
    validate_id,
)

__all__ = ["qa_provider_pool_home"]


def qa_provider_pool_home(item: Layout, env: Mapping[str, str]) -> Path | None:
    """The head home of the QA provider pool *item* shares, or ``None`` (RT-QA-SHARED-PROVIDER-POOL).

    Owner ruling 2026-11-06: every QA lane runs its own namespace, and every QA namespace in ONE QA
    folder shares ONE provider credential pool, so a provider signed in once serves every lane. The
    pool is a sibling QA namespace NAMED by id in :data:`QA_POOL_ENV` (never a path): its head home
    becomes this process's shared-auth home (:data:`AUTH_HOME_ENV`), the binding persona profiles
    already share their head's store through (``agent_runtime/providers/credentials.py``). One
    ``auth.json`` and its one ``auth.lock`` then serve every lane, so a token refresh stays
    single-writer across them (``hermes_cli/auth.py::_auth_store_lock``).

    QA-only, refused otherwise: this namespace and the pool must both be QA namespaces
    (:data:`QA_PREFIX`), the process launcher-spawned, and the folder they share must hold no account
    namespace — a folder with one is the owner's data root, which a QA pool never reads or writes. An
    id is resolved in this namespace's own folder, so the pool can never name the base root (``base``
    is reserved) or ``~/.hermes``. A namespace the launcher moved out of the pool's folder names that
    folder in :data:`QA_POOL_DIR_ENV` (RT-QA-POOL-FOLLOWS-MOVED-NAMESPACE): absolute, never containing
    or inside the base root, and admitted like the id — QA namespaces only, launcher-spawned, a folder
    holding no account namespace. Unset, or naming this namespace itself: ``None``,
    nothing read. An admitted pool is initialized through the same manifest lifecycle as the lane,
    so its first launch already shares the provider store. Existing credentials are never reseeded.
    """
    raw = str(env.get(QA_POOL_ENV) or "").strip()
    if not raw:
        return None
    pool_id = validate_id(raw)
    if pool_id == item.id:
        return None
    pool_dir = _qa_pool_dir(item, env)
    # MUTATION: drop the `item.id` half and test_qa_provider_pool's "a non-QA namespace may not join
    # the pool" reddens.
    if not (item.id.startswith(QA_PREFIX) and pool_id.startswith(QA_PREFIX)):
        raise NamespaceRefused(
            Reason.QA_POOL_REFUSED,
            f"{QA_POOL_ENV}={pool_id!r} in namespace {item.id!r}: only QA namespaces ({QA_PREFIX}*) share a pool")
    if not launcher_spawned(env):
        raise NamespaceRefused(Reason.QA_POOL_REFUSED, f"{QA_POOL_ENV} is a launcher hand-off ({LAUNCHER_ENV}=1)")
    # MUTATION: drop this check and test_qa_provider_pool's "a folder holding an account namespace is
    # the owner's: no pool" reddens.
    # MUTATION: check only `item.namespaces_dir` and test_qa_provider_pool's "a named pool folder holding
    # an account namespace is the owner's" reddens.
    for folder in dict.fromkeys((item.namespaces_dir, pool_dir)):
        try:
            owner = sorted(entry.name for entry in os.scandir(folder)
                           if entry.is_dir() and namespace_kind(entry.name) != KIND_PROFILE)
        except FileNotFoundError:
            owner = []
        if owner:
            raise NamespaceRefused(
                Reason.QA_POOL_REFUSED,
                f"{folder} holds account namespace {owner[0]!r}: it is the owner's data root, "
                "and a QA provider pool lives only in a QA folder")
    pool = Layout(pool_id, item.base_root, pool_dir, pool_dir / pool_id)
    ensure_manifest(pool, ORIGIN_LAUNCHER_PROFILE)
    return pool.head_home


def _qa_pool_dir(item: Layout, env: Mapping[str, str]) -> Path:
    """The folder the QA pool namespace lives in: :data:`QA_POOL_DIR_ENV`, else *item*'s own folder."""
    raw = str(env.get(QA_POOL_DIR_ENV) or "").strip()
    if not raw:
        return item.namespaces_dir
    folder = Path(raw).expanduser()
    if not folder.is_absolute():
        raise NamespaceRefused(Reason.QA_POOL_REFUSED, f"{QA_POOL_DIR_ENV} must be absolute, got {raw!r}")
    if is_inside(folder, item.base_root) or is_inside(item.base_root, folder):
        raise NamespaceRefused(
            Reason.QA_POOL_REFUSED,
            f"{QA_POOL_DIR_ENV}={folder} and the base root {item.base_root} may not contain each other")
    return folder

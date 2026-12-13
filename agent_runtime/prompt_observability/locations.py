"""Where prompt observability keeps its files under the store root: the live context rows, the
content-addressed skills catalogs, the archive rows are moved to, and the latest-pointer index.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "prompt_observability_archive_dir",
    "prompt_observability_catalogs_dir",
    "prompt_observability_dir",
    "prompt_observability_index_path",
]


def prompt_observability_dir() -> Path:
    return install_roots.store_root() / "prompt_observability"


def prompt_observability_catalogs_dir() -> Path:
    """C1 content-addressed skills-catalog store: one ``<hash>.json`` per
    distinct skill list, written iff absent at persist time (a content hash is
    immutable). Persisted ctx rows carry ``*_ref`` hashes into this store."""
    return install_roots.store_root() / "prompt_observability_catalogs"


def prompt_observability_archive_dir() -> Path:
    """C2 retention target: rows evicted from the live observability dir MOVE
    here (archive-never-delete); ``harness prompt-context show`` still resolves
    them."""
    return install_roots.store_root() / "prompt_observability_archive"


def prompt_observability_index_path() -> Path:
    """C2 latest-pointer index: (instance, session) -> newest context ids.
    A CACHE, never authority — the persist chokepoint is its only writer; a
    missing/corrupt index falls back to the directory scan."""
    return install_roots.store_root() / "prompt_observability_index.json"

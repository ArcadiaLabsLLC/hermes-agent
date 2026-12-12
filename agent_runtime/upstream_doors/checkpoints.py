"""The checkpoint store's private helpers the fork's reviewed restore reuses: the store and its root, its git
runner and timeout, a project's ref and index, the path-confinement check, the file hash and the agent-write ledger.

Read by ``agent_runtime/chats/history/checkpoint_reviewed_restore.py`` (the mixin ``CheckpointManager`` inherits),
so reviewed restore writes through the native store, lock and writer, never a second one.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-CHECKPOINT-STORE-PUBLISHES-ITS-GIT-RUNNER-PATHS-AND-LEDGER``
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

__layer__ = "models"
__all__ = [
    "checkpoint_base",
    "checkpoint_file_sha256",
    "checkpoint_git",
    "checkpoint_git_timeout",
    "checkpoint_ledger",
    "checkpoint_path_error",
    "checkpoint_project_index",
    "checkpoint_project_ref",
    "checkpoint_save_ledger",
    "checkpoint_store",
]


def checkpoint_base() -> Path:
    """``agent.checkpoints.manager._resolve_checkpoint_base`` — the active profile's checkpoint root."""
    from agent.checkpoints.manager import _resolve_checkpoint_base

    return _resolve_checkpoint_base()


def checkpoint_store(base: Optional[Path] = None) -> Path:
    """``agent.checkpoints.manager._store_path`` — the single shared shadow store under *base* (default: the root)."""
    from agent.checkpoints.manager import _store_path

    return _store_path(base)


def checkpoint_git(args: list[str], working_dir: str, *, store: Optional[Path] = None,
                   **kwargs) -> tuple[bool, str, str]:
    """``agent.checkpoints.manager._run_git`` against *store* (default: the shared store); ``(ok, stdout, stderr)``.
    ``kwargs`` are the runner's own (``timeout``, ``allowed_returncodes``, ``index_file``, ``extra_env``)."""
    from agent.checkpoints.manager import _run_git, _store_path

    return _run_git(args, store if store is not None else _store_path(), working_dir, **kwargs)


def checkpoint_git_timeout() -> int:
    """``agent.checkpoints.manager._GIT_TIMEOUT`` — the runner's default seconds per git call."""
    from agent.checkpoints.manager import _GIT_TIMEOUT

    return _GIT_TIMEOUT


def checkpoint_project_ref(working_dir: str) -> str:
    """``_ref_name(_project_hash(working_dir))`` — the ref holding *working_dir*'s snapshot chain."""
    from agent.checkpoints.manager import _project_hash, _ref_name

    return _ref_name(_project_hash(working_dir))


def checkpoint_project_index(store: Path, working_dir: str) -> Path:
    """``_index_path(store, _project_hash(working_dir))`` — the git index of *working_dir*'s snapshots."""
    from agent.checkpoints.manager import _index_path, _project_hash

    return _index_path(store, _project_hash(working_dir))


def checkpoint_path_error(rel: str, working_dir: str) -> Optional[str]:
    """``agent.checkpoints.manager._validate_file_path`` — why *rel* is not a confined relative path, else None."""
    from agent.checkpoints.manager import _validate_file_path

    return _validate_file_path(rel, working_dir)


def checkpoint_file_sha256(path: Path) -> Optional[str]:
    """``agent.checkpoints.manager._hash_file`` — the content hash the agent-write ledger records; None if unreadable."""
    from agent.checkpoints.manager import _hash_file

    return _hash_file(path)


def checkpoint_ledger(key: str) -> dict[str, dict]:
    """``agent.checkpoints.manager._load_ledger`` of the shared store's agent-write ledger *key*."""
    from agent.checkpoints.manager import _load_ledger, _store_path

    return _load_ledger(_store_path(), key)


def checkpoint_save_ledger(key: str, ledger: dict[str, dict]) -> None:
    """``agent.checkpoints.manager._save_ledger`` of *ledger* under the shared store's *key*."""
    from agent.checkpoints.manager import _save_ledger, _store_path

    _save_ledger(_store_path(), key, ledger)

"""Run Git previews in a private copy. Never switch, reset or fetch in the live checkout."""
from __future__ import annotations

import re
import shutil
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realms.sync.realm_sync.sync_repo import _take_server_credential_url, prepare_repo
from agent_runtime.realm_kit import sync_repo_path

__layer__ = "stores"


def _copy_checkout(source: Path, target: Path) -> None:
    if source.is_symlink() or getattr(source, "is_junction", lambda: False)():
        raise RealmSyncError("preview_unavailable", "The checkout is redirected.")
    if not source.exists():
        return
    metadata = source / ".git"
    if (metadata.exists() and not metadata.is_dir()) or (metadata / "commondir").exists():
        raise RealmSyncError("preview_unavailable", "Cannot isolate a linked checkout.")
    budget = 512 * 1024**2

    def exclude(directory, names):
        nonlocal budget
        for name in names:
            child = Path(directory) / name
            if child.is_symlink() or getattr(child, "is_junction", lambda: False)():
                raise RealmSyncError("preview_unavailable", "The checkout contains a redirected path.")
            budget -= child.stat().st_size
            if budget < 0:
                raise RealmSyncError("preview_unavailable", "The preview exceeds the checkout size limit.")
        return {"hooks"} if Path(directory) == metadata else set()

    shutil.copytree(source, target, ignore=exclude, copy_function=shutil.copyfile)
    config = target / ".git" / "config"
    if config.is_file() and re.search(rb"(?im)^\s*(?:worktree|hookspath|fsmonitor|\[include|\[filter)", config.read_bytes()):
        raise RealmSyncError("preview_unavailable", "Cannot isolate this Git configuration.")


@contextmanager
def preview_checkout(realm, credential):
    with tempfile.TemporaryDirectory(prefix="realm-preview-") as directory:
        target = Path(directory) / "repo"
        try:
            _copy_checkout(sync_repo_path(realm), target)
        except OSError as exc:
            raise RealmSyncError("preview_unavailable", "Cannot isolate the realm checkout.") from exc
        planned = deepcopy(realm)
        _take_server_credential_url(planned, credential, persist=False)
        yield prepare_repo(planned, target, credential)


@contextmanager
def reset_preview(realm):
    """Redirect even the nested drift scans to the simulated post-reset clone."""
    from agent_runtime.realm_kit import _review_checkout

    with tempfile.TemporaryDirectory(prefix="realm-reset-") as directory:
        target = Path(directory) / "repo"
        _copy_checkout(sync_repo_path(realm), target)
        token = _review_checkout.set((realm.id, target))
        try:
            yield target
        finally:
            _review_checkout.reset(token)

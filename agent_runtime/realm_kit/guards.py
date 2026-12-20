"""Install-local comparison keys and reviewed sync inputs. No wire or transport dependencies."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit.git_plumbing import sync_git
from agent_runtime.realm_kit.models import RealmSyncError
from agent_runtime.realm_kit.review_pin import pin, tips_of

__layer__ = "stores"


def state_path(realm_id, suffix):
    return roots.store_root() / "realm_sync_state" / f"{roots.safe_path_token(realm_id)}.{suffix}.json"


def _key() -> bytes:
    path = roots.store_root() / "realm_sync_state" / ".compare-key"
    try:
        key = path.read_bytes()
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            key = path.read_bytes()
        else:
            key = secrets.token_bytes(32)
            with os.fdopen(fd, "wb") as stream:
                stream.write(key)
    if len(key) != 32:
        raise RealmSyncError("realm_busy", "Comparison key unavailable.", retryable=True)
    return key


def seal(domain, *parts):
    raw = json.dumps([domain, *parts], sort_keys=True, separators=(",", ":"), default=str).encode()
    return hmac.digest(_key(), raw, "sha256").hex()


def compare(expected, current, reason="stale_revision"):
    if not isinstance(expected, str) or not expected or not expected.isascii() or len(expected) > 512:
        raise RealmSyncError("invalid_request", "Supply the observed revision.")
    if not current or not hmac.compare_digest(expected, current):
        raise RealmSyncError(reason, "The reviewed state changed. Read it again.")


def digest(path):
    if path.is_symlink():
        raise RealmSyncError("row_changed", "A reviewed path was redirected.")
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        return None


def tree_digest(root: Path):
    if root.is_symlink():
        raise RealmSyncError("row_changed", "The reviewed folder was redirected.")
    if not root.exists():
        return None
    result = []
    def fail(error):
        raise error
    for parent, dirs, files in os.walk(root, onerror=fail):
        for name in dirs + files:
            path = Path(parent) / name
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                raise RealmSyncError("row_changed", "A reviewed path was redirected.")
            result.append((path.relative_to(root).as_posix(), digest(path) if name in files else None))
    return sorted(result)


def tips(repo):
    """The clone's ``HEAD`` and upstream tips, through this device's git."""

    return tips_of(sync_git(repo))


def pinned(repo):
    """Pins the clone's reviewed tips for the duration: a fetch inside it refuses if the remote moved."""

    return pin(tips(repo))

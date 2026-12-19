"""Install-local comparison keys and reviewed sync inputs. No wire or transport dependencies."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.realms.locations import record_baseline_path
from .git_plumbing import sync_git
from .models import RealmSyncError
from .sync_repo import _realm_subtree, sync_repo_path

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
    git = sync_git(repo)
    tracking = git.upstream()
    return git.resolve("HEAD"), git.resolve(tracking) if tracking else None


def sync_revision(realm, scope, artifacts=None):
    from .artifacts import _resolve_artifacts_with_projection

    repo = sync_repo_path(realm)
    if artifacts is None:
        artifacts = _resolve_artifacts_with_projection(realm.id).artifacts
    image = sorted((item.relative_path, hashlib.sha256(item.read_bytes()).hexdigest()) for item in artifacts)
    return seal("sync", scope, tips(repo), digest(repo / ".git/index"), image, tree_digest(_realm_subtree(repo, realm.id)),
                tree_digest(record_baseline_path(realm.id).parent), digest(repo / ".git/hermes/adopted_head.txt"))


_reviewed = ContextVar("reviewed_realm_tips", default=None)


@contextmanager
def pinned(repo):
    token = _reviewed.set(tips(repo))
    try:
        yield
    finally:
        _reviewed.reset(token)


def verify_fetch(repo, *, fetch_head=False):
    expected = _reviewed.get()
    if expected is None:
        return
    if tips(repo) != expected or (fetch_head and sync_git(repo).resolve("FETCH_HEAD") != expected[1]):
        raise RealmSyncError("stale_revision", "The remote changed since review.")

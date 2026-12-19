"""``realm sync history`` — the realm's published versions, read from the local clone (H1).

Every publish is one commit of ``realms/<realm>/`` in the sync repo, so the durable
history is ``git log`` over that subtree. This verb reads it and nothing else: no
fetch (``realm sync status`` is the freshness step and reports ``remote_checked``),
no credential, no store write. Newest first, across this machine's ``HEAD`` and the
remote-tracking ``@{u}`` when there is one, so a version a member published that
this machine has not pulled is listed too.

Each row: ``{sha, at, author, changed_paths, is_local_head, is_upstream_head}``.
``changed_paths`` are ``{family, container, item_key, path}`` — mapped by
:data:`_ITEM_SHAPES` (one table, path prefix -> how to read container and key), so a
row names the same ``family`` / ``container`` / ``item_key`` a store-drift row does
where the published path carries them. A whole-document family (``personas.yaml``,
``persona_instances.yaml``, ``flow_graphs.yaml``) is one item keyed by the document:
which records inside it moved is a content diff this read does not take.
``is_local_head`` marks the newest version this machine's ``HEAD`` holds ("Yours");
``is_upstream_head`` the newest the remote-tracking ref holds ("Latest").
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from agent_runtime.install_roots import roots
from agent_runtime.realms.sync.realm_sync.drift_items import DRIFT_KEY_BOARD_DEF, DRIFT_KEY_OFFICE_SURFACE
from agent_runtime.realms.sync.realm_sync.families import SyncFamily, _kind_for_sync_path, is_realm_bookkeeping_path
from agent_runtime.realms.sync.realm_sync.git_plumbing import sync_git
from agent_runtime.realms.sync.realm_sync.sync_repo import sync_repo_path
from agent_runtime.store import RealmStore, realm_write_lock
from .git_port import history_budget, remaining_history_time
from .guards import seal, tips
from .models import RealmSyncError

__layer__ = "lanes"

__all__ = ["DEFAULT_HISTORY_LIMIT", "realm_sync_history"]

DEFAULT_HISTORY_LIMIT = 50
_MAX_HISTORY_LIMIT = 500


def _stem(name: str) -> str:
    return name.rsplit(".", 1)[0] if "." in name else name


@dataclass(frozen=True, slots=True)
class _ItemShape:
    """How a published path under ``prefix`` names its item."""

    prefix: str
    read: Callable[[tuple[str, ...]], tuple[str, str, str] | None]  # parts after prefix -> (family, container, key)


def _board(parts: tuple[str, ...]) -> tuple[str, str, str] | None:
    if len(parts) == 2 and parts[1] == "board.json":
        return SyncFamily.BOARD, parts[0], DRIFT_KEY_BOARD_DEF
    if len(parts) == 3 and parts[1] == "cards":
        return SyncFamily.BOARD_CARD, parts[0], _stem(parts[2])
    return None


def _office(parts: tuple[str, ...]) -> tuple[str, str, str] | None:
    if len(parts) == 2 and parts[1] == "office.json":
        return SyncFamily.OFFICE_SURFACE, parts[0], DRIFT_KEY_OFFICE_SURFACE
    if len(parts) == 3 and parts[1] == "actors":
        return SyncFamily.OFFICE_ACTOR, parts[0], _stem(parts[2])
    return None


def _skill(parts: tuple[str, ...]) -> tuple[str, str, str] | None:
    return (SyncFamily.SKILL, "", parts[0]) if parts else None


def _document(family: SyncFamily) -> Callable[[tuple[str, ...]], tuple[str, str, str] | None]:
    return lambda parts: (family, "", _stem(parts[-1])) if parts else None


#: Published path prefix -> item reader, first match wins. A path no row claims keeps
#: its kind from :data:`families.SYNC_PATH_FAMILIES` and is keyed by the path itself.
_ITEM_SHAPES: tuple[_ItemShape, ...] = (
    _ItemShape("store/boards/", _board),
    _ItemShape("store/office/", _office),
    _ItemShape("skills/", _skill),
    _ItemShape("store/levels/", _document(SyncFamily.LEVEL)),
    _ItemShape("store/workspace_slots/", _document(SyncFamily.WORKSPACE_SLOTS)),
    _ItemShape("store/maps/", _document(SyncFamily.MAP)),
    _ItemShape("store/personas.yaml", _document(SyncFamily.PERSONA_CONFIG)),
    _ItemShape("store/persona_instances.yaml", _document(SyncFamily.PERSONA_INSTANCE_CONFIG)),
    _ItemShape("store/flow_graphs.yaml", _document(SyncFamily.FLOW_GRAPH_CONFIG)),
)


def _changed_item(rel: str) -> dict[str, str]:
    for shape in _ITEM_SHAPES:
        if rel.startswith(shape.prefix):
            tail = rel[len(shape.prefix):] or Path(rel).name  # a whole document names itself
            found = shape.read(tuple(part for part in tail.split("/") if part))
            if found is not None:
                family, container, key = found
                return {"family": str(family), "container": container, "item_key": key, "path": rel}
    return {"family": str(_kind_for_sync_path(rel)), "container": "", "item_key": rel, "path": rel}


def _history_offset(cursor, limit, key, refs):
    if cursor is None:
        return 0
    if not isinstance(cursor, str) or len(cursor) > 512:
        raise RealmSyncError("invalid_cursor", "Invalid History cursor.")
    fields = cursor.split(".")
    if len(fields) != 3 or not re.fullmatch("[1-9][0-9]{0,2}", fields[0]):
        raise RealmSyncError("invalid_cursor", "Invalid History cursor.")
    offset, previous, signature = fields
    if signature != seal("history", key, limit, offset, previous):
        raise RealmSyncError("invalid_cursor", "Invalid History cursor.")
    if previous != seal("tips", refs):
        raise RealmSyncError("stale_revision", "History changed. Restart at the first page.")
    if int(offset) >= _MAX_HISTORY_LIMIT:
        raise RealmSyncError("history_limit_reached", "History window exhausted.")
    return int(offset)


def _history_entry(git, entry, prefix, local_head, upstream_head):
    changed = []
    names = None
    count = 0
    for path in entry.paths:
        rel = path.removeprefix(prefix)
        if not path.startswith(prefix) or is_realm_bookkeeping_path(rel):
            continue
        count += 1
        if len(changed) >= 100:
            continue
        row = _changed_item(rel)
        parts = rel.split("/")
        if parts[0] == "skills" and len(parts) >= 4:
            if names is None:
                names = git.tree_paths(entry.sha)
            if prefix + "/".join(parts[:2]) + "/SKILL.md" not in names:
                row["item_key"] = "/".join(parts[1:3])
        changed.append(row)
    return {"sha": entry.sha, "at": entry.at, "author": entry.author,
            "changed_paths": changed, "changed_count": count, "paths_complete": len(changed) == count,
            "is_local_head": entry.sha == local_head, "is_upstream_head": entry.sha == upstream_head}


@history_budget()
def _realm_version_page(repo, realm_id, limit, cursor, scope):
    git = sync_git(repo)
    if not git.is_repo():
        raise RealmSyncError("history_unavailable", "Cannot open this repository.")
    subtree = f"realms/{roots.safe_path_token(realm_id)}"
    refs = tips(repo)
    offset = _history_offset(cursor, limit, scope, refs)
    heads = [git.newest(ref, subtree) if ref else None for ref in refs]
    pinned = list(dict.fromkeys(ref for ref in refs if ref))
    stop = min(offset + limit, _MAX_HISTORY_LIMIT)
    entries = git.log(pinned, subtree, stop + 1) if pinned else []
    history = []
    remaining = 510 * 1024
    for entry in entries[offset:stop]:
        remaining_history_time()
        row = _history_entry(git, entry, subtree + "/", *heads)
        size = len(json.dumps(row)) + 2
        if size > remaining and history:
            break
        while size > remaining and row["changed_paths"]:
            row["changed_paths"].pop()
            row["paths_complete"] = False
            size = len(json.dumps(row)) + 2
        if size > remaining:
            raise RealmSyncError("history_unavailable", "History metadata exceeds the page budget.")
        remaining -= size
        history.append(row)
    if tips(repo) != refs:
        raise RealmSyncError("stale_revision", "History changed during the read.")
    end = offset + len(history)
    complete = len(entries) <= end
    token = None
    if not complete and end < _MAX_HISTORY_LIMIT:
        stamp = seal("tips", refs)
        token = ".".join((str(end), stamp, seal("history", scope, limit, str(end), stamp)))
    return {"schema_version": 1, "id": realm_id, "kind": "realm_sync_history", "limit": limit,
            "history": history, "local_head": heads[0], "upstream_head": heads[1],
            "tracking": "cached" if refs[1] else "absent", "next_cursor": token, "complete": complete}


@realm_write_lock()
def realm_sync_history(realm_id: str, *, limit: int = DEFAULT_HISTORY_LIMIT, cursor=None, scope=None) -> dict[str, Any]:
    """Read pinned local and tracking tips without preparing or refreshing a clone."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise RealmSyncError("invalid_limit", "History limit must be an integer from 1 through 100.")
    realm = RealmStore().get(realm_id)
    repo = sync_repo_path(realm)
    if not (repo / ".git").exists():
        raise RealmSyncError("realm_not_cloned", "No local copy of this realm.")
    try:
        return _realm_version_page(repo, realm.id, limit, cursor, scope or (realm.id, realm.created_at))
    except RealmSyncError as exc:
        if exc.code in {"invalid_cursor", "stale_revision", "history_limit_reached", "history_unavailable"}:
            raise
        raise RealmSyncError("history_unavailable", "Cannot read the local history.") from exc
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        raise RealmSyncError("history_unavailable", "Cannot read the local history.") from exc


@history_budget()
def require_history_version(realm, sha):
    if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", sha):
        raise RealmSyncError("invalid_request", "Use the complete commit ID returned by History.")
    repo = sync_repo_path(realm)
    git = sync_git(repo)
    refs = [tip for tip in tips(repo) if tip]
    subtree = f"realms/{roots.safe_path_token(realm.id)}"
    if not refs or not any(item.sha == sha for item in git.log(refs, subtree, _MAX_HISTORY_LIMIT)):
        raise RealmSyncError("version_not_found", "That version is outside this realm's History.")

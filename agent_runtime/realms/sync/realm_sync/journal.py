"""Private preimages for a locked multi-file change. Leave failed recovery for inspection."""
from __future__ import annotations

import base64
import json
import uuid
from contextlib import contextmanager

from utils import atomic_write_bytes
from agent_runtime.realm_kit import state_path
from agent_runtime.realm_kit import RealmSyncError

__layer__ = "stores"


@contextmanager
def transaction(realm_id, kind, files):
    path = state_path(realm_id, kind)
    if path.exists():
        raise RealmSyncError(kind + "_incomplete", "An interrupted change needs reconciliation.")
    operation = uuid.uuid4().hex
    saved = {p: p.read_bytes() if p.exists() else None for p in files}
    rows = {str(p): base64.b64encode(data).decode() if data is not None else None for p, data in saved.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, json.dumps(dict(operation_id=operation, preimages=rows)).encode())
    try:
        yield
    except Exception as exc:
        try:
            for p, data in reversed(list(saved.items())):
                if data is None:
                    p.unlink(missing_ok=True)
                elif not p.exists() or p.read_bytes() != data:
                    atomic_write_bytes(p, data)
            path.unlink()
        except OSError as recovery:
            raise RealmSyncError(kind + "_incomplete", "Recovery requires inspection.",
                                 safe_details=dict(operation_id=operation, completed=[])) from recovery
        if isinstance(exc, RealmSyncError):
            raise
        raise RealmSyncError(kind + "_incomplete", "Change rolled back.",
                             safe_details=dict(operation_id=operation, completed=["rolled_back"])) from exc
    path.unlink()

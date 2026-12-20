"""A realm re-key's journal as other features read it (``realm_rekey/<old realm id>.json``): its state, where it is,
its body, and which realm a finished re-key made local (:func:`rekeyed_from`).

Split out of the realms feature's re-key journal (which keeps who owns a re-key and how each agent was re-keyed)
so the workspace rows read a realm's re-key history without importing the operation (RT-REKEY-ID-MAP-FOR-ETERNIA).
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit.realm_locations import REKEY_JOURNAL_DIRNAME
from agent_runtime.vocabulary import read_json

__layer__ = "stores"
__all__ = ["RekeyState", "read_rekey_journal", "rekey_journal_path", "rekeyed_from"]


class RekeyState(str, Enum):
    OWED = "owed"
    RUNNING = "running"
    DONE = "done"


def rekey_journal_path(realm_id: str) -> Path:
    return roots.store_root() / REKEY_JOURNAL_DIRNAME / f"{roots.safe_path_token(realm_id)}.json"


def read_rekey_journal(realm_id: str) -> dict[str, Any] | None:
    try:
        return read_json(rekey_journal_path(realm_id))
    except (OSError, ValueError):
        return None


def rekeyed_from(realm_id: str) -> dict[str, Any] | None:
    """``{realm_id, workspaces, agents, at}`` for a realm that is the local copy a finished re-key made — the
    ids it had while it was the team's, old -> new, and when it took its own (from that moment it has its own
    agents) — else ``None``. A read of the journals, which are filed under the OLD realm id."""
    directory = roots.store_root() / REKEY_JOURNAL_DIRNAME
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        try:
            journal = read_json(path)
            found = journal["map"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not isinstance(found, dict) or not isinstance(found.get("agents", {}), dict):
            continue
        if not isinstance(found.get("workspaces", {}), dict) or not isinstance(found.get("realm_old"), str):
            continue
        if journal.get("state") == RekeyState.DONE.value and found.get("realm_new") == realm_id:
            return {"realm_id": found["realm_old"], "workspaces": dict(found.get("workspaces") or {}),
                    "agents": dict(found.get("agents") or {}), "at": journal.get("done_at")}
    return None

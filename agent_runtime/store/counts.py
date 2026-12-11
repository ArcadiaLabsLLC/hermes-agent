"""How many runs, agents, incidents and archive batches the store holds, for the status reads."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.install_roots import paths

__layer__ = "stores"

CURRENT_RUNTIME_SCHEMA_VERSION = 1


def store_counts_status(root: Path | None = None) -> dict[str, Any]:
    root = root or paths.store_root()
    counts = {
        "runs": _count_json(root / "runs"),
        # S57 removed ``"repo_bundles"``. It was a real on-disk count, not a
        # constant literal -- but it counted a store class whose LAST writer went
        # at S52, whose four status projections went at S56, whose checkpoint
        # EntityClass row went with them, and whose module + model + path helper
        # are deleted in this commit. The live root has no ``repo_bundles/``
        # directory at all, so the wire reported ``0`` by construction. Counting
        # a store the runtime can no longer name is the S47 item-5 class wearing
        # a filesystem read as a disguise; the honest move is to retire the row
        # rather than leave an operator a counter that can only say zero. This
        # edits the emitted frame, which is why it rides the same 47 -> 48
        # contract move as the config-scalar cut.
        "agents": _count_json(root / "agents"),
        "incidents": _count_json(root / "incidents"),
        "archive_batches": _count_dirs(root / "deleted_archive"),
    }
    return {
        "current_schema_version": CURRENT_RUNTIME_SCHEMA_VERSION,
        "pending": False,
        "safe_to_run": True,
        "store_root": str(root),
        "counts": counts,
        "actions": [],
    }


def _count_json(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for item in path.glob("*.json") if item.is_file())


def _count_dirs(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for item in path.iterdir() if item.is_dir())

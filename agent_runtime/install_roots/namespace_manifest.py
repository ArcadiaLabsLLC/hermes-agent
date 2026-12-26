"""A namespace's manifest records which store shape wrote it, and an older build refuses a newer shape.

Owner 2026-12-11, "Keep the refusal" (row RT-PKG-AN-OLDER-EDITION-JUST-DOES-NOT-OPEN-A-NEWER-NAMESPACE): no
migrations and no consent. ``namespace.json`` carries ``epoch {value}``, the store shape version of the newest build
that wrote it, at most what its stores have (:data:`KEPT_FILES`), and ``last_written_by {commit, edition, hermes_version, at}`` (provenance, never compared). A build
opens a namespace at or below its own :data:`STORE_EPOCH` and records its own on a write; a higher or unreadable one
it refuses with :data:`UPDATE_MESSAGE` and writes nothing. Raise :data:`STORE_EPOCH` by one when a change leaves the
stores in a shape an older build misreads.

``python -m agent_runtime.install_roots.namespace_manifest`` prints ``{"schema": 1, "store_epoch": N}`` for Eternia's
release receipt. Stdlib only at import: the namespace bootstrap reads it before any store opens.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .namespace_layout import SCHEMA, Layout, NamespaceRefused, Reason, inferred_origin, layout, namespace_stamp

__layer__ = "stores"

STORE_EPOCH = 2
#: The shape recorded is the one the stores have: a namespace whose key files are kept in the system store
#: (``secure_store`` is :data:`KEPT_FILES`) is at 2, any other stays at 1, which an older build goes on opening.
_PLAIN_EPOCH = 1
KEPT_FILES = "kept_files"
REFUSAL_NEWER = "namespace_epoch_newer"
UPDATE_MESSAGE = "This data was made by a newer Hermes. Update to open it."
EXIT_REFUSED = 2

#: The tree this module runs from (its build stamp names the edition and commit).
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class Decision:
    """``verdict``: ``ok`` (opens), ``newer`` (refused) or ``unscoped`` (no manifest: nothing to guard)."""

    verdict: str
    stored: int | None
    mine: int

    @property
    def refusal(self) -> str | None:
        return REFUSAL_NEWER if self.verdict == "newer" else None

    def detail(self, ns_id: str) -> str:
        return f"{UPDATE_MESSAGE} ({ns_id!r} is at store epoch {self.stored}; this build reads epoch {self.mine})"

    def payload(self) -> dict[str, Any]:
        return {"stored": self.stored, "mine": self.mine, "verdict": self.verdict}


def stored_epoch(record: Mapping[str, Any]) -> int | None:
    """The shape a manifest records: 0 when it has no block, ``None`` when the block is unreadable."""
    if "epoch" not in record:
        return 0
    block = record.get("epoch")
    value = block.get("value") if isinstance(block, Mapping) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def provenance() -> dict[str, Any]:
    """``{commit, edition, hermes_version}`` of the executing tree, from its build stamp. Never raises."""
    stamp: dict[str, Any] = {}
    try:
        from hermes_cli.steward import read_install_stamp

        stamp = read_install_stamp(_PROJECT_ROOT)
    except Exception:
        stamp = {}
    return {
        "commit": stamp.get("commit") if isinstance(stamp.get("commit"), str) else None,
        "edition": "bundled" if stamp.get("payload") == "bundled" else "developer",
        "hermes_version": stamp.get("baseVersion") if isinstance(stamp.get("baseVersion"), str) else None,
    }


def stamped(record: Mapping[str, Any]) -> dict[str, Any]:
    """*record* as this build writes it: its shape version and a fresh ``last_written_by``."""
    return {**record, "epoch": {"value": STORE_EPOCH if record.get("secure_store") == KEPT_FILES else _PLAIN_EPOCH},
            "last_written_by": {**provenance(), "at": datetime.now(UTC).isoformat(timespec="seconds")}}


def write_manifest(manifest_path: Path, record: Mapping[str, Any]) -> None:
    path = Path(manifest_path)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(record), indent=2, sort_keys=True))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def guard(manifest_path: Path | None, *, write: bool = True) -> Decision:
    """Whether this build may open the namespace whose manifest is *manifest_path*; a refusal writes nothing."""
    try:
        record = json.loads(Path(manifest_path).read_text(encoding="utf-8-sig")) if manifest_path else None
    except FileNotFoundError:
        record = None
    except (OSError, json.JSONDecodeError):
        record = {"epoch": "unreadable"}  # a manifest this build cannot read is a store it cannot vouch for
    if record is None:
        return Decision("unscoped", None, STORE_EPOCH)
    stored = stored_epoch(record) if isinstance(record, dict) else None
    if stored is None or stored > STORE_EPOCH:
        return Decision("newer", stored, STORE_EPOCH)
    if write:
        write_manifest(manifest_path, stamped(record))
    return Decision("ok", stored, STORE_EPOCH)


def epoch_admitted(item: Any, *, write: bool = False) -> Decision:
    """A verb that reads or writes the namespace *item* (a bootstrap ``Layout``) refuses a shape this build cannot read."""
    decision = guard(item.manifest_path, write=write)
    if decision.refusal is not None:
        raise NamespaceRefused(Reason.EPOCH_NEWER, decision.detail(item.id))
    return decision


def _own_decision(source: Mapping[str, str], *, write: bool) -> tuple[str | None, Decision]:
    ns_id = namespace_stamp(source)
    return ns_id, guard(layout(ns_id, source, long_paths=True).manifest_path if ns_id else None, write=write)


def store_is_newer(env: Mapping[str, str] | None = None) -> bool:
    """Whether this process's namespace has a shape this build cannot read; it writes nothing."""
    return _own_decision(os.environ if env is None else env, write=False)[1].refusal is not None


def refuse_newer_store(emit: Callable[[dict[str, Any]], None], env: Mapping[str, str] | None = None,
                       *, write: bool = True) -> int | None:
    """The serve's first act after ``booting``: ``None`` when its namespace opens, else :data:`EXIT_REFUSED`
    after one ``namespace_refused`` frame, before anything writes into the store."""
    ns_id, decision = _own_decision(os.environ if env is None else env, write=write)
    if decision.refusal is None:
        return None
    answer = {"reason": decision.refusal, "detail": decision.detail(str(ns_id)), "epoch": decision.payload()}
    emit({"event": "namespace_refused", "pid": os.getpid(), "namespace": str(ns_id), **answer})
    try:
        sys.stderr.write(json.dumps({"ok": False, "error": "namespace_refused", **answer}) + "\n")
        sys.stderr.flush()
    except Exception:  # the frame is the receipt; stderr is a second audience
        pass
    return EXIT_REFUSED


def ensure_manifest(item: Layout, origin: str | None = None) -> bool:
    """Write ``namespace.json`` on first resolve; True when this call created it.

    A new store records this build's store shape (:func:`stamped`). It records ``origin`` (RT-NAMESPACE-ORIGIN): the
    one the launcher handed in, else the id form's.
    """
    if item.manifest_path.is_file():
        return False
    item.root.mkdir(parents=True, exist_ok=True)
    record = stamped({"schema": SCHEMA, "id": item.id, "origin": origin or inferred_origin(item.id),
                                         "created_at": datetime.now(UTC).isoformat(timespec="seconds")})
    try:
        with open(item.manifest_path, "x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, sort_keys=True)
    except FileExistsError:
        return False
    return True


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.write(json.dumps({"schema": 1, "store_epoch": STORE_EPOCH}) + "\n")

"""The boot prune: delete ONLY provably-dead rows, and say what it did row by row.

Serve boot calls it once, immediately after registering its own row. A crash leaves its row behind on purpose
(the launcher's hygiene sweep ``taskkill /F``s orphan serves, so they never unregister), and without a floor the
directory accumulates. Listing never prunes (``listing``): a READ must not destroy the evidence it reports, while
a boot is a WRITE moment and the evidence is relocated, not lost: the report names pid, boot_id, path and
classification for every row, deleted and kept alike, on a channel correlatable by ``boot_id`` with that boot's
``ready`` frame. Register first, then prune, and the classifier is the same one every reader uses: ``unknown``
and ``stale_recycled_pid`` survive a boot exactly as they survive everything else. This is tidiness plus
forensics, not a correctness fix: ``resolve_socket_target`` returns only ``live`` rows anyway.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from agent_runtime.serve.lifecycle.serve_lifecycle import remove_observed_registration
from agent_runtime.serve.registry.instance_row import read_record
from agent_runtime.serve.registry.listing import list_serve_instances
from agent_runtime.serve.registry.liveness import (
    CLASSIFICATION_LIVE,
    CLASSIFICATION_STALE_DEAD_PID,
    ProcessProbe,
    classify_serve_instance,
)
from agent_runtime.vocabulary.file_locks import HarnessLockUnavailable

__layer__ = "stores"

__all__ = [
    "SERVE_REGISTRY_PRUNED_EVENT",
    "SERVE_REGISTRY_PRUNE_ACTIONS",
    "prune_stale_serve_instances",
]

#: RO-3's event name: what a prune REMOVED, and what it REFUSED to remove. One event per row acted on, through the
#: caller's ``emit`` sink (the serve's own service log), so "who removed the row for pid 43244, and when" has an
#: answer. Live rows emit nothing: every healthy boot's own row would make the channel noisy.
SERVE_REGISTRY_PRUNED_EVENT = "serve_registry_pruned"

#: What the prune DID to the row an event is about. A row that SURVIVED a prune is a fact an operator wants ("that
#: recycled pid is still here, and it was looked at"), which a deletion count cannot carry.
SERVE_REGISTRY_PRUNE_ACTIONS = ("removed", "refused", "remove_failed")


def prune_stale_serve_instances(
    store_root: Path | str,
    *,
    probe: ProcessProbe | None = None,
    emit: Callable[[dict[str, Any]], None] | None = None,
    boot_id: str | None = None,
) -> dict[str, Any]:
    """Delete ONLY provably-dead rows, and report exactly what went.

    ``stale_recycled_pid`` and ``unknown`` are kept: the first names a live process this registry no longer
    understands (an operator should see that), and the second means a probe failed, and deleting on a failed
    probe is how a prune removes a running service. ``emit`` gets one event per row this call ACTED ON (removed,
    refused, or tried and failed). ``boot_id`` is the CALLER'S boot, so an event joins the pruning runtime's
    ``ready`` frame; the pruned row's own boot rides as ``row_boot_id``.
    """

    deleted: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    for row in list_serve_instances(store_root, probe=probe):
        summary_keys = ("pid", "boot_id", "path", "classification", "classification_reason")
        summary = {key: row.get(key) for key in summary_keys}
        # The caller's OWN row is live by construction: its command line is only a hint (a pytest process, or a
        # checkout whose path lacks ``hermes``, reads ``cmdline_not_serve_like``), so it is never refused out
        # loud and never deleted.
        own_row = boot_id is not None and row.get("boot_id") == str(boot_id)
        if own_row or row.get("classification") != CLASSIFICATION_STALE_DEAD_PID:
            kept.append(summary)
            if not own_row and row.get("classification") != CLASSIFICATION_LIVE:
                _emit_pruned_event(emit, summary, action="refused", boot_id=boot_id)
            continue
        try:
            if not remove_observed_registration(
                Path(str(row.get("path"))), row, read_row=read_record,
                is_dead=lambda current: classify_serve_instance(current, probe=probe)[0] == CLASSIFICATION_STALE_DEAD_PID,
            ):
                kept.append(summary)
                _emit_pruned_event(emit, summary, action="refused", boot_id=boot_id)
                continue
        except (OSError, HarnessLockUnavailable) as exc:
            summary["error"] = type(exc).__name__
            kept.append(summary)
            _emit_pruned_event(emit, summary, action="remove_failed", boot_id=boot_id)
            continue
        deleted.append(summary)
        _emit_pruned_event(emit, summary, action="removed", boot_id=boot_id)
    return {"deleted": deleted, "kept": kept, "deleted_count": len(deleted)}


def _emit_pruned_event(
    emit: Callable[[dict[str, Any]], None] | None,
    summary: dict[str, Any],
    *,
    action: str,
    boot_id: str | None,
) -> None:
    """One RO-3 event, best effort: a sink that raised would take a boot down over a line of telemetry.

    The vocabulary is the CLASSIFIER'S: ``reason`` carries the classification verbatim and
    ``classification_reason`` its finer word, exactly what the report's rows carry.
    """

    if emit is None:
        return
    event: dict[str, Any] = {
        "event": SERVE_REGISTRY_PRUNED_EVENT,
        "action": action,
        "pid": summary.get("pid"),
        "reason": summary.get("classification"),
        "classification_reason": summary.get("classification_reason"),
        "by_pid": os.getpid(),
        "row_boot_id": summary.get("boot_id"),
    }
    if boot_id is not None:
        event["boot_id"] = str(boot_id)
    if summary.get("error"):
        event["error"] = summary.get("error")
    try:
        emit(event)
    except Exception:
        pass

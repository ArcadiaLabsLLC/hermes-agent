"""Discovery: which serves run against THIS runtime root, each row classified at READ time.

Listing reports and never prunes: an operator debugging "why do I have four serves" must see the wreckage, not a
registry that tidied the evidence away before they looked (the prune is the serve's, at boot, a write moment).
"""

from __future__ import annotations

import json
import os
from contextlib import suppress
from pathlib import Path
from typing import Any

from agent_runtime.serve.registry.serve_files import NON_ROW_SUFFIXES, SERVE_INSTANCES_DIRNAME
from agent_runtime.serve.registry.serve_liveness import (
    CLASSIFICATION_LIVE,
    CLASSIFICATION_UNKNOWN,
    ProcessProbe,
    classify_serve_instance,
    default_process_probe,
)

__layer__ = "stores"

__all__ = [
    "another_serve_is_live",
    "list_serve_instances",
    "pid_from_filename",
    "read_serve_row",
    "serve_instances_dir",
    "serve_rows_in",
]


def serve_instances_dir(store_root: Path | str) -> Path:
    return Path(store_root) / SERVE_INSTANCES_DIRNAME


def read_serve_row(path: Path) -> dict[str, Any] | None:
    """One JSON object off disk, or ``None`` when the file is unreadable or not an object."""

    try:
        raw = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def pid_from_filename(path: Path) -> int | None:
    try:
        return int(path.stem)
    except (TypeError, ValueError):
        return None


def list_serve_instances(
    store_root: Path | str, *, probe: ProcessProbe | None = None
) -> list[dict[str, Any]]:
    """Every registered row for *store_root*, each classified at READ time, sorted by pid.

    Two consecutive reads of an unchanged registry are byte-identical. A sidecar or a stderr log read as a row is
    a pid-less record that classifies ``unknown``, so ``*.json`` alone is wrong: the non-row suffixes are
    excluded by name as well as by the glob, and widening the glob one day cannot turn a text log into a phantom
    runtime.
    """

    prober = probe or default_process_probe()
    rows: list[dict[str, Any]] = []
    try:
        entries = sorted(
            entry
            for entry in serve_instances_dir(store_root).glob("*.json")
            if not entry.name.endswith(NON_ROW_SUFFIXES)
        )
    except OSError:
        return rows
    for entry in entries:
        record = read_serve_row(entry)
        if record is None:
            rows.append(
                {
                    "path": str(entry),
                    "pid": pid_from_filename(entry),
                    "classification": CLASSIFICATION_UNKNOWN,
                    "classification_reason": "record_unreadable",
                }
            )
            continue
        classification, reason = classify_serve_instance(record, probe=prober)
        row = dict(record)
        row["path"] = str(entry)
        row["classification"] = classification
        row["classification_reason"] = reason
        rows.append(row)
    rows.sort(key=lambda item: (item.get("pid") is None, item.get("pid") or 0))
    return rows


def serve_rows_in(
    store_root: Path | str,
    states: tuple[str, ...],
    *,
    skip_pid: int | None = None,
    probe: ProcessProbe | None = None,
) -> list[dict[str, Any]]:
    """The rows classified in one of *states*, leaving out the row of *skip_pid*. A listing fault propagates."""

    return [
        row
        for row in list_serve_instances(store_root, probe=probe)
        if row.get("classification") in states and (skip_pid is None or row.get("pid") != skip_pid)
    ]


def another_serve_is_live(store_root: Path | str) -> bool:
    """Whether a serve other than this process holds the store (fork-same-jobs ``live-serve-check``).

    A row read ``live`` or ``unknown`` counts: an unclassifiable row is the safe answer for a caller about to
    rename or bind to the store. A registry that cannot be read counts too (the listing answers it with no rows):
    what would run beside a serve waits instead.
    """

    try:
        # MUTATION: drop this and test_a_re_key_waits_while_the_registry_cannot_be_read runs beside an unseen serve.
        with suppress(FileNotFoundError):  # no serve ever registered here
            os.listdir(serve_instances_dir(store_root))
        return bool(serve_rows_in(store_root, (CLASSIFICATION_LIVE, CLASSIFICATION_UNKNOWN), skip_pid=os.getpid()))
    except Exception:
        return True

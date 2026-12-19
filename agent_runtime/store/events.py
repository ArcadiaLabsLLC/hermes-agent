"""The plain event log: append (contract-checked, summary-stamped, rotated under its lock) and read back, its
append lock, its rotation cap and its health."""

from __future__ import annotations

import json
import logging
import os
from collections import Counter
from collections.abc import Collection, Iterator
from datetime import datetime
from typing import Any

import agent_runtime.store.event_rotation as event_rotation
from agent_runtime.install_roots import roots
from agent_runtime.store.event_summary import event_with_operator_summary
from agent_runtime.store.locations import deleted_archive_dir, events_path, lock_dir
from agent_runtime.vocabulary import EVENT_PAYLOAD_LIMIT_BYTES, Event, payload_bytes, register_process_state
from agent_runtime.vocabulary import (
    allowed_event_types,
    decode_event_record,
    EventPayloadTooLarge,
    history_event,
    hold_file_lock,
    recent_history,
    to_jsonable,
    validate_event_payload,
)

__layer__ = "stores"

__all__ = [
    "ALLOWED_EVENT_TYPES",
    "EventLog",
    "event_log_health",
    "events_lock",
    "session_id_json_token",
    "task_id_json_token",
    "type_json_tokens",
]

# Env override for the rotation cap (operator/test knob). When unset the
# config-derived cap is used, memoized per store root so the hot append path
# does not re-parse config on every event.
_ROTATION_CAP_ENV = "HERMES_EVENT_LOG_ROTATION_CAP_BYTES"
_ROTATION_CAP_CACHE: dict[str, int] = {}


def _root_runtime_config():
    from agent_runtime.store.config import load_root_runtime_config

    return load_root_runtime_config()


def events_lock():
    """The event log's cross-process append lock, held with the configured deadline (default 15 s)."""
    try:
        seconds = max(0.01, float(getattr(_root_runtime_config(), "lock_acquire_timeout_seconds", 15) or 15))
    except Exception:
        seconds = 15.0
    return hold_file_lock(lock_dir() / "events.lock", timeout_seconds=seconds)


def _rotation_cap_bytes() -> int:
    """Resolve the live-slice rotation cap. Env override wins; else the
    ``event_log.rotation_cap_bytes`` config value (default 16 MiB), memoized per
    store root. ``0`` disables rotation."""

    env = os.environ.get(_ROTATION_CAP_ENV)
    if env:
        try:
            value = int(env)
            if value >= 0:
                return value
        except (TypeError, ValueError):
            pass
    try:
        root = str(roots.store_root())
    except Exception:
        return event_rotation.DEFAULT_ROTATION_CAP_BYTES
    cached = _ROTATION_CAP_CACHE.get(root)
    if cached is not None:
        return cached
    cap = event_rotation.DEFAULT_ROTATION_CAP_BYTES
    try:
        raw = getattr(getattr(_root_runtime_config(), "event_log", None), "rotation_cap_bytes", None)
        if raw is not None:
            cap = max(0, int(raw))
    except Exception:
        cap = event_rotation.DEFAULT_ROTATION_CAP_BYTES
    _ROTATION_CAP_CACHE[root] = cap
    return cap

ALLOWED_EVENT_TYPES = allowed_event_types()


def _strict_event_contracts() -> bool:
    """Contract validation posture (Stage 12 D): strict in tests/CI via
    HERMES_EVENT_CONTRACT_STRICT, observe-and-warn live — a validation bug
    must never take down the runtime, but CI must not let a violation land."""

    return str(os.environ.get("HERMES_EVENT_CONTRACT_STRICT", "")).strip().lower() in {"1", "true", "yes", "on"}


# Observe-mode dedupe: warn once per (type, missing-fields) shape per process.
# High-frequency emitters (run.heartbeat every few seconds) must not turn a
# contract drift into log spam; one line per shape is enough to find the bug.
_WARNED_CONTRACT_SHAPES: set[tuple[str, tuple[str, ...]]] = set()


def _reset_process_state() -> None:
    _ROTATION_CAP_CACHE.clear()
    _WARNED_CONTRACT_SHAPES.clear()


#: Process-wide, no profile shares an entry: ``_ROTATION_CAP_CACHE`` is keyed by the store root, so two store roots
#: in one process never read each other's cap; ``_WARNED_CONTRACT_SHAPES`` only throttles a log line to once per
#: shape per process.
register_process_state(__name__, _reset_process_state, holds=("_ROTATION_CAP_CACHE", "_WARNED_CONTRACT_SHAPES"))


class EventLog:
    def append(self, evt: Event) -> None:
        if evt.type not in ALLOWED_EVENT_TYPES:
            raise ValueError(f"unknown event type: {evt.type}")
        missing = validate_event_payload(evt.type, evt.payload)
        if missing:
            message = f"event {evt.type} payload missing contract summary fields: {missing}"
            if _strict_event_contracts():
                raise ValueError(message)
            shape = (evt.type, missing)
            if shape not in _WARNED_CONTRACT_SHAPES:
                _WARNED_CONTRACT_SHAPES.add(shape)
                logging.getLogger(__name__).warning(message)
        evt = event_with_operator_summary(evt)
        size = payload_bytes(evt.payload)
        if size > EVENT_PAYLOAD_LIMIT_BYTES:
            raise EventPayloadTooLarge(
                f"event payload is {size} bytes; limit is {EVENT_PAYLOAD_LIMIT_BYTES}"
            )
        line = json.dumps(to_jsonable(evt), ensure_ascii=False, separators=(",", ":"))
        with events_lock():
            # Rotate-before-write (under the lock): if the current live slice has
            # reached the cap, seal it and open a fresh one, THEN write this line
            # into the fresh slice — the live slice is never left empty after a
            # completed append (keeps tail(1)/watermark honest). Windows-safe:
            # rotation only creates a new file + rewrites the manifest, so a
            # concurrent reader holding the sealed file open is never disturbed.
            path = event_rotation.prepare_live_for_append(_rotation_cap_bytes())
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a+b") as handle:
                # After a torn final write, the next event still starts on its own line.
                if handle.tell():
                    handle.seek(-1, os.SEEK_END)
                    if handle.read(1) != b"\n":
                        handle.write(b"\n")
                handle.write((line + "\n").encode("utf-8"))
                handle.flush()

    def tail(self, n: int) -> list[Event]:
        if n <= 0:
            return []
        lines = (line for sl in event_rotation.reversed_slices() if sl.path.exists()
                 for line in _reversed_slice_lines(sl.path))
        return recent_history(lines, n)

    def iter_from_offset(self, offset: int) -> Iterator[tuple[int, Event]]:
        # Logical-offset tailing across slices: resolve which slice(s) a logical
        # offset lives in and seek there, yielding logical offsets throughout so
        # every reader/watermark resolves unchanged across a rotation boundary.
        start = max(0, int(offset or 0))
        for slice_path, slice_start, seek_within in event_rotation.offset_reads(start):
            if not slice_path.exists():
                continue
            with open(slice_path, "rb") as handle:
                handle.seek(seek_within)
                for raw in handle:
                    if not raw.endswith(b"\n"):
                        break  # an append in progress has no committed boundary yet
                    if not raw.strip():
                        continue
                    logical_offset = slice_start + handle.tell()
                    yield logical_offset, decode_event_record(raw.decode("utf-8", "surrogateescape"))

    def _for_matching(
        self,
        token: str,
        match,
        *,
        limit: int,
        since: datetime | None,
        types: Collection[str] | None,
    ) -> list[Event]:
        """Newest-first reverse scan across slices (newest slice first), stopping
        once ``limit`` matches are collected, returned oldest-first. Each slice is
        read from its end in chunks (``_reversed_slice_lines``), so a scan whose
        ``limit`` is met in the tail never reads the rest of an 11–81 MB slice;
        ``limit <= 0`` still walks every line of every slice."""

        type_tokens = type_json_tokens(types)
        selected: list[Event] = []
        for sl in event_rotation.reversed_slices():
            if not sl.path.exists():
                continue
            for line in _reversed_slice_lines(sl.path):
                if token not in line:
                    continue
                if type_tokens is not None and not any(t in line for t in type_tokens):
                    continue
                evt = history_event(line)
                if evt is None or not match(evt):
                    continue
                if types is not None and evt.type not in types:
                    continue
                if since is not None and evt.ts < since:
                    continue
                selected.append(evt)
                if limit > 0 and len(selected) >= limit:
                    return list(reversed(selected))
        return list(reversed(selected))

    def for_task(
        self,
        task_id: str,
        *,
        limit: int = 50,
        since: datetime | None = None,
        types: Collection[str] | None = None,
    ) -> list[Event]:
        """Return the newest events for ``task_id``, oldest-first.

        When ``types`` is given, ``limit`` counts only events whose ``type`` is in
        that set — a busy task whose recent tail is flooded with non-matching rows
        (e.g. an incident loop) can no longer starve the window before the type
        filter runs. The type-token substring pre-filter keeps the reverse scan
        cheap even against such floods.
        """

        return self._for_matching(
            task_id_json_token(task_id),
            lambda evt: evt.task_id == task_id,
            limit=limit,
            since=since,
            types=types,
        )

    def for_session(
        self,
        session_id: str,
        *,
        limit: int = 50,
        since: datetime | None = None,
        types: Collection[str] | None = None,
    ) -> list[Event]:
        """Return events bound to a conversational chat ``session_id``.

        Mirrors :meth:`for_task` but matches on the event ``session_id`` lineage
        instead of ``task_id``. Used by the snapshot trace projection to surface
        tool/progress events recorded during a (non-task) persona chat turn. The
        substring pre-filter keeps the reverse scan cheap; task-run events carry
        ``"session_id":null`` and are skipped by both the token and the
        post-decode equality check. ``types`` behaves as in :meth:`for_task`.
        """

        return self._for_matching(
            session_id_json_token(session_id),
            lambda evt: evt.session_id == session_id,
            limit=limit,
            since=since,
            types=types,
        )

# S54 removed ``archive_task_events`` and ``compact_archived_task_events``.
# Both were task-scoped event archivers whose last caller went with the ``Task``
# record at S8; the only references left were their own tests.

def event_log_health() -> dict[str, Any]:
    path = events_path()
    rotation = event_rotation.rotation_health()
    # Whole-log totals span all slices; ``exists`` stays keyed on the canonical
    # base file for backward compatibility (it remains present as the sealed
    # base-0 slice after rotation).
    size_bytes = rotation["total_bytes"]
    line_count = rotation["total_lines"]
    exists = path.exists() or size_bytes > 0
    archive = _archived_event_slices()
    return {
        "exists": exists,
        "size_bytes": size_bytes,
        "line_count": line_count,
        "archived_event_slices": len(archive["slices"]),
        "archived_event_rows": archive["row_count"],
        "index_health": "ok" if exists or archive["row_count"] == 0 else "archive_only",
        # Rotation accounting (C6a): the live slice is bounded; sealed rotation
        # slices are archive-never-delete and offset-load-bearing.
        "rotated_slice_count": rotation["rotated_slice_count"],
        "live_slice_file": rotation["live_slice_file"],
        "live_slice_bytes": rotation["live_slice_bytes"],
        "live_slice_lines": rotation["live_slice_lines"],
        "log_end_offset": rotation["log_end_offset"],
    }


_REVERSE_READ_CHUNK_BYTES = 1 << 20


def _reversed_slice_lines(path) -> Iterator[str]:
    r"""Yield ``path``'s lines newest-first, reading the file from its end.

    The same lines, in the same order, as
    ``reversed(path.read_text(encoding="utf-8").splitlines())`` — including an
    unterminated (torn) final line on a live slice and ``splitlines``' extra
    breaks (``\r``, U+2028, U+0085 …) — without reading or decoding the bytes
    before the point where the caller stops. The size is taken once at open: an
    append racing the scan is not seen, as a finished ``read_text`` would not
    have seen it. Each chunk is cut after its first ``\n`` so only whole lines
    are decoded; the head carries into the next (earlier) chunk. ``\n`` never
    occurs inside a UTF-8 multi-byte sequence, and every block but the file's
    last ends in ``\n``, so ``splitlines`` of the blocks concatenates to
    ``splitlines`` of the file. Undecodable bytes survive chunk decoding so only their own record
    is reported as unreadable.
    """

    chunk_bytes = max(1, int(_REVERSE_READ_CHUNK_BYTES))
    with open(path, "rb") as handle:
        pos = handle.seek(0, os.SEEK_END)
        carry = b""
        while pos > 0:
            step = min(chunk_bytes, pos)
            pos -= step
            handle.seek(pos)
            block = handle.read(step) + carry
            if pos > 0:
                cut = block.find(b"\n")
                if cut < 0:
                    carry = block
                    continue
                carry, block = block[: cut + 1], block[cut + 1 :]
            else:
                carry = b""
            yield from reversed(block.decode("utf-8", "surrogateescape").splitlines())


def task_id_json_token(task_id: str) -> str:
    encoded = json.dumps(str(task_id), ensure_ascii=False, separators=(",", ":"))
    return f'"task_id":{encoded}'


def session_id_json_token(session_id: str) -> str:
    encoded = json.dumps(str(session_id), ensure_ascii=False, separators=(",", ":"))
    return f'"session_id":{encoded}'


def type_json_tokens(types: Collection[str] | None) -> tuple[str, ...] | None:
    """Literal ``"type":"…"`` substrings for the compact-JSON line pre-filter.

    Safe because :meth:`EventLog.append` writes every line with
    ``separators=(",", ":")`` — the token form is stable. ``None`` disables the
    pre-filter (untyped scan).
    """

    if types is None:
        return None
    return tuple(
        f'"type":{json.dumps(str(event_type), ensure_ascii=False, separators=(",", ":"))}'
        for event_type in sorted(types)
    )


# S54 also took ``_safe_event_task_filename`` and ``_line_is_compacted_event``
# with the two archivers above -- each was reachable only from them. A private
# helper outliving its only caller is the residue S25 named when it retired
# ``_safe_int`` with the formatter arm that used it.

def _archived_event_slices() -> dict[str, Any]:
    archive_root = deleted_archive_dir()
    line_counts: Counter[str] = Counter()
    task_ids: set[str] = set()
    slices: list[dict[str, Any]] = []
    row_count = 0
    if not archive_root.exists():
        return {"line_counts": line_counts, "task_ids": task_ids, "slices": slices, "row_count": row_count}
    for manifest_path in sorted(archive_root.glob("*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        batch_dir = manifest_path.parent
        for item in manifest.get("archived_tasks") or []:
            if not isinstance(item, dict):
                continue
            task_id = str(item.get("task_id") or "").strip()
            event_rel = str(item.get("events_path") or "").strip()
            if not task_id or not event_rel:
                continue
            event_path = batch_dir / event_rel
            if not event_path.exists():
                continue
            task_ids.add(task_id)
            count = 0
            with open(event_path, encoding="utf-8") as handle:
                for line in handle:
                    normalized = line if line.endswith("\n") else f"{line}\n"
                    if normalized.strip():
                        line_counts[normalized] += 1
                        count += 1
            row_count += count
            slices.append(
                {
                    "archive_batch": batch_dir.name,
                    "task_id": task_id,
                    "events_path": event_rel,
                    "event_count": count,
                }
            )
    return {"line_counts": line_counts, "task_ids": task_ids, "slices": slices, "row_count": row_count}

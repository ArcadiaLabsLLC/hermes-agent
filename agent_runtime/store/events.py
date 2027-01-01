"""The plain event log: append (contract-checked, rotated under its lock) and read on from an offset, its append
lock and its rotation cap."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator

import agent_runtime.store.event_rotation as event_rotation
from agent_runtime.install_roots import roots
from agent_runtime.store.event_record import decode_event_record
from agent_runtime.store.locations import lock_dir
from agent_runtime.store.rings import RING_LOG, ring
from agent_runtime.vocabulary import EVENT_PAYLOAD_LIMIT_BYTES, Event, payload_bytes, register_process_state
from agent_runtime.vocabulary import (
    allowed_event_types,
    EventPayloadTooLarge,
    hold_file_lock,
    to_jsonable,
    validate_event_payload,
)

__layer__ = "stores"

__all__ = [
    "ALLOWED_EVENT_TYPES",
    "EventLog",
    "events_lock",
]

# Env override for the rotation cap (operator/test knob). When unset the
# config-derived cap is used, memoized per store root so the hot append path
# does not re-parse config on every event.
_ROTATION_CAP_ENV = "HERMES_EVENT_LOG_ROTATION_CAP_BYTES"
_ROTATION_CAP_CACHE: dict[str, int] = {}


def _root_runtime_config():
    from agent_runtime.runtime_config import load_root_runtime_config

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
            # completed append (keeps the watermark honest). Windows-safe:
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
        ring(RING_LOG)

    def iter_from_offset(self, offset: int) -> Iterator[tuple[int, Event]]:
        # Logical-offset tailing across slices: resolve which slice(s) a logical
        # offset lives in and seek there, yielding logical offsets throughout so
        # every reader/watermark resolves unchanged across a rotation boundary.
        for logical_offset, raw in event_rotation.committed_lines(offset):
            yield logical_offset, decode_event_record(raw.decode("utf-8", "surrogateescape"))

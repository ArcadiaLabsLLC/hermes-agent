"""The registry row: ``<store_root>/serve_instances/<pid>.json``, written at boot and removed on a clean exit.

Multiple runtime roots coexist on one machine (the operator's live root, QA lanes, isolated worktree roots), and
"how many serves run against this root, on which code" needs a file answer. A crash leaves the row behind
DELIBERATELY: a registry that is only correct when every process dies politely is wrong exactly when it matters,
so liveness is classified at read time (``liveness``), never trusted from the file.

The directory is shared with two other file shapes a serve leaves (the end-reason sidecar and the stderr log, see
``end_records``); their suffixes live here so the one row scan (``listing``) can tell all three apart.

``serve_instances/`` MUST NOT be added to any freshness fingerprint: rows appear and vanish at every serve boot
and exit, which inside a fingerprint would hold the read-model cache cold and make the stream emit
``state.reconciled`` on every restart.

``hermes_home`` is the home this process resolved AT REGISTRATION, an observability fact and not per-turn truth.
Three states, kept apart: a path (this home), ``null`` (resolution failed), an ABSENT key (the row predates the
field). Nothing classifies on it. The CALLER resolves it; this module imports no ``hermes_constants``.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from agent_runtime.install_roots import SERVE_INSTANCES_DIRNAME, store_identity
from agent_runtime.serve.lifecycle.serve_lifecycle import registration_lock
from agent_runtime.serve.registry.liveness import ProcessProbe, default_process_probe, safe_probe
from agent_runtime.vocabulary import now_iso, write_json_atomic

__layer__ = "stores"

__all__ = [
    "NON_ROW_SUFFIXES",
    "SERVE_ENDED_SUFFIX",
    "SERVE_INSTANCE_SCHEMA_VERSION",
    "SERVE_STDERR_SUFFIX",
    "ServeInstanceRegistration",
    "pid_from_filename",
    "read_record",
    "register_serve_instance",
    "serve_instance_path",
    "serve_instances_dir",
    "unregister_serve_instance",
]

SERVE_INSTANCE_SCHEMA_VERSION = 1

#: The end-reason sidecar's filename tail, ``serve_instances/<pid>.ended.json``. It shares the row's directory on
#: purpose (one place to create, sandbox and exclude from fingerprints); the price is that the row scan must tell
#: two shapes apart, which a naive ``*.json`` glob does not.
SERVE_ENDED_SUFFIX = ".ended.json"

#: The service runtime's own stderr, ``serve_instances/<pid>.stderr.log``. Not ``.json`` so the row glob cannot
#: see it, yet named and pinned by a test: "the glob happens not to match" survives only until the glob widens.
SERVE_STDERR_SUFFIX = ".stderr.log"

#: Everything in this directory that is NOT a registry row.
NON_ROW_SUFFIXES = (SERVE_ENDED_SUFFIX, SERVE_STDERR_SUFFIX)

#: Bounded retry budget for removing a row on a clean exit (~0.5s). Sized for the AV/indexer handle window on
#: Windows (tens of milliseconds): long enough to lose the race, too short to justify waiting longer.
UNREGISTER_ATTEMPTS = 20
UNREGISTER_RETRY_DELAY_SECONDS = 0.025

#: argv is a HINT, capped hard: this file is pasted into reports, and argv on other harness lanes carries message text.
_ARGV_HINT_TOKEN_CAP = 8
_ARGV_HINT_CHAR_CAP = 200


@dataclass(frozen=True, slots=True)
class ServeInstanceRegistration:
    """What registration did. Never raises; the outcome is the report."""

    #: ``registered`` | ``error:<reason>``
    outcome: str
    pid: int
    boot_id: str
    path: str

    @property
    def registered(self) -> bool:
        return self.outcome == "registered"

    def payload(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "pid": self.pid,
            "boot_id": self.boot_id,
            "path": self.path,
        }


def serve_instances_dir(store_root: Path | str) -> Path:
    return Path(store_root) / SERVE_INSTANCES_DIRNAME


def serve_instance_path(store_root: Path | str, pid: int) -> Path:
    return serve_instances_dir(store_root) / f"{int(pid)}.json"


def read_record(path: Path) -> dict[str, Any] | None:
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


def register_serve_instance(
    store_root: Path | str,
    *,
    transport: str = "stdio",
    build: dict[str, Any] | None = None,
    pid: int | None = None,
    boot_id: str | None = None,
    argv: list[str] | None = None,
    probe: ProcessProbe | None = None,
    port: int | None = None,
    socket_started_at: str | None = None,
    hermes_home: str | None = None,
    service: bool = False,
    starter_pid: int | None = None,
) -> ServeInstanceRegistration:
    """Announce this serve under *store_root*. Best effort, always reported.

    ``port`` / ``socket_started_at`` / ``hermes_home`` / ``service`` / ``starter_pid`` are additive fields that are
    ALWAYS written (``null`` or ``False`` when absent): a conditional key could not tell "this serve has none"
    from "this row predates the field". ``transport`` becomes ``stdio+socket`` on the serve that won the per-root
    socket lock, so discovery reads the port off the row whose liveness it already classified. ``service`` says
    whether the runtime outlives the stdin it started on (a client deciding to attach or start one needs it);
    ``starter_pid`` is the pid that STARTED the process, not its parent now (a detached service is reparented),
    and ``None`` for an adopter. A caller whose home resolution failed passes ``None``, written as ``null`` and
    never as an empty string, which reads like a path.
    """

    resolved_pid = int(pid if pid is not None else os.getpid())
    resolved_boot_id = boot_id or uuid.uuid4().hex
    path = serve_instance_path(store_root, resolved_pid)
    prober = probe or default_process_probe()
    record = {
        "schema_version": SERVE_INSTANCE_SCHEMA_VERSION,
        "pid": resolved_pid,
        "boot_id": resolved_boot_id,
        "transport": transport,
        "port": None if port is None else int(port),
        "socket_started_at": socket_started_at,
        "store_root": str(store_root),
        # RT-NAMESPACE-STAMP / -OWNER-INSTALL-STAMP: always written — the namespace id ("" for the base
        # root) and `install {base_root, edition}`: one shared store, served by either edition.
        **store_identity(),
        "hermes_home": None if hermes_home is None else str(hermes_home),
        "service": bool(service),
        "starter_pid": None if starter_pid is None else int(starter_pid),
        "started_at": now_iso(),
        # The identity baseline the recycled-pid check compares against; null when the OS would not say, so the
        # reader knows the check is unavailable rather than passing by default.
        "started_at_ticks": safe_probe(lambda: prober.start_time(resolved_pid)),
        "argv_hint": _argv_hint(argv if argv is not None else list(sys.argv)),
        "build": dict(build) if isinstance(build, dict) else None,
    }
    try:
        with registration_lock(path.parent):
            write_json_atomic(path, record)
    except Exception as exc:
        return ServeInstanceRegistration(
            outcome=f"error:{type(exc).__name__}",
            pid=resolved_pid,
            boot_id=resolved_boot_id,
            path=str(path),
        )
    return ServeInstanceRegistration(
        outcome="registered",
        pid=resolved_pid,
        boot_id=resolved_boot_id,
        path=str(path),
    )


def unregister_serve_instance(
    store_root: Path | str,
    *,
    pid: int | None = None,
    attempts: int = UNREGISTER_ATTEMPTS,
    retry_delay_seconds: float = UNREGISTER_RETRY_DELAY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Remove this serve's row on a clean exit. True when a file was removed.

    Retries a transiently LOCKED file, the ordinary case on Windows (the AV/indexer holds a fresh file for tens of
    milliseconds and ``unlink`` fails with WinError 32): a drain that left its row behind advertised a serve that
    had just gone. FileNotFoundError is NOT retried; already gone is a state. Never raises: a runtime on its way
    down must not fail on bookkeeping.
    """

    resolved_pid = int(pid if pid is not None else os.getpid())
    path = serve_instance_path(store_root, resolved_pid)
    total = max(1, int(attempts))
    for attempt in range(total):
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False
        except OSError:
            if attempt + 1 >= total:
                return False
            sleep(max(0.0, float(retry_delay_seconds)))
    return False  # pragma: no cover - loop always returns


def _argv_hint(argv: list[str]) -> str:
    tokens = [str(item) for item in argv[:_ARGV_HINT_TOKEN_CAP]]
    if tokens:
        tokens[0] = Path(tokens[0]).name
    return " ".join(tokens)[:_ARGV_HINT_CHAR_CAP]

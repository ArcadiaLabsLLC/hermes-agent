"""The serve's records on disk: its registry row, the boot prunes, its stderr log and its end reason.

In boot order (``ServeSession._boot_and_serve``): the row is written, the ``--service`` stderr log
is armed, the stale rows are pruned, the end-reason recorder is armed beside its own prune and the
revoked-device prune. :func:`unregister_row` takes the row back on every clean exit. Everything here
is best effort: bookkeeping must never be the thing that fails a boot or an exit.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from hermes_cli.harness_parts.serve.boot_steps import best_effort
from hermes_cli.harness_parts.serve.end_reason import (
    _install_console_ctrl_reason_handler,
    _install_signal_reason_handlers,
    _ServeEndReason,
)

__layer__ = "lanes"

__all__ = [
    "arm_end_reason",
    "open_service_stderr_log",
    "prune_revoked_devices",
    "prune_stale_rows",
    "register_row",
    "unregister_row",
]

Log = Callable[[dict[str, Any]], None]


def _resolved_home() -> str | None:
    """WHICH home this serve resolved (D-3); one store root is shared by serves on different homes."""

    from hermes_constants import get_hermes_home

    return str(get_hermes_home())


def register_row(shell: Any, store_root: Path | None, *, transport: str, build: dict[str, Any],
                 boot_id: str, socket_server: Any, service: bool, starter_pid: int | None) -> dict[str, Any]:
    """Write this serve's registry row; returns the ready frame's ``instance`` block.

    DISCOVERY: several runtime roots coexist on one machine (QA lanes, worktree roots), and the row
    answers "how many serves run against this root, on what code". A clean exit removes it; a crash
    leaves it, which is why liveness is proven at READ time. The socket fields ride the same row, so
    a client reads the port from an instance whose liveness the registry just classified. ``service``
    and ``starter_pid`` (L-h item 3) are on the row because an attach-first client reads it BEFORE it
    dials anything.
    """

    if store_root is None:
        return {"outcome": "error:root_unresolved"}
    return best_effort(lambda: shell.register_instance(
        store_root,
        transport=transport,
        build=build,
        boot_id=boot_id,
        port=socket_server.port if socket_server is not None else None,
        socket_started_at=socket_server.started_at if socket_server is not None else None,
        hermes_home=best_effort(_resolved_home),
        service=service,
        starter_pid=starter_pid,
    ), fallback=lambda exc: {"outcome": f"error:{type(exc).__name__}"})


def open_service_stderr_log(shell: Any, store_root: Path | None, *, service: bool, boot_id: str,
                            build: dict[str, Any]) -> Any:
    """RL-19: a ``--service`` runtime keeps its own stderr in a file; ``None`` for every other serve.

    Armed BEFORE the row prune (RO-3: the prune's per-row verdicts must land somewhere readable on a
    service) and before the end-reason recorder (its sidecar prune floors this family too, and this
    boot's log must be the newest). A serve started the old way is a child whose parent reads its
    stderr as frames, so moving that output into a file would take it from the process that asked.
    """

    if not service or store_root is None:
        return None
    return best_effort(lambda: shell.open_stderr_log(store_root, boot_id=boot_id, build=build))


def prune_stale_rows(shell: Any, store_root: Path | None, *, log: Log, boot_id: str) -> None:
    """Drop the registry rows that are provably wreckage, AFTER this serve's own row exists.

    A boot is a write moment, and the evidence does not vanish: every row's verdict, deleted and
    kept alike, goes onto the service log by ``boot_id`` (RO-3: one ``serve_registry_pruned`` line
    per row removed or refused, through *log*). Only ``stale_dead_pid`` is pruned, the registry's
    own rule: a recycled pid or a probe that could not answer is never deleted. Silent when it found
    nothing to do, so a quiet machine's log stays quiet. Tidiness plus forensics, not a correctness
    fix: discovery already returns only rows classified ``live``.
    """

    if store_root is None:
        return

    def _prune() -> None:
        report = shell.prune_stale_instances(store_root, emit=log, boot_id=boot_id)
        if report.get("deleted_count") or any("error" in row for row in report.get("kept") or ()):
            log({"event": "serve_instances_pruned", "boot_id": boot_id, "pid": os.getpid(), **report})

    best_effort(_prune)


def arm_end_reason(shell: Any, store_root: Path | None, *, record: bool, boot_id: str) -> Any:
    """RL-16: arm the end-reason recorder and prune old reasons; ``None`` when not asked for.

    Here, after the row (the recorder writes into the directory the row created) and before
    ``ready`` (from then on this runtime can be killed, and an ending it cannot record is an ending
    nobody can explain). The ``atexit`` hook is the floor: a route no other mechanism knows still
    leaves ``unknown_exit`` rather than silence. Nothing consumes a reason, so the prune keeps the
    directory from growing for the life of the machine.
    """

    if not record or store_root is None:
        return None
    recorder = _ServeEndReason(store_root, boot_id=boot_id)
    _install_console_ctrl_reason_handler(recorder)
    _install_signal_reason_handlers(recorder)
    import atexit

    atexit.register(recorder.write)
    best_effort(lambda: shell.prune_ended(store_root))
    return recorder


def prune_revoked_devices(store_root: Path | None) -> None:
    """RL-23: delete revoked device rows past their retention, on every boot.

    Not gated on the end-reason flag: the device store is the root's however the runtime was
    started. Only revoked rows past the retention are candidates, so a live credential never is.
    """

    if store_root is None:
        return

    def _prune() -> None:
        from agent_runtime.devices import prune_revoked_devices as _prune_revoked

        _prune_revoked(store_root)

    best_effort(_prune)


def unregister_row(shell: Any, store_root: Path | None, *, log: Log, boot_id: str, reason: str) -> None:
    """Drop this serve's registry row on a clean exit. Idempotent, never raises.

    *reason* names WHICH ending removed the row. ``serve_instance_unregistered`` (RS-3) dates the
    instant this runtime stopped advertising itself, which a contender's ``lock_held_by`` is read
    against; a clean exit that leaves its row behind is reported, not swallowed, because the next
    client's discovery would try to connect to it.
    """

    if store_root is None:
        return

    def _unregister() -> None:
        removed, row_path = shell.unregister_instance(store_root)
        if row_path is None:
            return  # nothing was advertised (an embedded shell)
        if removed:
            event = "serve_instance_unregistered"
        elif row_path.exists():
            event = "serve_instance_unregister_failed"
        else:
            return
        log({"event": event, "boot_id": boot_id, "pid": os.getpid(), "reason": reason, "path": str(row_path)})

    best_effort(_unregister)

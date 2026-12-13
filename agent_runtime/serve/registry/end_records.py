"""What a runtime leaves beside its row: the end-reason sidecar and the stderr log, both floored at boot.

A row says a runtime is here. Two more files in ``serve_instances/`` say what it did:

* ``<pid>.ended.json`` (RL-16) names why the runtime ended, written on any end it can observe. It is a SEPARATE
  file because a clean exit removes the row and the reason must outlive that. **Absence is a reading**:
  ``TerminateProcess`` runs no code, so a stale row with no sidecar says "something killed this without asking";
  nothing may write a placeholder for an end it did not observe. Every writer here is best effort and never raises:
  the callers are processes on their way down.
* ``<pid>.stderr.log`` (RL-19) is what a ``--service`` runtime kept of its own stderr (the launcher starts it with
  all three stdio handles on DEVNULL, so otherwise every traceback goes nowhere). A TEXT log, never a record:
  nothing parses it beyond the header line, which names pid, boot_id, build and start so a file read cold still says
  whose it was. Per pid and truncated at boot; a recycled pid overwrites.

Both are written through this one module (one writer for the directory, ``write_json_atomic`` for the sidecar:
tmp-and-rename, LF-canonical, ACL-safe on Windows), and both are floored at boot by :func:`prune_serve_ended`.
Wiring the log handle to ``sys.stderr`` and the logging root stays the caller's job: that is process policy, and
this module owns files.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from agent_runtime.serve.registry.instance_row import (
    SERVE_ENDED_SUFFIX,
    SERVE_STDERR_SUFFIX,
    pid_from_filename,
    read_record,
    serve_instances_dir,
)
from agent_runtime.vocabulary import now_iso, write_json_atomic

__layer__ = "stores"

__all__ = [
    "SERVE_ENDED_RETENTION",
    "SERVE_STDERR_HEADER_PREFIX",
    "list_serve_ended",
    "list_serve_stderr_logs",
    "open_serve_stderr_log",
    "prune_serve_ended",
    "read_serve_ended",
    "serve_ended_path",
    "serve_stderr_log_path",
    "write_serve_ended",
]

#: How many records of each family survive a serve boot. Nothing ever deletes one for having been used, and a
#: machine that restarts its runtime a dozen times a day would grow the directory forever. Twenty is a forensic
#: window, not a quota: the launcher reads one (the pid on the stale row it just found), an operator
#: reconstructing a bad afternoon reads the tail.
SERVE_ENDED_RETENTION = 20

#: The first line of a stderr log, the only line the runtime's own code puts there; parsed back for the retention
#: ordering, which is why the format is a constant here.
SERVE_STDERR_HEADER_PREFIX = "# harness serve --service"

#: How much of a log to read looking for its header (under 200 bytes), so sorting a directory never pulls a
#: runtime's whole afternoon into memory.
_STDERR_HEADER_READ_BYTES = 4096


def serve_ended_path(store_root: Path | str, pid: int) -> Path:
    return serve_instances_dir(store_root) / f"{int(pid)}{SERVE_ENDED_SUFFIX}"


def serve_stderr_log_path(store_root: Path | str, pid: int) -> Path:
    return serve_instances_dir(store_root) / f"{int(pid)}{SERVE_STDERR_SUFFIX}"


def write_serve_ended(
    store_root: Path | str,
    *,
    reason: str,
    boot_id: str,
    pid: int | None = None,
    at: str | None = None,
) -> bool:
    """Record why this runtime ended. True when a file landed.

    Four keys and no more: the word, when, which boot, whose pid; every extra key is a fact about a process that
    no longer exists to be asked. Never raises. The caller is dying.
    """

    resolved_pid = int(pid if pid is not None else os.getpid())
    record = {
        "reason": str(reason),
        "at": at or now_iso(),
        "boot_id": str(boot_id),
        "pid": resolved_pid,
    }
    try:
        write_json_atomic(serve_ended_path(store_root, resolved_pid), record)
    except Exception:
        return False
    return True


def read_serve_ended(store_root: Path | str, pid: int) -> dict[str, Any] | None:
    """This pid's last word, or ``None`` — which is itself the reading."""

    return read_record(serve_ended_path(store_root, pid))


def list_serve_ended(store_root: Path | str) -> list[dict[str, Any]]:
    """Every sidecar under *store_root*, NEWEST FIRST, each carrying ``path``.

    Ordered by the record's own ``at`` and then by filename, never by mtime: a copied or restored directory has
    mtimes that say when the files were moved, and the value of these records is a timeline.
    """

    rows: list[dict[str, Any]] = []
    try:
        entries = sorted(serve_instances_dir(store_root).glob(f"*{SERVE_ENDED_SUFFIX}"))
    except OSError:
        return rows
    for entry in entries:
        row = dict(read_record(entry) or {})
        row["path"] = str(entry)
        if not isinstance(row.get("pid"), int):
            row["pid"] = pid_from_filename(Path(entry.name[: -len(SERVE_ENDED_SUFFIX)]))
        rows.append(row)
    rows.sort(key=lambda row: (row["at"] if isinstance(row.get("at"), str) else "", str(row.get("path") or "")), reverse=True)
    return rows


def open_serve_stderr_log(
    store_root: Path | str,
    *,
    boot_id: str,
    pid: int | None = None,
    build: Any = None,
    at: str | None = None,
) -> Any:
    """Open this runtime's stderr log, header written. ``None`` if it cannot (a runtime that cannot log still boots).

    Line-buffered UTF-8 with ``errors="replace"``: a crash's last partial line is worth more than a tidy buffer,
    and a byte sequence some library wrote must never raise inside the log that records crashes.
    """

    resolved_pid = int(pid if pid is not None else os.getpid())
    commit = build.get("commit") if isinstance(build, dict) else build
    header = " ".join(
        (
            SERVE_STDERR_HEADER_PREFIX,
            f"pid={resolved_pid}",
            f"boot_id={boot_id}",
            f"build={commit or 'unknown'}",
            f"started={at or now_iso()}",
        )
    )
    path = serve_stderr_log_path(store_root, resolved_pid)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "w", buffering=1, encoding="utf-8", errors="replace", newline="\n")
        handle.write(header + "\n")
    except Exception:
        return None
    return handle


def list_serve_stderr_logs(store_root: Path | str) -> list[dict[str, Any]]:
    """Every stderr log under *store_root*, NEWEST FIRST, each carrying ``path``.

    Ordered by the header's own ``started=`` stamp and then by filename, never by mtime: a log is APPENDED to for
    the life of its runtime, so its mtime says when it last spoke, while the question is which runtime is oldest.
    A file with no readable header sorts oldest and is pruned first: it is half-written or a shape this code does
    not know, and neither is what an operator is about to want.
    """

    rows: list[dict[str, Any]] = []
    try:
        entries = sorted(serve_instances_dir(store_root).glob(f"*{SERVE_STDERR_SUFFIX}"))
    except OSError:
        return rows
    for entry in entries:
        header = _read_first_line(entry)
        rows.append(
            {
                "path": str(entry),
                "pid": pid_from_filename(Path(entry.name[: -len(SERVE_STDERR_SUFFIX)])),
                "started": _header_field(header, "started"),
                "boot_id": _header_field(header, "boot_id"),
                "header": header,
            }
        )
    rows.sort(key=lambda row: (row["started"] if isinstance(row.get("started"), str) else "", str(row.get("path") or "")), reverse=True)
    return rows


def prune_serve_ended(
    store_root: Path | str, *, keep: int = SERVE_ENDED_RETENTION
) -> dict[str, Any]:
    """Floor BOTH forensic families at the newest *keep* records each.

    Called once at serve boot beside the row prune, for the mirror-image reason: that one exists because a crash
    leaves its row behind, this one because nothing ever consumes a reason. Deleting the OLDEST is the only safe
    direction. The two families are floored SEPARATELY, not as one pool: a machine that runs twenty service
    serves would otherwise evict every reason a non-service serve wrote. Blind to registry rows by construction
    (it globs the two non-row suffixes), which matters because it runs milliseconds after this serve wrote its own
    row and opened its own log, the NEWEST of their families and never a candidate.
    """

    limit = max(0, int(keep))
    deleted: list[dict[str, Any]] = []
    families: dict[str, dict[str, int]] = {}
    for kind, rows in (
        ("ended", list_serve_ended(store_root)),
        ("stderr", list_serve_stderr_logs(store_root)),
    ):
        gone = 0
        for row in rows[limit:]:
            try:
                Path(str(row.get("path"))).unlink()
            except OSError:
                # Including "still open by this very process" on Windows, where an open file cannot be
                # unlinked: keeping it is the right answer to that error.
                continue
            gone += 1
            deleted.append({"pid": row.get("pid"), "path": row.get("path"), "kind": kind})
        families[kind] = {
            "deleted_count": gone,
            "kept_count": max(0, len(rows) - gone),
        }
    return {
        "deleted": deleted,
        "deleted_count": len(deleted),
        "kept_count": sum(family["kept_count"] for family in families.values()),
        "families": families,
    }


def _read_first_line(path: Path) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            head = handle.read(_STDERR_HEADER_READ_BYTES)
    except OSError:
        return ""
    return head.split("\n", 1)[0].strip()


def _header_field(header: str, key: str) -> str | None:
    """``key=value`` out of the header line, or ``None``. Never raises."""

    if not header.startswith(SERVE_STDERR_HEADER_PREFIX):
        return None
    for token in header.split():
        name, sep, value = token.partition("=")
        if sep and name == key:
            return value or None
    return None

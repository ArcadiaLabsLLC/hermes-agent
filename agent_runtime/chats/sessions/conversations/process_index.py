"""The hermes half of the Launcher's machine-wide process index (D1.09).

The Launcher's hygiene sweep reaps a Hermes-shaped orphan that NO store names
and spares any process some store names. It reads one directory per user
account (``EterniaLauncher/lib/core/services/hermes/runtime/hygiene/
mission_process_index_io.dart``): ``%LOCALAPPDATA%\\EterniaLauncher\\process_index``,
else ``$HOME/.eternia_launcher/process_index``; one ``<pid>.json`` per process,
``{pid, started_at_ticks?, store_root, purpose, recorded_by_pid?}`` in that key
order, compact, as ``jsonEncode(MissionProcessIndexEntry.toJson())`` writes it
(the byte format is pinned by ``tests/fixtures/process_index/``, a copy of the
Launcher's ``test/fixtures/process_index/``).

hermes children that can outlive the serve were invisible to it. This module is
the ONE writer of hermes' entries: a spawn site calls :func:`record_child`
after the child exists, keeps the :class:`Entry` it answers, and hands that
entry to :func:`forget_child` when the child has ended. Identity is
pid + start, ``started_at_ticks`` in the serve register's unit
(``agent_runtime.vocabulary.process_start_ticks``, which the register reads too: centiseconds
since the epoch on Windows/macOS, ``/proc`` clock ticks on Linux -- the Launcher's
``missionServeObservedStart``). A forget removes only the file that still holds
the entry its caller recorded (this process, that start), never another writer's
nor another caller's entry for a reused pid. Nothing here raises: a
spawn must never fail because a note could not be kept. The serve itself is
not written here (the Launcher knows it by its own register).
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from agent_runtime.vocabulary import process_start_ticks

__layer__ = "stores"

#: The Launcher's ``MissionProcessPurpose.hermesChild`` wire word.
PURPOSE_HERMES_CHILD = "hermes_child"

@dataclass(frozen=True, slots=True)
class Entry:
    pid: int
    store_root: str
    purpose: str
    started_at_ticks: int | None = None
    recorded_by_pid: int | None = None

    def to_json_text(self) -> str:
        """The Launcher's ``jsonEncode(toJson())`` bytes: key order, null keys omitted, compact."""
        payload: dict[str, object] = {"pid": self.pid}
        if self.started_at_ticks is not None:
            payload["started_at_ticks"] = self.started_at_ticks
        payload["store_root"] = self.store_root
        payload["purpose"] = self.purpose
        if self.recorded_by_pid is not None:
            payload["recorded_by_pid"] = self.recorded_by_pid
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def resolve_index_directory(environment: Mapping[str, str]) -> Path | None:
    """The Launcher's ``LocalMissionProcessIndex.defaultRoot`` rule, over ``environment``."""
    local_app_data = str(environment.get("LOCALAPPDATA") or "").strip()
    if local_app_data:
        return Path(local_app_data) / "EterniaLauncher" / "process_index"
    home = str(environment.get("HOME") or "").strip()
    if home:
        return Path(home) / ".eternia_launcher" / "process_index"
    return None


def index_directory() -> Path | None:
    """This account's index directory, or None when neither variable resolves."""
    return resolve_index_directory(os.environ)


def _store_root_text() -> str:
    try:
        from agent_runtime.install_roots import roots

        return str(roots.store_root())
    except Exception:  # unknown store reads as SOME OTHER store's: the sparing direction
        return ""


def record_child(pid: int | None, *, purpose: str = PURPOSE_HERMES_CHILD, started_at_ticks: int | None = None,
                 store_root: str | None = None) -> Entry | None:
    """Write ``<pid>.json`` atomically; the entry, or None when nothing was written. Never raises."""
    try:
        directory = index_directory()
        if directory is None or not isinstance(pid, int) or pid <= 0:  # a pid-less handle: nothing to name
            return None
        ticks = started_at_ticks if started_at_ticks is not None else process_start_ticks(pid)
        entry = Entry(
            pid=int(pid), store_root=_store_root_text() if store_root is None else store_root,
            purpose=purpose, started_at_ticks=ticks, recorded_by_pid=os.getpid(),
        )
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{entry.pid}.json"
        staged = directory / f".{entry.pid}.{os.getpid()}.{threading.get_ident()}.tmp"
        staged.write_text(entry.to_json_text(), encoding="utf-8")
        os.replace(staged, target)
        return entry
    except Exception:
        return None


def forget_child(entry: Entry | None) -> bool:
    """Unlink ``entry``'s file, the one :func:`record_child` answered, if it still names that identity. Never raises."""
    try:
        if not isinstance(entry, Entry):
            return False
        directory = index_directory()
        if directory is None:
            return False
        target = directory / f"{entry.pid}.json"
        try:
            current = json.loads(target.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            current = None
        if isinstance(current, dict) and (
            current.get("recorded_by_pid") != entry.recorded_by_pid
            or current.get("started_at_ticks") != entry.started_at_ticks
        ):
            return False  # rewritten since: a newer process, or another writer, owns the pid now
        target.unlink()
        return True
    except Exception:
        return False


__all__ = [
    "PURPOSE_HERMES_CHILD",
    "Entry",
    "forget_child",
    "index_directory",
    "process_start_ticks",
    "record_child",
    "resolve_index_directory",
]

"""PID plus creation time: uncertain receipts do not mistake PID reuse for work.

A subprocess worker's identity is its OS pid and creation time. An in-process
worker (:mod:`.in_process_peer`, the phone profile) has no process of its own,
so it records this process's pid and a per-worker generation instead, and the
evidence for it is the worker itself, looked up in :data:`_IN_PROCESS` (:class:`_InProcessWorkers`).
"""
from __future__ import annotations

import os
import threading
import time
import weakref
from dataclasses import dataclass
from enum import Enum

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"


class _InProcessWorkers:
    """This process's in-process workers by identity (dropped when collected), and the last generation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._workers: weakref.WeakValueDictionary[tuple[int, float], object] = weakref.WeakValueDictionary()
            self._last_generation = 0.0

    def identify(self, worker: object) -> tuple[int, float]:
        with self._lock:
            self._last_generation = max(time.time(), self._last_generation + 1e-3)
            identity = (os.getpid(), self._last_generation)
            self._workers[identity] = worker
        return identity

    def get(self, identity: tuple[int, float]) -> object | None:
        return self._workers.get(identity)


_IN_PROCESS = _InProcessWorkers()
register_process_state(__name__, _IN_PROCESS.reset, holds=("_IN_PROCESS",))


def in_process_identity(worker: object) -> tuple[int, float]:
    """A fresh ``(pid, generation)`` for an in-process worker, registered as its evidence."""
    return _IN_PROCESS.identify(worker)


def execution_possible(pid: int, created: float) -> bool:
    if pid <= 0 or created <= 0:
        return True
    worker = _IN_PROCESS.get((pid, created)) if pid == os.getpid() else None
    if worker is not None:
        return bool(worker.execution_possible)
    # A generation no longer registered never equals this process's creation time, so
    # the process table below answers False for a collected in-process worker too.
    try:
        import psutil
    except ModuleNotFoundError:
        # No process table (the phone profile ships no psutil): every worker there is
        # in-process, so a foreign pid is a previous app process, and it is gone.
        return False
    try:
        process = psutil.Process(pid)
        return process.create_time() == created and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return True


WORKER_READY_METHOD = "runtime.worker.ready"


class TreeStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    ROOT_GONE = "root_gone"
    ROOT_REUSED = "root_reused"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ProcessTreeEvidence:
    root: tuple[int, float]
    identities: tuple[tuple[int, float], ...]
    rss_bytes: int | None
    status: TreeStatus


def observe_process_tree(root: tuple[int, float]) -> ProcessTreeEvidence:
    """Observe the owned root and descendants; unavailable RSS is never zero.

    Creation-time checks fence PID reuse before and after each memory read.
    The spawn root remains the containment authority; child identity does not
    replace it. A partial enumeration cannot claim an aggregate RSS.
    """
    def empty(status):
        return ProcessTreeEvidence(root, (), None, status)

    try:
        import psutil
    except ImportError:  # the phone profile omits psutil: the tree cannot be read
        return empty(TreeStatus.UNAVAILABLE)

    try:
        owner = psutil.Process(root[0])
        if owner.create_time() != root[1]:
            return empty(TreeStatus.ROOT_REUSED)
        processes = [owner, *owner.children(recursive=True)]
    except psutil.NoSuchProcess:
        return empty(TreeStatus.ROOT_GONE)
    except psutil.Error:
        return empty(TreeStatus.UNAVAILABLE)
    identities = []
    rss = 0
    complete = True
    seen = set()
    for process in processes:
        try:
            identity = (process.pid, process.create_time())
            if identity in seen:
                continue
            try:
                memory = process.memory_info().rss
            except psutil.Error:
                memory = 0
                complete = False
            if psutil.Process(process.pid).create_time() != identity[1]:
                complete = False
                continue
            seen.add(identity)
            identities.append(identity)
            rss += memory
        except psutil.Error:
            complete = False
    try:
        if psutil.Process(root[0]).create_time() != root[1]:
            return empty(TreeStatus.ROOT_REUSED)
    except psutil.NoSuchProcess:
        return empty(TreeStatus.ROOT_GONE)
    except psutil.Error:
        return empty(TreeStatus.UNAVAILABLE)
    return ProcessTreeEvidence(root, tuple(identities), rss if complete else None,
                               TreeStatus.COMPLETE if complete else TreeStatus.PARTIAL)


def worker_ready_frame() -> dict:
    """The executing interpreter reports its own existing PID/create-time identity."""
    try:
        import psutil
    except ImportError as exc:  # only a worker child sends this frame; the phone runs none in a process
        raise RuntimeError("worker_ready_frame needs psutil for the worker's create time") from exc

    return {"jsonrpc": "2.0", "method": WORKER_READY_METHOD,
            "params": {"worker_pid": os.getpid(), "worker_created": psutil.Process().create_time()}}

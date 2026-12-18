"""The runtime's named cross-process locks: each is a lock-file path under the install's lock folder, held
through :func:`agent_runtime.vocabulary.file_locks.hold_file_lock` with the configured deadline. The platform split and the
deadline loop live there, once."""

from __future__ import annotations

import contextlib
import hashlib
import threading
from pathlib import Path
from typing import Iterable, Iterator

from agent_runtime.vocabulary.file_locks import hold_file_lock
from agent_runtime.install_roots import paths
from agent_runtime.store.locations import lock_dir

__layer__ = "stores"


def _file_lock(path: Path, *, timeout_seconds: float | None = None):
    """``path`` held under :func:`hold_file_lock`, the deadline defaulting to the configured one."""
    return hold_file_lock(path, timeout_seconds=_lock_timeout_seconds(timeout_seconds))


@contextlib.contextmanager
def chat_history_admission_lock(session_scope: str) -> Iterator[None]:
    """Order send acceptance and history edits before either enters its writer."""
    digest = hashlib.sha256(session_scope.encode("utf-8")).hexdigest()
    with _file_lock(paths.store_root() / "chat_history_locks" / f"{digest}.lock",
                    timeout_seconds=2.0):
        yield


@contextlib.contextmanager
def chat_history_mutation_lock(session_scope: str) -> Iterator[None]:
    """An active history writer, distinct from the brief send admission mutex."""
    digest = hashlib.sha256(session_scope.encode("utf-8")).hexdigest()
    with _file_lock(paths.store_root() / "chat_history_locks" / f"{digest}.writer",
                    timeout_seconds=0.0):
        yield


# S54 removed ``tick_lock``: the ticker it guarded went with the mission lane.
# ``task_lock`` stays -- it still has callers.
#
# S66 removed ``run_lock`` and ``incident_lock``. They were orphaned by S65's
# own cuts, not by an older wave: ``RunStore``/``IncidentStore`` became
# historical READERS there (``update`` / ``list_for_task`` / ``open`` / ``close``
# retired), and a reader needs no write lock. Receiver-aware scan at that HEAD
# found zero references to either name outside its own definition — not even a
# test.

@contextlib.contextmanager
def task_lock(task_id: str) -> Iterator[None]:
    with _file_lock(lock_dir() / f"task_{task_id}.lock"):
        yield


@contextlib.contextmanager
def batch_landing_lock() -> Iterator[None]:
    """One batch landing at a time on this machine (dispatcher plan §3.3): never waits, refuses at once."""
    with _file_lock(lock_dir() / "batch_landing.lock", timeout_seconds=0.0):
        yield


@contextlib.contextmanager
def board_lock(board_id: str) -> Iterator[None]:
    with _file_lock(lock_dir() / "boards" / f"{paths.safe_path_token(board_id)}.lock"):
        yield


@contextlib.contextmanager
def slot_worktrees_lock(workspace_id: str, slot: str) -> Iterator[None]:
    """One repo slot's worktree ledger (``agent_runtime.workspaces.slots.slot_worktrees``)."""
    token = f"{paths.safe_path_token(workspace_id)}.{paths.safe_path_token(slot)}"
    with _file_lock(lock_dir() / "slot_worktrees" / f"{token}.lock"):
        yield


@contextlib.contextmanager
def office_lock(workspace_id: str) -> Iterator[None]:
    with realm_write_lock(), _file_lock(lock_dir() / "office" / f"{paths.safe_path_token(workspace_id)}.lock"):
        yield


@contextlib.contextmanager
def persona_chat_mint_lock(key_digest: str) -> Iterator[None]:
    """Serialize one chat-root mint idempotency key across CLI/serve processes."""
    with _file_lock(
        lock_dir()
        / "persona_chat_mints"
        / f"{paths.safe_path_token(key_digest)}.lock"
    ):
        yield


@contextlib.contextmanager
def persona_chat_instance_lock(persona_instance_id: str) -> Iterator[None]:
    """Serialize chat-root selection changes for one persona instance."""
    with _file_lock(
        lock_dir()
        / "persona_chat_instances"
        / f"{paths.safe_path_token(persona_instance_id)}.lock"
    ):
        yield


@contextlib.contextmanager
def agent_create_lock(key_digest: str) -> Iterator[None]:
    """Serialize one ``runtime.agent.create`` idempotency key across processes.

    Nothing else in the runtime takes this lock, which is what lets the office
    lock be acquired INSIDE it (``upsert_actor``) without minting a new
    deadlock order: no path ever waits on an agent-create lock while holding an
    office one.
    """
    with _file_lock(
        lock_dir()
        / "agent_creates"
        / f"{paths.safe_path_token(key_digest)}.lock"
    ):
        yield


def _staffing_digest(key: tuple[str, str, str]) -> str:
    return hashlib.sha256("\0".join(key).encode("utf-8")).hexdigest()


@contextlib.contextmanager
def agent_staffing_locks(keys: Iterable[tuple[str, str, str]]) -> Iterator[None]:
    """The staffing fence of one or more agents: each ``(install_id, persona_id, workspace_id)`` key held
    in sorted digest order, so two holders of overlapping sets never wait on each other in a cycle
    (RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE).

    Held from a "reuse idle, else place" read through the write that acts on it: the first send's
    allocation, a chat move and the add-instance tool. No client scope in the key: every account of the
    install shares one fence per agent and workspace. Taken inside a turn's accept receipt lock and
    outside the place, mint and move locks, never the other way round.
    """
    with contextlib.ExitStack() as held:
        for digest in sorted({_staffing_digest(tuple(str(part) for part in key)) for key in keys}):
            held.enter_context(_file_lock(lock_dir() / "agent_staffing" / f"{digest}.lock"))
        yield


def agent_staffing_lock(install_id: str, persona_id: str, workspace_id: str):
    """:func:`agent_staffing_locks` for one agent in one workspace."""
    return agent_staffing_locks([(install_id, persona_id, workspace_id)])


@contextlib.contextmanager
def workspace_create_lock(key_digest: str) -> Iterator[None]:
    """Serialize one non-activating workspace creation gesture."""
    with _file_lock(lock_dir() / "workspace_creates" / f"{paths.safe_path_token(key_digest)}.lock"):
        yield


_realm_writers = threading.local()


@contextlib.contextmanager
def realm_write_lock() -> Iterator[None]:
    """Cross-process realm writer, nested by the same thread and store only.

    Assignment, sync, repair and selection share one acquisition order. The
    underlying OS lock is non-reentrant. A second process must acquire it.
    """
    import os

    path = lock_dir() / "realm_writer.lock"
    key = os.getpid(), path
    active = getattr(_realm_writers, "active", None)
    if active == key:
        yield
        return
    with _file_lock(path):
        _realm_writers.active = key
        try:
            yield
        finally:
            _realm_writers.active = active


@contextlib.contextmanager
def workspace_realm_assign_lock() -> Iterator[None]:
    """Ownership changes always enter the installation writer before the non-reentrant assignment lock."""
    with realm_write_lock(), _file_lock(lock_dir() / "workspace_realm_assign.lock"):
        yield


@contextlib.contextmanager
def realm_repo_folders_lock() -> Iterator[None]:
    """The realm id -> ``repos/`` folder mapping (``workspace_slot_clone_home``): read, fix and write in one step."""
    with _file_lock(lock_dir() / "realm_repo_folders.lock"):
        yield


@contextlib.contextmanager
def chat_turn_reservation_lock(key_digest: str) -> Iterator[None]:
    """Serialize one ``turn_request_id``'s ACCEPT decision across processes.

    Held for microseconds and around no other lock. The chat-root lease — the
    one a turn actually contends on — is taken later, on the WORKER, long after
    this has been released, so this cannot participate in a lock order at all.
    That is deliberate: an accept that waited on the chat lease would turn the
    reader loop's fast ack into a blocking call for the exact duration of the
    turn already running, which is the property the RPC lane exists to avoid.
    """
    with _file_lock(
        lock_dir()
        / "chat_turns"
        / f"{paths.safe_path_token(key_digest)}.lock"
    ):
        yield


@contextlib.contextmanager
def chat_turn_settle_lock(settle_id: str) -> Iterator[None]:
    """Serialize one settle record's read-modify-write (record, push, ack)."""
    with _file_lock(
        lock_dir() / "chat_turn_settles" / f"{paths.safe_path_token(settle_id)}.lock"
    ):
        yield


@contextlib.contextmanager
def chat_root_send_queue_lock(root_session_id: str) -> Iterator[None]:
    """Serialize one chat root's send queue (enqueue, position, run, remove).

    Held for a directory read and one file write, never across a turn, and
    never around the chat-root lease: the queue runner takes it, releases it,
    then runs the turn.
    """
    with _file_lock(
        lock_dir()
        / "chat_root_send_queue"
        / f"{paths.safe_path_token(root_session_id)}.lock"
    ):
        yield


@contextlib.contextmanager
def chat_root_config_lock(root_session_id: str) -> Iterator[None]:
    """Serialize every read-modify-write of one chat root's ``model_config`` (the standing rule's
    compare-and-set, the chat model override, a move's owner rewrite, a resumed mint's meta), so no
    writer replaces the config with a copy read before another writer's change.

    Leaf lock, held for one row read and one write: never across a turn and never around anything
    else. Taken inside the chat-root lease where a writer holds one (lease -> config), never the other
    way round.
    """
    with _file_lock(lock_dir() / "chat_root_configs" / f"{paths.safe_path_token(root_session_id)}.lock"):
        yield


@contextlib.contextmanager
def archive_lock() -> Iterator[None]:
    with _file_lock(lock_dir() / "archive.lock"):
        yield


@contextlib.contextmanager
def agent_record_write_lock(kind: str, record_id: str) -> Iterator[None]:
    """Serialize a persona/instance row write, including character CAS.

    Leaf lock: callers may hold office or chat locks; no code inside this lock
    acquires those locks or emits events. It is distinct from chat-root leases.
    """
    with realm_write_lock(), _file_lock(lock_dir() / "agent_records" / kind / f"{paths.safe_path_token(record_id)}.lock"):
        yield


def _lock_timeout_seconds(value: float | None) -> float:
    if value is not None:
        try:
            return max(0.01, float(value))
        except (TypeError, ValueError):
            return 15.0
    try:
        from agent_runtime.store.config import load_root_runtime_config

        return max(0.01, float(getattr(load_root_runtime_config(), "lock_acquire_timeout_seconds", 15) or 15))
    except Exception:
        return 15.0

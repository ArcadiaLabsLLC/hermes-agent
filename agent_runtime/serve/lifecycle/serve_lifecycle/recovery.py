"""Reconcile one runtime root and restart its authenticated owner on request."""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import process_alive
from agent_runtime.serve.registry.serve_auth import read_token
from agent_runtime.serve.registry.liveness import CLASSIFICATION_STALE_DEAD_PID, pid_alive
from agent_runtime.serve.registry.prune import prune_stale_serve_instances
from agent_runtime.serve.socket.serve_socket import ServeHelloProtocolError, ServeSocketClient, SocketTarget, resolve_socket_target
from agent_runtime.vocabulary.file_locks import HarnessLockUnavailable, hold_file_lock

__layer__ = "lanes"
__all__ = ["recover_serve"]


def recover_serve(
    root: Path,
    *,
    restart: bool,
    expected_boot_id: str | None,
    parent_pid: int | None,
    timeout: float,
    replacement_prefix: Sequence[str],
) -> dict[str, Any]:
    """Answer from the register and an authenticated boot. Serialize restart requests per root."""
    started = time.monotonic()
    requested = resolve_socket_target(root) if restart and expected_boot_id is None else None
    expected = expected_boot_id if expected_boot_id is not None else (
        requested.boot_id if requested is not None else None
    )
    try:
        with hold_file_lock(root / ".serve-recovery.lock", timeout_seconds=timeout):
            pruned = prune_stale_serve_instances(root)["deleted_count"]
            try:
                result = _recover(root, restart, expected, parent_pid, started + timeout, replacement_prefix)
            except (OSError, ServeHelloProtocolError):
                result = _result("unavailable", "serve_transport_unavailable", previous_boot_id=expected)
            return {"schema_version": 1, "runtime_root": str(root), "pruned": pruned, **result}
    except (OSError, HarnessLockUnavailable):
        return {"schema_version": 1, "runtime_root": str(root), "pruned": 0,
                **_result("unavailable", "recovery_lock_unavailable")}


def _recover(
    root: Path, restart: bool, expected: str | None, parent_pid: int | None,
    deadline: float, replacement_prefix: Sequence[str],
) -> dict[str, Any]:
    target = resolve_socket_target(root, allow_stale=True)
    if target is None or (
        target.classification == CLASSIFICATION_STALE_DEAD_PID
        or (target.source == "owner_file" and target.pid is not None and pid_alive(target.pid) is False)
    ):
        return _result("no_session", previous_boot_id=expected)
    if not target.live:
        return _result("unavailable", target.classification, previous_boot_id=expected)

    connection = _connect_recovery_owner(root, target, deadline)
    if connection is None:
        return _result("unavailable", "owner_unverified", previous_boot_id=expected)
    try:
        version = _verify_recovery_boot(connection, target)
        if version is None:
            return _result("unavailable", "owner_unverified", previous_boot_id=expected)
        if not restart:
            return _result("running", target=target.payload())
        if expected is None or target.boot_id != expected:
            return _result("refused", "boot_changed", previous_boot_id=expected, target=target.payload())
        if version.get("service") is not True:
            return _result("refused", "not_durable", previous_boot_id=expected)
        bound = version.get("owner_bound")
        if type(bound) is not bool:
            return _result("unavailable", "update_needed", previous_boot_id=expected)
        if bound and (parent_pid is None or not process_alive(parent_pid)):
            return _result("refused", "owner_unverified", previous_boot_id=expected)
        verdict = _request_restart_drain(connection, expected, deadline)
        if verdict is not None:
            return verdict
    finally:
        connection.close()

    while time.monotonic() < deadline and target.pid is not None and pid_alive(target.pid) is True:
        time.sleep(0.05)
    if target.pid is None or pid_alive(target.pid) is not False:
        return _result("unavailable", "old_serve_exit_unconfirmed", previous_boot_id=expected)

    # The new serve competes for the same socket lock as every regular boot.
    # A concurrent winner is verified by the same handshake as our own child.
    _spawn_replacement_serve(replacement_prefix, parent_pid=parent_pid if bound else None)
    while time.monotonic() < deadline:
        replacement = resolve_socket_target(root)
        if replacement is not None and replacement.boot_id != expected:
            try:
                probe = _connect_recovery_owner(root, replacement, min(deadline, time.monotonic() + 2))
                if probe is not None:
                    try:
                        version = _verify_recovery_boot(probe, replacement)
                        if version is not None and version.get("owner_bound") is bound:
                            return _result("restarted", previous_boot_id=expected, target=replacement.payload())
                    finally:
                        probe.close()
            except (OSError, ServeHelloProtocolError):
                pass
        time.sleep(0.1)
    return _result("pending", "replacement_unconfirmed", previous_boot_id=expected)


def _result(status: str, reason: str | None = None, **facts: Any) -> dict[str, Any]:
    return {"ok": status in {"running", "no_session", "restarted"},
            "status": status, "reason": reason, **facts}


def _connect_recovery_owner(root: Path, target: SocketTarget, deadline: float) -> ServeSocketClient | None:
    token = read_token(root)
    remaining = deadline - time.monotonic()
    if not token or not target.boot_id or remaining <= 0:
        return None
    client = ServeSocketClient(target.host, target.port, timeout_seconds=remaining)
    try:
        client.connect()
        hello = client.hello(token=token, client="harness-serve-recover")
        if hello and hello.get("event") == "hello_ok" and (
            hello.get("pid"), hello.get("boot_id")
        ) == (target.pid, target.boot_id):
            return client
    except Exception:
        client.close()
        raise
    client.close()
    return None


def _verify_recovery_boot(connection: ServeSocketClient, target: SocketTarget) -> dict[str, Any] | None:
    connection.send({"op": "version", "id": "recover-version"})
    frame = connection.read_frame()
    if frame and frame.get("event") == "version" and (
        frame.get("pid"), frame.get("boot_id")
    ) == (target.pid, target.boot_id):
        return frame
    return None


def _request_restart_drain(connection: ServeSocketClient, expected: str, deadline: float) -> dict[str, Any] | None:
    connection.send({"op": "drain_for_restart", "force": True, "boot_id": expected, "id": "recover-drain"})
    while time.monotonic() < deadline:
        frame = connection.read_frame()
        if frame is None:
            break
        event = frame.get("event")
        match event:
            case "drain_complete":
                return None
            case "drain_deferred":
                return _result("refused", frame.get("held_by") or frame.get("reason"),
                               previous_boot_id=expected)
            case "error" | "drain_timeout" | "drain_abandoned":
                return _result("unavailable", event, previous_boot_id=expected)
    return _result("pending", "drain_unconfirmed", previous_boot_id=expected)


def _spawn_replacement_serve(prefix: Sequence[str], *, parent_pid: int | None) -> None:
    argv = [*prefix, "harness", "serve", "--ndjson", "--service"]
    if parent_pid is not None:
        argv.extend(("--parent-pid", str(parent_pid)))
    detach = {"creationflags": subprocess.DETACHED_PROCESS} if os.name == "nt" else {"start_new_session": True}
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach)

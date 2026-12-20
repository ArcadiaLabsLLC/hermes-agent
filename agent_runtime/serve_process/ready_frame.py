"""The ``ready`` frame a serve announces, and the prewarm thread started just before it.

``ready`` is stdio's greeting: every block on it is always present and states its own outcome,
never inferred from absence (a missing block would read as "old runtime").
"""

from __future__ import annotations

import logging
import os
from typing import Any, Callable, Iterable

from agent_runtime.serve_process.boot_greeting import GreetingBlocks
from agent_runtime.serve_process.constants import SERVE_SCHEMA_VERSION
from agent_runtime.serve_process.manifest import ops_manifest
from agent_runtime.install_roots import namespace_stamp
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["ready_frame", "start_prewarms"]


def ready_frame(greeting: GreetingBlocks, *, boot_id: str, service: bool, starter_pid: int | None,
                parent_pid: int | None, instance: dict[str, Any], socket: dict[str, Any],
                gateway: dict[str, Any], earned: dict[str, Any]) -> dict[str, Any]:
    """The ``ready`` frame, the sweeps' *earned* keys last.

    ``service`` and ``starter_pid`` (L-h item 3) tell a client whether closing its pipe DETACHES
    from a runtime that keeps going or KILLS it, and whether it started this process itself.
    ``socket`` is ``disabled``, ``listening`` with the port, ``lock_held_by`` with the winner's pid,
    or ``error:<reason>``; ``gateway`` likewise, never ``disabled`` for a listener the config asked
    for (R-L1). ``rpc`` is the method lane's manifest and ``ops`` the op lane's (TC-1/C-1): the
    server advertises, the client asserts.
    """

    from agent_runtime.serve import manifest as rpc_manifest

    frame: dict[str, Any] = {
        "event": "ready",
        "pid": os.getpid(),
        "schema_version": SERVE_SCHEMA_VERSION,
        "runtime_root": greeting.runtime_root,
        # RT-NAMESPACE-STAMP: the store's namespace id, "" for the base root (never the subject).
        "namespace": namespace_stamp(),
        "boot_id": boot_id,
        "service": service,
        "starter_pid": starter_pid,
        # ``--parent-pid``: the owner this runtime drains itself after; null = unwatched.
        "parent_pid": parent_pid,
        "build": greeting.build,
        "auth": greeting.auth,
        "install": greeting.install,
        "instance": instance,
        "socket": socket,
        "gateway": gateway,
        "rpc": rpc_manifest(),
        "ops": ops_manifest(transport="stdio", service=service),
    }
    frame.update(earned)
    return frame


def start_prewarms(steps: Iterable[Callable[[], Any] | None]) -> None:
    """Run the warmups on ONE daemon thread, in order, each isolated: an injected fake that raises
    must not cancel the step after it. Started before ``ready`` is announced; a thread start costs
    microseconds, so ``ready`` is not delayed."""

    steps = [step for step in steps if step is not None]
    if not steps:
        return

    def _prewarm_worker() -> None:
        for step in steps:
            try:
                step()
            except Exception:
                logging.getLogger(__name__).debug("serve prewarm step did not complete", exc_info=True)

    start_serve_thread(_prewarm_worker, name="harness-serve-prewarm")

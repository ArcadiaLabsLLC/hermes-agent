"""Gateway process and delivery state, a turn's profile read and the bundled platform names used by pairing.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE``
- ``FH-UP-THE-GATEWAY-PUBLISHES-BUNDLED-PLATFORM-NAMES``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "declare_async_delivery_channel",
    "hold_turn_profile",
    "pid_exists",
    "scan_bundled_platform_names",
]


def pid_exists(pid: int) -> bool:
    """``gateway.status._pid_exists`` — the serve registry (``liveness``) and ``running_work.ownership``'s
    PID identity read it here.

    A launch without the dependency environment (a worktree's launcher under a borrowed
    ``HERMES_HOME`` boots the bare store Python) cannot import ``gateway.status`` at all:
    ``utils`` pulls in ``ruamel``. Upstream's own fallback, the stdlib probe, answers then —
    an import failure is not "liveness unreadable", and reading it as that kept a dead
    serve's registry row counted busy (RT-NAMESPACE-BUSY-ON-AN-ENDED-SERVE-UNDER-A-WORKTREE-LAUNCHER)."""
    try:
        from gateway.status import _pid_exists
    except ImportError:
        from hermes_cli._subprocess_compat import pid_exists_stdlib as _pid_exists

    return _pid_exists(pid)


def declare_async_delivery_channel() -> None:
    """Set ``gateway.session_context._SESSION_ASYNC_DELIVERY`` True: this session CAN receive an async
    background completion. The partner of upstream's ``declare_stateless_channel``; the turn pipeline
    calls it only while this process's queued-send runner is alive."""
    from gateway.session_context import _SESSION_ASYNC_DELIVERY

    _SESSION_ASYNC_DELIVERY.set(True)


def hold_turn_profile(read):
    """``read`` (policy, config) is the one read of its profile the running turn resolves from."""
    from gateway.session_policy import _TURN_PROFILE

    return _TURN_PROFILE.set(read)


def scan_bundled_platform_names() -> set[str]:
    """Scan the bundled platform directories, excluding manifest aliases."""
    from gateway.config import Platform

    return Platform._scan_bundled_plugin_platforms()[0]

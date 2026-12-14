"""The gateway's process and delivery state: pid liveness, the async-delivery context variable and its sentinel, the pending-agent sentinel, and whether cron pools run here.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "cron_pools_present",
    "gateway_agent_pending_sentinel",
    "pid_exists",
    "scan_bundled_platform_names",
    "session_async_delivery_unset",
    "session_async_delivery_var",
]


def pid_exists(pid: int) -> bool:
    """``gateway.status._pid_exists`` — the serve registry (``liveness``), the dispatch store's
    boot sweep (``dispatch_store.delivery``) and ``running_work.ownership``'s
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


def session_async_delivery_var():
    """``gateway.session_context._SESSION_ASYNC_DELIVERY`` (the ContextVar itself) —
    read by ``delivery_capability``."""
    from gateway.session_context import _SESSION_ASYNC_DELIVERY

    return _SESSION_ASYNC_DELIVERY


def session_async_delivery_unset():
    """``gateway.session_context._UNSET`` (the sentinel) — read by ``delivery_capability``."""
    from gateway.session_context import _UNSET

    return _UNSET


def gateway_agent_pending_sentinel():
    """``gateway.run._AGENT_PENDING_SENTINEL`` — read by ``gateway_queue_status``."""
    from gateway.run import _AGENT_PENDING_SENTINEL

    return _AGENT_PENDING_SENTINEL


def cron_pools_present(scheduler: object) -> bool:
    """``cron.scheduler._parallel_pools`` non-empty — the per-home dispatch pools
    the ticker creates lazily on a home's first parallel tick and keeps until the
    home departs (``discard_parallel_pools``), read by
    ``running_work.lanes_process._cron_owned_here`` as durable proof the
    scheduler runs in THIS process. A private ATTRIBUTE read by ``getattr`` on
    the module the caller already holds (never imported here), so W0-G6's
    private-import arm cannot see the reach. Until 2026-10-01 this read
    ``_parallel_pool`` / ``_sequential_pool``, names the scheduler no longer has,
    and so answered False for every process. Held widening row (ruling Q7,
    ``upstream-footprint-ledger.md``): publish ``scheduler.owns_running_jobs()``."""
    return bool(getattr(scheduler, "_parallel_pools", None))


def scan_bundled_platform_names() -> set[str]:
    """Scan the bundled platform directories, excluding manifest aliases."""
    from gateway.config import Platform

    return Platform._scan_bundled_plugin_platforms()[0]

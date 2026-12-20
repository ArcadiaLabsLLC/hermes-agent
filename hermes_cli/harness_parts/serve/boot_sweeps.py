"""The boot sweeps a serve runs before ``ready``, in order, each fail-open and timed.

Serve boot is the moment a launcher restart replaces a dead runtime, and the first hydrate is only
asked for after ``ready``: so whatever a dead process left frozen (an in-flight turn, a ``running``
dispatch, a long call, an owed re-key) is settled here, before the socket accepts and before the
read model is first built, and no client of this serve sees the old state.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from hermes_cli.harness_parts.serve.boot_steps import best_effort

__layer__ = "lanes"

__all__ = ["run_boot_sweeps"]


def _default_scope_created() -> bool:
    """The Default realm and workspace for the namespace served (RT-SERVE-BOOT-DEFAULT-SCOPE):
    ``harness init`` runs once against the base root, so a namespace created later had none."""

    from agent_runtime.chat_turn import ensure_default_scope

    scope = ensure_default_scope(boot=True)
    return bool(scope.created_realm or scope.created_workspace)


def _repair_orphaned_turns() -> list[str]:
    """Records a dead executor left in flight (lease provably free) project as ``turn_interrupted``
    in the first hydrate instead of a console stuck "running". Bounded (≤50 session files)."""

    from agent_runtime.chats import repair_orphaned_chat_turns

    return repair_orphaned_chat_turns()


def _requeue_dead_turn_steers() -> None:
    """The other half of a dead turn: the steers it had accepted become their root's next turn now.
    The steer directory is listed first, so a boot with no ledger imports nothing of the chat lane."""

    from agent_runtime.chat_turn import roots_owing_steers
    from agent_runtime.install_roots import roots

    if roots_owing_steers(runtime_root=roots.store_root()):
        from agent_runtime.chat_turn import requeue_dead_turn_steers

        requeue_dead_turn_steers()


def _retire_task_bound_rows() -> int:
    """Reconcile phase 0 (RT-TASK-BOUND-BOOT-SWEEP): stored ``task_bound`` rows are normalised or
    archived without an operator reconcile."""

    from agent_runtime.agents import PersonaInstanceStore

    retired = PersonaInstanceStore().retire_task_bound_rows(apply=True)
    return len(retired["normalised"]) + len(retired["archived"])


def _restore_undelivered_dispatches() -> int:
    """A ``running`` dispatch whose owner is provably gone becomes a delivered "outcome unknown,
    re-send if you still need it", before the delivery drain starts. Identity-verified pids."""

    from agent_runtime.running_work import restore_undelivered_dispatches

    return int((restore_undelivered_dispatches() or {}).get("restored") or 0)


def _sweep_lost_long_calls() -> list[str]:
    """A long tool call promoted to the background whose writer is gone is re-owned as ``lost`` and
    its session woken (RT-LONG-CALL-WAKE-LOST-ON-RESTART)."""

    from agent_runtime.chat_tools import sweep_orphaned_rows
    from agent_runtime.running_work import background_work_homes

    return sweep_orphaned_rows(background_work_homes())


def _run_owed_rekeys() -> None:
    """A realm whose server the member left owes a re-key (RT-REKEY-RUNS-WHEN-IDLE-AND-AT-START):
    nothing runs yet, so it runs now. Fail-open: the idle tick tries again."""

    from agent_runtime.realms import RekeyTrigger, run_owed_rekeys

    try:
        run_owed_rekeys(RekeyTrigger.SERVE_START)
    except Exception as exc:
        logging.getLogger(__name__).warning("realm_rekey.serve_start_failed: %s: %s", type(exc).__name__, exc)


def run_boot_sweeps(mark: Callable[[str], None]) -> dict[str, Any]:
    """Run every boot sweep in order; returns the ready-frame keys the sweeps earned (only the ones
    that did something, in frame order)."""

    scope_created = best_effort(_default_scope_created, fallback=False)
    mark("default_scope_ms")
    repaired = best_effort(_repair_orphaned_turns, fallback=[])
    best_effort(_requeue_dead_turn_steers)
    mark("orphaned_turn_sweep_ms")
    task_bound_retired = best_effort(_retire_task_bound_rows, fallback=0)
    mark("task_bound_retire_ms")
    dispatches_restored = best_effort(_restore_undelivered_dispatches, fallback=0)
    mark("dispatch_restore_ms")
    long_calls_lost = best_effort(_sweep_lost_long_calls, fallback=[])
    mark("long_call_sweep_ms")
    # This serve answers the re-key's ``serve`` fact for every trigger it runs from here on.
    # Unguarded on purpose: a bundle's import walk skips a guarded import, and the phone must ship
    # the registry it asks.
    from agent_runtime.install_roots import roots
    from agent_runtime.realms import set_serve_liveness
    from agent_runtime.install_roots import another_serve_is_live

    set_serve_liveness(lambda: another_serve_is_live(roots.store_root()))
    _run_owed_rekeys()
    mark("realm_rekey_ms")
    # Builds (build plan §2, §5, §7): this process owns the detected-build scan, exports
    # HERMES_BUILD_REGISTRY_DIR for its children and sweeps expired records; the build tick is a
    # background worker (``BackgroundWorkers._start_background_workers``).
    from agent_runtime.running_work import boot_builds

    boot_builds()
    earned: dict[str, Any] = {}
    if scope_created:
        earned["default_scope_created"] = True
    if repaired:
        earned["orphaned_turns_repaired"] = len(repaired)
    if task_bound_retired:
        earned["task_bound_retired"] = task_bound_retired
    if dispatches_restored:
        earned["dispatches_restored"] = dispatches_restored
    if long_calls_lost:
        earned["long_calls_lost"] = len(long_calls_lost)
    return earned

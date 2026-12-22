"""The boot sweeps a serve runs before ``ready``, in order, each fail-open and timed.

Serve boot is the moment a launcher restart replaces a dead runtime, and the first hydrate is only
asked for after ``ready``: so whatever a dead process left frozen (a lost dispatch, an owed re-key) is settled
here, before the socket accepts and before the read model is first built, and no client of this serve sees the
old state.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from agent_runtime.serve_process.boot_steps import best_effort

__layer__ = "lanes"

__all__ = ["run_boot_sweeps"]


def _default_scope_created() -> bool:
    """The Default realm and workspace for the namespace served (RT-SERVE-BOOT-DEFAULT-SCOPE):
    ``harness init`` runs once against the base root, so a namespace created later had none."""

    from agent_runtime.workspaces import ensure_default_scope

    scope = ensure_default_scope(boot=True)
    return bool(scope.created_realm or scope.created_workspace)


def _run_owed_rekeys() -> None:
    """A realm whose server the member left owes a re-key (RT-REKEY-RUNS-WHEN-IDLE-AND-AT-START):
    nothing runs yet, so it runs now. Fail-open: the idle tick tries again."""

    from agent_runtime.realm_rekey import RekeyTrigger, run_owed_rekeys

    try:
        run_owed_rekeys(RekeyTrigger.SERVE_START)
    except Exception as exc:
        logging.getLogger(__name__).warning("realm_rekey.serve_start_failed: %s: %s", type(exc).__name__, exc)


def run_boot_sweeps(mark: Callable[[str], None]) -> dict[str, Any]:
    """Run every boot sweep in order; returns the ready-frame keys the sweeps earned (only the ones
    that did something, in frame order)."""

    scope_created = best_effort(_default_scope_created, fallback=False)
    mark("default_scope_ms")
    # This serve answers the re-key's ``serve`` fact for every trigger it runs from here on.
    # Unguarded on purpose: a bundle's import walk skips a guarded import, and the phone must ship
    # the registry it asks.
    from agent_runtime.install_roots import roots
    from agent_runtime.realm_rekey import set_serve_liveness
    from agent_runtime.install_roots import another_serve_is_live

    set_serve_liveness(lambda: another_serve_is_live(roots.store_root()))
    _run_owed_rekeys()
    mark("realm_rekey_ms")
    earned: dict[str, Any] = {}
    if scope_created:
        earned["default_scope_created"] = True
    return earned

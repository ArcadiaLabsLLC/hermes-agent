"""Checking an update and saying what restarted: the fork's door (fork feature ``hermes-update``).

Checking that an update is safe and saying what it restarted: the fork-history guard, the plan's history
line, the receipt's roster read and the owed-restart words. Upstream's update files reach this feature only
through the names below; topic modules import one another, never this door.

Modules:

- ``update_history``: Assesses a checkout's fork history and guards an update from rewriting a fork branch.
- ``update_inventory_history``: Shows, in ``hermes update --plan``, how a fork checkout's cached ``origin/main``
  relates to HEAD.
- ``update_fleet_roster``: Reads a gateway multiplexer's published roster for the update receipt, in either shape.
- ``update_restart_truth``: an update whose gateway did not restart says so once.

The surface is served lazily (PEP 562), so a name imports only its own module. A name is looked up on its module at
each access, so a test patches the module that owns it.
"""

import importlib

# public name -> the module of this package that owns it; the single source of truth for __all__.
_EXPORTS: dict[str, str] = {
    "assess_history": "update_history",
    "guard_fork_history": "update_history",
    "has_fork_ancestry": "update_history",
    "inventory_history": "update_inventory_history",
    "preserve_update_tips": "update_history",
    "print_inventory_history": "update_inventory_history",
    "roster_names": "update_fleet_roster",
    "settle_owed_restart": "update_restart_truth",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str):
    """Resolve a public name on its owning module at each access (PEP 562)."""
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f"{__name__}.{_EXPORTS[name]}"), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

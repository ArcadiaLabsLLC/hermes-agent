"""Reverting to the realm's version: puts unpublished local changes back to the realm's version, per item or to a commit.

The door of the fork feature ``realm-revert``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``realm_revert.py``: the per-item revert-to-upstream pass over realm store drift: selection, per-item apply and baseline realignment.
- ``realm_revert_decision.py``: the revert's outcomes, actions and per-row record.
- ``realm_revert_families.py``: the per-family arms, the last-pulled upstream reader they read through, and the transition table.
- ``realm_revert_level.py``: the workspace level family's revert arm.
- ``realm_revert_version.py``: restores the local store to one published version of the realm.
- ``realm_revert_writes.py``: the store writes one decided realm revert makes, and the hash it realigns to.

The surface is served lazily (PEP 562, ``lazy_door``): the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "OUTCOME_ARCHIVED_LOCAL_ONLY": "agent_runtime.realm_revert.realm_revert_decision",
    "keep_unsent_skills": "agent_runtime.realm_revert.realm_revert",
    "revert_realm_sync": "agent_runtime.realm_revert.realm_revert",
    "revert_realm_sync_to_version": "agent_runtime.realm_revert.realm_revert_version",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

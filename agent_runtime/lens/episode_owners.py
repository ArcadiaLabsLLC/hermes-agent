"""The home store's owner read above :class:`~agent_runtime.lens.store.LensStore`: one monitor's
immutable owner.

It opens the home's default store, so it sits above ``store`` (which builds on
``store_owner``'s principal) rather than inside ``store_owner``. An Episode chat made before chats
recorded owners is held operator-only by chats' owner check (``chats.sessions.episode_marks``), with
no reconcile at serve start (owner 2026-12-20).
"""

from .store import LensStore

__layer__ = "stores"


def monitor_client_scope(monitor_id: str) -> str | None:
    """Read the immutable owner. Missing records and failures never mean operator."""

    return LensStore().owner_of(monitor_id)

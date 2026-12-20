"""The home store's owner reads above :class:`~agent_runtime.lens.store.LensStore`: one monitor's
immutable owner, and the serve-start reconcile of pre-ownership Episode chats.

They open the home's default store, so they sit above ``store`` (which builds on
``store_owner``'s principal) rather than inside ``store_owner``.
"""

from .store import LensStore
from .store_owner import valid_owner

__layer__ = "stores"


def monitor_client_scope(monitor_id: str) -> str | None:
    """Read the immutable owner. Missing records and failures never mean operator."""

    return LensStore().owner_of(monitor_id)


def migrate_episode_chat_owners() -> int:
    """Before serving, reconcile pre-ownership chats against Lens's own receipts.

    A receipt wins only with independent proof from the chat store. Older
    receipts may already be folded, so the chat door also quarantines known
    episode transcripts for which there is no longer an authoritative owner.
    """
    from agent_runtime.chats import restore_episode_ownership

    store = LensStore()
    if not store.exists():
        return 0
    receipts = {}
    with store.connection() as conn:
        for session, episode, turn, monitor, owner in conn.execute(
            "SELECT r.session_id, r.episode_id, r.turn_id, m.monitor_id, m.client_scope "
            "FROM receipts r LEFT JOIN monitors m ON r.monitor_id=m.monitor_id "
            "WHERE r.session_id IS NOT NULL"
        ):
            if not monitor or (owner is not None and not valid_owner(owner)):
                monitor, owner = "", None
            receipts[session] = (episode, turn + ":chat", monitor, owner)
        if not receipts and not conn.execute("SELECT 1 FROM receipt_rollups LIMIT 1").fetchone():
            return 0
    return restore_episode_ownership(receipts)

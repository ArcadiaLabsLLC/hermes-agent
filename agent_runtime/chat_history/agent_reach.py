"""Whether a paired account reaches a chat that records no account: as it reaches the chat's agent.

Such a chat (made from the command line) is open to every account paired here, so what is left to ask is where its agent
is placed: THE access rule (``workspace_access``) answers, with the account's live membership where that workspace is in
a realm with a server. Anything that cannot be read or asked refuses. The dispatcher hands one :class:`AgentReach` to
each paired request's ``ChatPrincipal``, and ``ChatRecord.require_owner`` asks it, so every call on a chat does.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from agent_runtime.workspace_access import Access, AccessCheck, AccessReader, Intent

__layer__ = "lanes"
__all__ = ["AgentReach", "placed_agent"]

logger = logging.getLogger(__name__)


def placed_agent(instance_id: str) -> Any:
    """The agent's record, by its id or an alias; of one taken away, the record it left. ``None`` for neither."""
    from agent_runtime.agents import PersonaInstanceStore, instance_for_id

    store = PersonaInstanceStore()
    if (found := instance_for_id(instance_id, store.list_all())) is not None:
        return found[1]
    return store.retired_instance_row(instance_id)


class AgentReach:
    """One request's answers: each realm's membership is asked at most once."""

    def __init__(self, reader: Callable[[], AccessReader]):
        self._reader = reader
        self._checks: dict[Intent, AccessCheck] = {}

    def refuses(self, instance_id: str, *, change: bool = False) -> str | None:
        """Why the account may not read the agent's chat, or ``change`` what the agent may do in it; else ``None``."""
        try:
            told, unable = self._answer(instance_id, change)
        except Exception:
            logger.warning("where the agent %s of a chat is placed could not be read", instance_id, exc_info=True)
            told, unable = Access.UNKNOWN, False
        if told is Access.ALLOWED:
            return None
        if told is Access.UNKNOWN:
            return "membership_unavailable"
        return "role_insufficient" if unable else "session_not_found"  # as for a chat that is not there

    def _answer(self, instance_id: str, change: bool) -> tuple[Access, bool]:
        read, agent = self._check(Intent.READ), placed_agent(instance_id)
        if agent is None:  # where it was nobody can say: the namespace's own account alone
            return (Access.ALLOWED if read.reader.own else Access.DENIED), False
        told = read.instance(agent)
        if told is not Access.ALLOWED or not change:
            return told, False
        realm = self._server_realm(agent)
        # What no account owns any paired device changes, as the owner's own (``account_fence.changes``).
        return (Access.ALLOWED if realm is None else self._check(Intent.WRITE).realm(realm)), True

    def _check(self, intent: Intent) -> AccessCheck:
        if intent not in self._checks:
            self._checks[intent] = AccessCheck(self._reader(), intent=intent)
        return self._checks[intent]

    @staticmethod
    def _server_realm(agent: Any) -> Any:
        from agent_runtime.store import RealmStore, WorkspaceStore
        from agent_runtime.vocabulary import NotFound

        try:
            workspace = WorkspaceStore().get(agent.workspace_id) if agent.workspace_id else None
            realm = RealmStore().get(workspace.realm_id) if workspace and workspace.realm_id else None
        except (NotFound, FileNotFoundError):  # deleted since: no account's, as the rule reads it
            return None
        return realm if realm is not None and realm.server_id else None

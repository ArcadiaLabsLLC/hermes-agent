"""Whether a paired account reaches a chat that records no account: as it reaches the chat's agent.

Such a chat (made from the command line) is open to every account paired here, so what is left to ask is where its agent
is placed: THE access rule (``workspace_access``) answers, with the account's live membership where that workspace is in
a realm with a server. Anything that cannot be read or asked refuses. The dispatcher hands one :class:`AgentReach` to
each paired request's ``ChatPrincipal``, and ``ChatRecord.require_owner`` asks it, so every call on a chat does.

How much an agent of a shared realm may do in a chat is the realm's to set (:func:`level_change_refusal`): in every chat
with it, whoever's the chat is, only who may publish the realm changes it.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import time
from typing import Any

from agent_runtime.chats import current_chat_principal
from agent_runtime.vocabulary import register_process_state
from agent_runtime.workspace_access import Access, AccessCheck, AccessReader, Intent, add_answer_listener, known_only_read

__layer__ = "lanes"
__all__ = ["AgentReach", "StandingReach", "chat_level_refusal", "level_change_refusal", "placed_agent"]

logger = logging.getLogger(__name__)


def placed_agent(instance_id: str) -> Any:
    """The agent's record, by its id or an alias; of one taken away, the record it left. ``None`` for neither."""
    from agent_runtime.agents import PersonaInstanceStore, instance_for_id

    store = PersonaInstanceStore()
    if (found := instance_for_id(instance_id, store.list_all())) is not None:
        return found[1]
    return store.retired_instance_row(instance_id)


class AgentReach:
    """One request's answers: each realm's membership is asked at most once. ``unasked``: one of them was never given,
    so a list that leaves its chat out may not say it is complete."""

    def __init__(self, reader: Callable[[], AccessReader]):
        self._reader = reader
        self._checks: dict[Intent, AccessCheck] = {}
        self.unasked = False

    def refuses(self, instance_id: str) -> str | None:
        """Why the account may not read the agent's chat; else ``None``."""
        told = self.reads(instance_id)
        if told is Access.ALLOWED:
            return None
        return "membership_unavailable" if told is Access.UNKNOWN else "session_not_found"  # as one that is not there

    def reads(self, instance_id: str) -> Access:
        """The rule's answer for reading the agent's chat."""
        try:
            read, agent = self._check(Intent.READ), placed_agent(instance_id)
            # Where an unknown one was nobody can say: the namespace's own account alone.
            told = read.instance(agent) if agent else Access.ALLOWED if read.reader.own else Access.DENIED
        except Exception:
            logger.warning("where the agent %s of a chat is placed could not be read", instance_id, exc_info=True)
            told = Access.UNKNOWN
        self.unasked = self.unasked or told.unasked
        return told

    def publishes(self, realm: Any) -> Access:
        """The rule's answer for changing what the realm holds."""
        return self._check(Intent.WRITE).realm(realm)

    def _check(self, intent: Intent) -> AccessCheck:
        if intent not in self._checks:
            self._checks[intent] = AccessCheck(self._reader(), intent=intent)
        return self._checks[intent]


def level_change_refusal(agent: Any, client_scope: str | None) -> str | None:
    """Why this request may not change how much the agent may do in a chat; ``None`` where it may. An agent of no realm
    with a server is asked nothing. A paired account must be one that may publish the realm; on this computer only an
    account known not to is refused, as for an agent added there (``known_only_read``)."""
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import NotFound

    try:
        workspace = WorkspaceStore().get(agent.workspace_id) if agent.workspace_id else None
        realm = RealmStore().get(workspace.realm_id) if workspace and workspace.realm_id else None
    except (NotFound, FileNotFoundError):  # deleted since: no account's, as the rule reads it
        return None
    except Exception:
        logger.warning("where the agent %s is placed could not be read", agent.id, exc_info=True)
        return "membership_unavailable"
    if realm is None or not realm.server_id:
        return None
    asker = current_chat_principal()
    if asker is None or asker.agent_reach is None:
        return "role_insufficient" if known_only_read(realm, client_scope) else None
    told = asker.agent_reach.publishes(realm)
    if told is Access.ALLOWED:
        return None
    return "membership_unavailable" if told is Access.UNKNOWN else "role_insufficient"


def chat_level_refusal(session_id: str) -> str | None:
    """:func:`level_change_refusal` for the chat ``session_id``; ``None`` for a chat of no agent."""
    from agent_runtime.chats import chat_agent

    agent = placed_agent(chat_agent(session_id) or "")
    return None if agent is None else level_change_refusal(agent, None)


#: How long a subscription goes on with an answer nobody gave news about: a realm may drop a member from afar.
_STANDS_SECONDS = 60.0


class _News:
    """Counts the membership answers this process got, whoever asked."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.count = 0

    def heard(self) -> None:
        self.count += 1


_NEWS = _News()
register_process_state(__name__, _NEWS.reset, holds=("_NEWS",))


class StandingReach:
    """One subscription's answers, each realm asked once, until there is news: a realm, a workspace or an agent moved
    (:meth:`forget`), or the backend answered anybody about a membership."""

    def __init__(self) -> None:
        add_answer_listener(_NEWS.heard)
        self.forget()

    def forget(self) -> None:
        self._reach, self._for = None, None

    def reads(self, reader: AccessReader, instance_id: str) -> Access:
        standing = self._for
        # MUTATION: ask afresh each time and test_asked_pushes' busy chat asks the backend for every notice.
        if standing is None or standing[:2] != (reader, _NEWS.count) or time.monotonic() > standing[2]:
            self._reach, standing = AgentReach(lambda: reader), (reader, _NEWS.count, time.monotonic() + _STANDS_SECONDS)
        told = self._reach.reads(instance_id)
        self._for = (reader, _NEWS.count, standing[2])  # its own ask is no news
        return told

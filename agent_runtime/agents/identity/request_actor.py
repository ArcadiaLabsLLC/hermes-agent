"""Who asked for an agent-lifecycle write: the ONE actor every retire, removal and placement records.

Rows ``RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT`` and ``RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE``
(review w1118a.53 D8, D9). Seen 2026-11-19: the owner removed Base Agent from the testv4 level and its
retire receipt read ``requested_by: null``, so the removal read as possibly the agent's own doing.

The actor is, in this order:

0. the agent instance whose chat SESSION runs the door, as the chat's record names it
   (``chats.asking_agent``), never read out of its id: a CLI removal an agent types in its own
   terminal carries that turn's ``HERMES_SESSION_ID`` (row
   ``RT-AN-AGENT-THAT-REMOVES-ANOTHER-FROM-ITS-TERMINAL-IS-RECORDED-AS-YOU``, review w1118a.61 D7),
   and no ``requested_by`` the agent passes overrides it — a self-named actor is spoofable. A session
   whose agent nobody can name is ``UNKNOWN_ACTOR``, never the person;
1. what the caller NAMED (``requested_by``): the agent instance whose tool call asked, or an operator
   lane's own name (``harness persona instance retire --requested-by``);
2. otherwise what the TRANSPORT proved (:class:`agent_runtime.vocabulary.RpcCaller`, never a
   param): the machine owner at its own console or Eternia over the install's socket is
   ``OPERATOR_ACTOR``; a paired device ``device:<id>``; another install ``install:<id>``;
3. otherwise ``UNKNOWN_ACTOR`` — never ``None``, so a record always says who, or that nobody knows.

Steps 1 to 3 and the words a record names the actor in are ``actor_words``, below the instance store: a retire
records its actor through them.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.identity.actor_words import UNKNOWN_ACTOR, capped, named_actor

__layer__ = "stores"
__all__ = ["request_actor"]


def request_actor(requested_by: Any = None, *, caller: Any = None, session: Any = None) -> str:
    """The actor a lifecycle write records: the session's agent, else named, else proven, else ``UNKNOWN_ACTOR``.

    ``session`` is the chat session the door runs under (an agent's terminal, its tool call); none (the operator's own
    shell) and a chat the person's own terminal opened leave the rest of the order.
    """

    # MUTATION: drop this check and test_an_agents_terminal_retire_records_that_agent_not_you reddens.
    if session:
        from agent_runtime.chats import ChatNotFound, asking_agent

        try:
            asking_instance = asking_agent(session)
        except ChatNotFound:
            return UNKNOWN_ACTOR
        if asking_instance:
            return capped(asking_instance)
    return named_actor(requested_by, caller=caller)

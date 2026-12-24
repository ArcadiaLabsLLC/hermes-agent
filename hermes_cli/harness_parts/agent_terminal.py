"""What ``hermes harness`` lets an agent's terminal do, asked once for every command at its entry.

- A shell that carries a turn's token and no chat runs nothing: nobody can be named for what it does.
- :data:`ASKS_THE_PERSON` are for the person: more rights for an agent, a workspace deleted for good, a realm's
  changes sent to everyone in it, a provider's key. Eternia's own actions for them ask the person first.
- Every other change an agent makes is recorded under its name (``agent.terminal_change``).

The person's own shell, the chats of their own terminal and Eternia's calls carry no agent and are never held here. A
command the shell hands to the running Hermes is judged there by the chat kept with the turn's token
(``cli_authority``). What this does not stop is said in ``serve_methods.authorization.turn_tokens``.
"""

from __future__ import annotations

import os
from typing import Any

from agent_runtime.vocabulary import AgentRuntimeError

__layer__ = "lanes"
__all__ = ["ASKS_THE_PERSON", "AgentTerminalRefused", "agent_at_the_terminal", "record_agent_change"]

ASKS_THE_PERSON = frozenset({
    "_cmd_auth_set_key", "_cmd_persona_permission_set", "_cmd_realm_sync_publish", "_cmd_workspace_delete"})

#: The last word of a command that only reads, or that keeps a service running.
_READS = frozenset({
    "catalog", "cells", "check", "config", "detail", "diff", "dump", "health", "held", "history", "id", "identity",
    "inventory", "list", "peek", "providers", "publishable", "query", "report", "rows", "show", "status", "thumb",
    "usage", "verify"})


class AgentTerminalRefused(AgentRuntimeError):
    code = "needs_operator_confirm"


def agent_at_the_terminal(command: str) -> str | None:
    """The agent whose terminal runs *command* (its handler's name), ``"unknown"`` for a chat whose agent nobody can
    name, ``None`` for the person. Raises :class:`AgentTerminalRefused` for what an agent's terminal may not run."""

    from agent_runtime.agents import OPERATOR_ACTOR
    from agent_runtime.chat_turn import TURN_AUTHORITY_ENV
    from gateway.session_context import get_session_env

    if not get_session_env("HERMES_SESSION_ID"):
        # MUTATION: skip this and test_a_turns_shell_that_names_no_chat_runs_nothing reddens.
        if os.environ.get(TURN_AUTHORITY_ENV):
            raise AgentTerminalRefused("This terminal belongs to an agent's turn and does not say which chat, "
                                       "so nothing was done.")
        return None
    from hermes_cli.harness_parts.persona.chat_coordinator import terminal_request_actor

    actor = terminal_request_actor()
    if actor == OPERATOR_ACTOR:
        return None
    # MUTATION: skip this and test_what_only_the_person_decides_is_refused_in_an_agents_terminal reddens.
    if command in ASKS_THE_PERSON:
        raise AgentTerminalRefused("An agent cannot do this from its terminal: ask the person you work for, or use "
                                   "Eternia's own action for it, which asks them.")
    return actor


def record_agent_change(actor: str, command: str, args: Any) -> None:
    """Record that *actor*'s terminal ran *command*, unless it only reads or was a dry run; never raises."""

    words = command.removeprefix("_cmd_").removeprefix("cmd_").split("_")
    if words[-1] in _READS or words[0] == "serve" or getattr(args, "dry_run", False):
        return
    from agent_runtime.store import EventLog, emit_store_event

    emit_store_event(EventLog(), "agent.terminal_change", {"actor": actor, "command": " ".join(words)}, domain="store")

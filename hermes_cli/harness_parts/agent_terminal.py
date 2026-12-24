"""What ``hermes harness`` lets an agent's terminal do, asked once for every command at its entry.

- Which chat a turn's command runs for is the serve's word: it kept the chat with the token the turn's shell carries.
  The chat the shell names counts only for a turn that got no token, no serve running. Such a turn, and one nobody with
  a standing here started (a guest's, another agent's request), is never the person's own, whatever its chat. With
  nobody to name, what changes something is refused; reading goes on.
- :data:`ASKS_THE_PERSON` are for the person: more rights for an agent, a workspace deleted for good, a realm's
  changes sent to everyone in it, a provider's key. Eternia's own actions for them ask the person first.
- Every other change an agent makes is recorded under its name (``agent.terminal_change``).

The person's own shell and Eternia's calls run in no turn and are never held here, nor asked about. What this does not
stop is said in ``serve_methods.authorization.turn_tokens``.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import CALLER_UNKNOWN, AgentRuntimeError

__layer__ = "lanes"
__all__ = ["ASKS_THE_PERSON", "AgentTerminalRefused", "run_at_the_terminal"]

ASKS_THE_PERSON = frozenset({
    "_cmd_auth_set_key", "_cmd_persona_permission_set", "_cmd_realm_sync_publish", "_cmd_workspace_delete"})

#: The last word of a command that only reads.
_READS = frozenset({
    "catalog", "check", "command", "config", "detail", "diff", "dump", "health", "held", "history", "id", "identity",
    "inventory", "list", "peek", "providers", "publishable", "query", "report", "show", "status", "usage", "verify"})
#: The first word of a command that keeps a service running, or makes an agent's own pictures.
_NOBODYS = frozenset({"serve", "characters"})


class AgentTerminalRefused(AgentRuntimeError):
    code = "needs_operator_confirm"


def run_at_the_terminal(handler: Callable[..., Any], args: Any, *rest: Any, **kwargs: Any) -> Any:
    """Run a command's *handler* in the chat it is for, and record what an agent changed with it. Raises
    :class:`AgentTerminalRefused` for what an agent's terminal may not run."""

    from agent.turn_lineage import launched_by_hermes_turn
    from agent_runtime.chat_turn import TURN_AUTHORITY_ENV
    from gateway.session_context import scoped_current_session_id

    command = handler.__name__
    words = command.removeprefix("_cmd_").removeprefix("cmd_").split("_")
    changes = not (words[-1] in _READS or words[0] in _NOBODYS or getattr(args, "dry_run", False))
    token, chat, started_by = os.environ.get(TURN_AUTHORITY_ENV), None, CALLER_UNKNOWN
    if token and (changes or command in ASKS_THE_PERSON):  # a read asks the serve nothing
        from agent_runtime.serve import turn_chat

        # MUTATION: keep the shell's word and test_a_turns_shell_acts_in_the_chat_its_token_was_lent_for reddens.
        chat, started_by = turn_chat(token)
        if not chat:
            raise _nobody()
    with scoped_current_session_id(chat):
        agent = _asking_agent(command)
        # MUTATION: skip this and test_a_turn_with_no_token_is_never_the_person reddens.
        if changes and agent is None and started_by == CALLER_UNKNOWN and (token or launched_by_hermes_turn()):
            raise _nobody()
        code = handler(args, *rest, **kwargs)
        if changes and agent is not None and not code:
            _record(agent, words)
        return code


def _nobody() -> AgentTerminalRefused:
    return AgentTerminalRefused("Nobody can tell which chat this command runs for, so nothing was changed. Run it in "
                                "the terminal while your turn is running, or ask the person you work for to do it.")


def _asking_agent(command: str) -> str | None:
    """The agent whose chat *command* runs in, ``"unknown"`` for a chat whose agent nobody can name, ``None`` for the
    person."""

    from agent_runtime.agents import OPERATOR_ACTOR
    from hermes_cli.harness_parts.persona.chat_coordinator import terminal_request_actor

    actor = terminal_request_actor()
    if actor == OPERATOR_ACTOR:
        return None
    # MUTATION: skip this and test_what_only_the_person_decides_is_refused_in_an_agents_terminal reddens.
    if command in ASKS_THE_PERSON:
        raise AgentTerminalRefused("An agent cannot do this from its terminal: ask the person you work for, or use "
                                   "Eternia's own action for it, which asks them.")
    return actor


def _record(actor: str, words: list[str]) -> None:
    from agent_runtime.store import EventLog, emit_store_event

    emit_store_event(EventLog(), "agent.terminal_change", {"actor": actor, "command": " ".join(words)}, domain="store")

"""Who started the turn a shell runs in: a random per-turn token the serve holds, mapped to that turn's requester.

Row ``RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER`` (owner 2026-12-20: option A,
"so sessions can't be stolen"). While the serve runs a chat turn, :func:`turn_requester_scope` mints a token for the
turn's requester (the ``RpcCaller`` its transport proved), binds it for the turn's tool threads
(``chat_turn.turn_authority_scope``, which puts it in each command's env) and forgets it when the turn ends. A
``harness`` verb run from that shell relays to this serve with the token, and the serve runs it as that requester
(:func:`bound_cli_requester`, read by ``hermes_cli.harness_parts.cli_authority``). The token lives only in this
process's memory and the turn's command env: never a file, a log or ``os.environ``.

**What this does not stop, deliberately.** The agent's shell runs as the same OS user as the operator, so an agent
that sets out to get around this can: unset its env and look like the operator's own shell, read
``serve_auth_token`` and dial the socket as the local console, or import the services in Python. This makes the
ordinary path right (an agent's ``harness persona instance create`` acts as whoever started its turn) and stops a
shell from borrowing another turn's session; the real boundary is a sandbox (row
``RT-PKG-A-REMOTE-REQUESTERS-TURN-RUNS-IN-A-SANDBOX-THAT-CANNOT-READ-THE-STORE``).
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from agent_runtime.vocabulary import RpcCaller, register_process_state

__layer__ = "lanes"

__all__ = ["bound_cli_requester", "cli_requester_scope", "requester_for_token", "turn_requester", "turn_requester_scope"]


class _TurnRequesters:
    """The live turns' tokens and the requester each stands for."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.by_token: dict[str, RpcCaller] = {}

    def reset(self) -> None:
        with self.lock:
            self.by_token.clear()


_TURNS = _TurnRequesters()
register_process_state(__name__, _TURNS.reset, holds=("_TURNS",))

#: The requester a relayed ``harness`` verb runs as, bound by the argv lane for one request.
_CLI_REQUESTER: ContextVar[RpcCaller | None] = ContextVar("hermes_cli_requester", default=None)


@contextmanager
def turn_requester_scope(requester: RpcCaller) -> Iterator[str]:
    """Mint the turn's token for *requester*, bind it for the turn's commands, forget it when the turn ends."""

    from agent_runtime.chat_turn import turn_authority_scope

    token = secrets.token_urlsafe(32)
    with _TURNS.lock:
        _TURNS.by_token[token] = requester
    try:
        with turn_authority_scope(token):
            yield token
    finally:
        # MUTATION: keep the token past the turn and test_a_token_from_an_ended_turn_is_refused sees it relay.
        with _TURNS.lock:
            _TURNS.by_token.pop(token, None)


def requester_for_token(token: object) -> RpcCaller | None:
    """The live turn's requester for *token*; ``None`` for a token no running turn holds."""

    if not isinstance(token, str) or not token:
        return None
    with _TURNS.lock:
        return _TURNS.by_token.get(token)


def turn_requester() -> RpcCaller | None:
    """Who started the serve-run turn on this thread; ``None`` outside one."""

    from agent_runtime.chat_turn import bound_turn_authority

    return requester_for_token(bound_turn_authority())


@contextmanager
def cli_requester_scope(requester: RpcCaller) -> Iterator[None]:
    """Run one argv request as *requester* (the argv lane's binding)."""

    reset = _CLI_REQUESTER.set(requester)
    try:
        yield
    finally:
        _CLI_REQUESTER.reset(reset)


def bound_cli_requester() -> RpcCaller | None:
    """Who the argv request on this thread runs as, or ``None`` outside the serve's argv lane."""

    return _CLI_REQUESTER.get()

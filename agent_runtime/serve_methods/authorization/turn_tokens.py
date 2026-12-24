"""Who started the turn a shell runs in: a random per-turn token the serve holds, mapped to that turn's requester.

Row ``RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER`` (owner 2026-12-20: option A,
"so sessions can't be stolen"). While the serve runs a chat turn, its :class:`TurnRequesters` mints a token for the
turn's requester (the ``RpcCaller`` its transport proved), binds it for the turn's tool threads
(``chat_turn.turn_authority_scope``, which puts it in each command's env) and forgets it when the turn ends. A
``harness`` verb run from that shell relays to this serve with the token, and the serve runs it as that requester
(:func:`bound_cli_requester`, read by ``hermes_cli.harness_parts.cli_authority``) in the chat it keeps with the token.
The token lives only in this process's memory and the turn's command env: never a file, a log or ``os.environ``.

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

from agent_runtime.vocabulary import RpcCaller

__layer__ = "lanes"

__all__ = ["TurnRequesters", "bound_cli_requester", "cli_requester_scope"]


class TurnRequesters:
    """One serve's live turns: each token it minted and the requester the token stands for.

    The serve session builds one at start-up and drops it with the session (owner ruling 2026-12-20: live serve
    state is owned by the serve), so a token one serve minted is unknown to every other serve in the process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        #: token -> its requester, its chat and its holder: a connection, or the token itself.
        self._by_token: dict[str, tuple[RpcCaller, str, str]] = {}

    def lend(self, requester: RpcCaller, chat: str = "", holder: str = "") -> str:
        """A token for *requester*'s turn in *chat*, held until :meth:`drop` of *holder* (the session owner's
        connection for a turn that runs in its process: it closes with the turn, or with the process). One lent for no
        chat relays nothing."""

        token = secrets.token_urlsafe(32)
        with self._lock:
            self._by_token[token] = (requester, chat, holder or token)
        return token

    def drop(self, holder: str) -> None:
        """Forget every token *holder* held."""

        # MUTATION: keep the token past the turn and test_a_token_from_an_ended_turn_is_refused sees it relay.
        with self._lock:
            self._by_token = {token: held for token, held in self._by_token.items() if held[-1] != holder}

    @contextmanager
    def scope(self, requester: RpcCaller) -> Iterator[str]:
        """Mint the turn's token for *requester*, bind it (and the requester) for the turn's commands, forget it
        when the turn ends."""

        from agent_runtime.chat_turn import turn_authority_scope

        token = self.lend(requester)
        try:
            with turn_authority_scope(requester, token):
                yield token
        finally:
            self.drop(token)

    def requester_for_token(self, token: object) -> RpcCaller | None:
        """This serve's live turn requester for *token*; ``None`` for a token none of its running turns holds."""

        if not isinstance(token, str) or not token:
            return None
        with self._lock:
            held = self._by_token.get(token)
        return held[0] if held else None

    def chat_for_token(self, token: object) -> str:
        """The chat of the turn *token* was lent for; ``""`` for a token none of its running turns holds."""

        with self._lock:
            held = self._by_token.get(token) if isinstance(token, str) else None
        return held[1] if held else ""


#: The requester a relayed ``harness`` verb runs as, bound by the argv lane for one request.
_CLI_REQUESTER: ContextVar[RpcCaller | None] = ContextVar("hermes_cli_requester", default=None)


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

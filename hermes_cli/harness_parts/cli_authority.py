"""The CLI's mint of the serve's authority: a ``harness`` verb that runs a guarded feature asks here once, at its entry,
and hands the feature what is minted (``docs/agent-runtime-harness/03-transport-and-wire.md`` § The authority a
guarded feature takes;
Ruling A's CLI mirror).

Three cases, in order (row ``RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER``):

- **Inside the serve's argv lane** the request already runs as someone (``bound_cli_requester``: its connection's
  caller, or the turn requester a relayed token named) and the serve mints for exactly that caller.
- **In an agent turn's shell** (the command env carries a session id) the verb is handed to the live serve with the
  turn's token and this process exits with the serve's answer; the serve runs it as whoever started the turn. A shell
  with a session id and no token, a token no running turn holds, or no live serve is refused, never treated as you.
- **The operator's own shell** (no turn) is ``CLI_CONSOLE``, the machine owner: a constant nothing on argv steers.

What this does not stop, deliberately: the agent's shell runs as your OS user, so an agent that unsets its env, reads
``serve_auth_token`` or imports the services in Python is not stopped here (``serve_methods.authorization.turn_tokens``).
"""

from __future__ import annotations

import os
import sys
from typing import Any

__layer__ = "lanes"

__all__ = ["cli_authority"]


def cli_authority(method: str) -> Any:
    """The decision for *method* (at its registered tier) as the caller this command really runs for; its
    ``authority`` on an allow. From an agent turn's shell this relays the whole command and exits."""

    from agent_runtime.chat_turn import TURN_AUTHORITY_ENV
    from agent_runtime.serve_methods import authorize, bound_cli_requester, method_tier
    from agent_runtime.vocabulary import CLI_CONSOLE
    from gateway.session_context import get_session_env

    tier = method_tier(method)
    requester = bound_cli_requester()
    if requester is not None:
        return authorize(tier, requester, method=method)
    token = os.environ.get(TURN_AUTHORITY_ENV) or None
    # MUTATION: answer CLI_CONSOLE for a shell with a session and no token and
    # test_a_session_without_a_valid_token_is_refused sees an agent's shell run as the machine owner.
    if token is not None or get_session_env("HERMES_SESSION_ID"):
        return _relay_to_serve(method, tier, token, get_session_env("HERMES_SESSION_ID"))
    return authorize(tier, CLI_CONSOLE, method=method)


def _relay_to_serve(method: str, tier: str, token: str | None, session: str | None) -> Any:
    """Hand this whole command to the live serve as the turn's requester; exits with the served code, else refuses."""

    if token is None:
        return _refused(method, tier, "an agent's shell carries no turn authority; nothing ran")
    argv = list(sys.argv)
    if "harness" not in argv:
        return _refused(method, tier, "this command line names no harness verb to hand to the serve")
    from agent_runtime.serve import RelayKind, relay_argv

    outcome = relay_argv(argv[argv.index("harness"):], client="harness-cli-turn",
                         sink=lambda line: print(line, flush=True),
                         err_sink=lambda line: print(line, file=sys.stderr, flush=True),
                         turn_authority=token, turn_session=session)
    if outcome.kind == RelayKind.SERVED:
        raise SystemExit(int(outcome.code or 0))
    return _refused(method, tier, f"the serve did not run it for this turn ({outcome.reason or outcome.kind.value})")


def _refused(method: str, tier: str, detail: str) -> Any:
    from agent_runtime.vocabulary import CALLER_UNKNOWN, REASON_SCOPE_DENIED, CallAuthorization

    return CallAuthorization(ok=False, reason=REASON_SCOPE_DENIED, tier=tier, caller_kind=CALLER_UNKNOWN,
                             detail=f"{method}: {detail}")

"""Test-side mint of the serve's ``AuthorizedCaller`` (03-transport-and-wire.md § The authority a guarded feature
takes): tests are not
layered, so they mint through the serve door exactly as the CLI does, never by building a token."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from agent_runtime.vocabulary import CLI_CONSOLE, TIER_CONSOLE


def minted(method: str, *, caller: Any = CLI_CONSOLE, tier: str = TIER_CONSOLE) -> Any:
    """The authority ``authorize`` mints for *caller* on *method*; ``None`` when the policy refuses it."""

    from agent_runtime.serve_methods import authorize

    return authorize(tier, caller, method=method).authority


def authorized_context(context: Any, method: str) -> Any:
    """*context* with the authority the dispatcher would have minted for *method* (a handler called directly)."""

    from agent_runtime.serve_methods import authorize, method_tier

    return replace(context, authority=authorize(method_tier(method), context.caller, method=method).authority)


def authorized_verb(verb: Any, method: str) -> Any:
    """*verb* (``perform_agent_create`` / ``_place`` / ``_retire``) called as the local operator unless the test passes
    its own ``authority=``."""

    def call(*args: Any, **kwargs: Any) -> Any:
        if "authority" not in kwargs:
            kwargs["authority"] = minted(method)
        return verb(*args, **kwargs)

    call.__name__ = getattr(verb, "__name__", "verb")
    return call


def as_a_relayed_agent_verb(monkeypatch: Any, session_id: str, requester: Any = None) -> None:
    """The rest of this test runs as the serve runs a verb an agent's shell relayed: the argv lane's requester bound
    (*requester*, default the local operator who started the turn) and the agent's chat session in scope."""

    from contextvars import ContextVar

    from agent_runtime.serve_methods.authorization import turn_tokens
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    monkeypatch.setattr(turn_tokens, "_CLI_REQUESTER",
                        ContextVar("hermes_cli_requester_test", default=requester or LOCAL_CONSOLE))
    monkeypatch.setenv("HERMES_SESSION_ID", session_id)

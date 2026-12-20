"""Turn-scoped secrets held in the serve process, never in argv (RT-COURSE-TURN-SECRETS).

Plan ``docs/agent-runtime-harness/archive/course-turn-credential-2026-10-25.md`` §2.1-2.3. A
``runtime.chat.message`` param becomes argv, and argv is durable: the accept receipt fingerprints
it and keeps it to answer a replay. A credential the turn needs (the course credential the
Launcher brokers) therefore rides :attr:`agent_runtime.chat_turn.engine.chat_turn.ChatTurnRequest.secrets`
instead, outside argv and the fingerprint, and lives on the turn's own request for the turn's duration:

* :func:`handed` — the method lane hands the secrets to the serve's spawn, which keeps
  :func:`handed_secrets` on the turn request it builds;
* :func:`bound` — the serve's turn wrapper binds the turn id and those secrets around the run, so a
  tool inside the turn (``contextvars`` are copied onto tool threads) reads them with :func:`get`.

No table holds them (owner ruling 2026-12-20: live serve state is owned by the serve): a turn's secrets are
its request's, so two serves in one process, or two turns sharing a client's ``turn_request_id``, never
read each other's. Never written to disk, never logged; a value past its ``expires_at`` reads as absent.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Mapping

__layer__ = "stores"
__all__ = ["bound", "current_turn_request_id", "get", "handed", "handed_secrets"]

#: The secrets the method lane hands to the serve's spawn, for that call only.
_HANDED: ContextVar[Mapping[str, Any] | None] = ContextVar("agent_runtime_turn_secrets_handed", default=None)
#: The CURRENT turn's id and its secrets, ``{name: (value, expires_at epoch seconds | None)}``.
_CURRENT: ContextVar[tuple[str, Mapping[str, tuple[Any, float | None]]] | None] = ContextVar(
    "agent_runtime_turn_secrets_current", default=None)


def _expires_at(value: Any) -> float | None:
    moment = getattr(value, "expires_at", None)
    try:
        return moment.timestamp() if moment is not None else None
    except Exception:
        return None


@contextmanager
def handed(secrets: Mapping[str, Any] | None) -> Iterator[None]:
    """Hand ``secrets`` to the spawn running inside the block (the method lane's side)."""

    token = _HANDED.set(dict(secrets or {}))
    try:
        yield
    finally:
        _HANDED.reset(token)


def handed_secrets() -> dict[str, Any]:
    """The secrets the method lane handed to this spawn; ``{}`` outside :func:`handed`."""

    return dict(_HANDED.get() or {})


@contextmanager
def bound(turn_request_id: str, secrets: Mapping[str, Any] | None = None) -> Iterator[None]:
    """The turn ``turn_request_id`` and its ``secrets`` are the CURRENT turn's for this context while the block
    runs; nothing of them outlasts it."""

    held = {name: (value, _expires_at(value)) for name, value in (secrets or {}).items()}
    token = _CURRENT.set((turn_request_id, held) if turn_request_id else None)
    try:
        yield
    finally:
        # MUTATION: skip this reset and test_the_serve_wrapper_binds_the_turns_secrets_for_its_run_only reds.
        _CURRENT.reset(token)


def current_turn_request_id() -> str | None:
    current = _CURRENT.get()
    return current[0] if current is not None else None


def get(name: str) -> Any | None:
    """The CURRENT turn's secret ``name``, or None (no turn bound, none held, or expired)."""

    current = _CURRENT.get()
    if current is None:
        return None
    held = current[1].get(name)
    if held is None:
        return None
    value, expires_at = held
    return None if expires_at is not None and expires_at <= time.time() else value

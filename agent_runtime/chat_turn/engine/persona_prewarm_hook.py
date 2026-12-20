"""The persona prewarm a send asks for, as a hook the serve wires at start-up.

An agent's first accepted message readies it, and a first send's start reports the prewarm it
queued. The prewarm itself lives in ``chat_turn.warmup`` (which builds on the engine), so the
engine never imports it: the serve installs ``warmup.persona_prewarm.request_persona_prewarm``
here when it starts its workers. A process that installed none (a one-shot command, a unit test
that does not wire it) queues no prewarm and reports none.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

_REQUEST: Callable[[dict[str, Any]], Any] | None = None


def install_persona_prewarm(request: Callable[[dict[str, Any]], Any]) -> None:
    """Wire the prewarm a send asks for (``request_persona_prewarm``); called at serve start-up."""

    global _REQUEST
    _REQUEST = request


def request_send_prewarm(persona_id: str) -> Any:
    """Ask the installed prewarm to ready ``persona_id``: its outcome, or None when none is installed."""

    request = _REQUEST
    return None if request is None else request({"persona_id": persona_id})


def _reset() -> None:
    global _REQUEST
    _REQUEST = None


register_process_state(__name__, _reset, holds=("_REQUEST",))

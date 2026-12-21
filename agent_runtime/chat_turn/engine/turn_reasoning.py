"""The reasoning effort a chat turn's agent sends, and the receipt saying where it came from.

Holds :func:`turn_reasoning_config` (the instance's effort, else the active profile's) and :func:`log_turn_effort`
(the ``TURN_EFFORT_RECEIPT`` log line).
"""

from __future__ import annotations

import logging
from typing import Any

from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest

__layer__ = "stores"
__all__ = ["log_turn_effort", "turn_reasoning_config"]

_logger = logging.getLogger(__name__)

def turn_reasoning_config(request: AgentRunRequest, model: str | None) -> dict | None:
    """The instance's effort when the request carries one, else the ACTIVE profile's
    ``agent.reasoning_effort`` (per-model override first) — the chokepoint every
    upstream surface uses. Before this, a run without an instance effort passed
    nothing and the codex transport sent its own ``medium`` whatever the profile said.
    Runs inside the persona's profile scope, so ``load_config`` is that profile's.
    The resolution itself is :func:`agent_runtime.agents.profiles.profile_model.reasoning_config_for`
    (the stores layer, which the effective-model payload reads too)."""

    from agent_runtime.agents import reasoning_config_for

    return reasoning_config_for(request.reasoning_effort, model)


def log_turn_effort(request: AgentRunRequest, agent: Any, *, reused: bool) -> None:
    """Receipt the reasoning effort this run's agent will send, and where it came from."""

    from agent_runtime.agents import reasoning_effort_label
    from agent_runtime.chats import TURN_EFFORT_RECEIPT

    model = getattr(agent, "model", None) or request.model
    effort = reasoning_effort_label(getattr(agent, "reasoning_config", None))
    source = "instance" if request.reasoning_effort else ("profile" if effort else "default")
    actor = "prewarm" if request.prewarm_only else ("reused" if reused else "built")
    _logger.info(TURN_EFFORT_RECEIPT, request.root_chat_session_id or request.session_id or "-",
                 request.turn_id or "-", model or "-", request.reasoning_effort or "-",
                 effort or "-", source, actor)

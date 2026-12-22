"""A run upstream starts beside a chat (``/bg``, the preview pane's restart; ``gateway/session_tui_side.py``,
``gateway/run_background.py``) is refused in an agent's profile. It never passes :func:`authority_policy.authority_turn`,
so none of its agent's rules would hold it: its blocked tools, its shell, its approvals, its limits. Any program of this
user can ask the session owner for one. A plain hermes profile keeps upstream's, and so does the person's own terminal,
which runs its own ``/bg`` in its own process."""

from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["SIDE_RUN_REFUSED", "side_run_refusal"]

logger = logging.getLogger(__name__)

SIDE_RUN_REFUSED = ("A background run beside an agent's chat would not follow that agent's rules, so it was not started. "
                    "Send it as a message in the chat instead.")
#: The session ids upstream gives such a run. ``/btw`` is not one: every tool call of its is denied.
_SIDE_RUNS = ("bg_", "preview_")


def side_run_refusal(session_id: str | None, profile_agents: Callable[[Path], Any]) -> str | None:
    """Why the run in *session_id* may not go on, or None for any other run. *profile_agents*
    (``agents.profile_personas``) answers the agents that own a profile."""

    if not str(session_id or "").startswith(_SIDE_RUNS):
        return None
    try:
        from gateway.session_cron import owner_for_home
        from hermes_constants import get_hermes_home

        home = get_hermes_home()
        # MUTATION: answer None and test_side_runs' run asks the model, with every tool.
        return SIDE_RUN_REFUSED if owner_for_home(home) is not None and profile_agents(home) else None
    except Exception:
        # MUTATION: answer None here and test_a_side_run_whose_agent_does_not_read_is_refused reddens.
        logger.warning("whose profile side run %s is in cannot be read; it is refused", session_id, exc_info=True)
        return SIDE_RUN_REFUSED

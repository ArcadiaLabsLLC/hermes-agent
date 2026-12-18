"""``runtime.persona.instance.changed``: the push that says an agent's working state moved.

``{workspace_id, persona_instance_id, state, working, status}`` (the agents feature's ``instance_change``) goes to
the connections watching the agent's workspace (``serve_workspace_subscriptions``), once per distinct
``(state, working)`` per agent. It runs on every ``instance_may_have_changed`` the agents feature fires (a
turn's start and end, a store write that moved the state); with no subscriber it reads nothing. The marks
are what this serve process has pushed, so they live with its subscriptions, not in the agents feature.
"""

from __future__ import annotations

import threading

from agent_runtime.agents import add_instance_change_listener, instance_change
from agent_runtime.serve.socket.serve_workspace_subscriptions import PERSONA_INSTANCE_SUBSCRIPTIONS

__layer__ = "lanes"

__all__ = ["publish_instance_change"]

_LOCK = threading.Lock()
#: persona instance id -> the (state, working) last pushed for it
_ANNOUNCED: dict[str, tuple[str, bool]] = {}


def publish_instance_change(persona_instance_id: str) -> int:
    """Push the agent's working state to the connections watching its workspace if it moved."""

    if not PERSONA_INSTANCE_SUBSCRIPTIONS.has_subscribers():
        return 0
    change = instance_change(persona_instance_id)
    if change is None or not change["workspace_id"] or not PERSONA_INSTANCE_SUBSCRIPTIONS.watching(
            change["workspace_id"]):
        return 0
    mark = (change["state"], change["working"])
    with _LOCK:
        if _ANNOUNCED.get(change["persona_instance_id"]) == mark:
            return 0
        _ANNOUNCED[change["persona_instance_id"]] = mark
    return PERSONA_INSTANCE_SUBSCRIPTIONS.publish(change["workspace_id"], change)


# The agents' stores call down into nothing: they keep the listener list and the serve registers into it
# when it loads, in the process that holds the subscribers (``runtime.persona.instance.subscribe``).
add_instance_change_listener(publish_instance_change)

"""Whether each agent is working, as Hermes judges it, and the push that says when it moves.

Row RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE.

* ``summary.persona_instance_working`` is the ONE verdict (an active lane, or a chat turn of the
  agent's in flight); ``runtime.persona.instance.list`` rows carry it as ``working``.
* :func:`publish_instance_change` is the push: ``runtime.persona.instance.changed
  {workspace_id, persona_instance_id, state, working}`` to the connections watching the agent's
  workspace (``serve_workspace_subscriptions``), once per distinct ``(state, working)`` per agent.
  It runs on every :func:`persona_instance_changes.instance_may_have_changed` (a turn's start and
  end, a store write that moved the state); with no subscriber it reads nothing.
"""

from __future__ import annotations

import threading
from typing import Any

from agent_runtime.agents.identity.persona_assignments.summary import _state_value, instances_in_turn, persona_instance_working
from agent_runtime.agents.identity.persona_instance_changes import add_instance_change_listener
from agent_runtime.serve_workspace_subscriptions import PERSONA_INSTANCE_SUBSCRIPTIONS

__layer__ = "lanes"

__all__ = ["instance_change", "publish_instance_change"]

_LOCK = threading.Lock()
#: persona instance id -> the (state, working) last pushed for it
_ANNOUNCED: dict[str, tuple[str, bool]] = {}


def instance_change(token: str) -> dict[str, Any] | None:
    """One agent as the notification names it, by its canonical id; ``None`` when it is not offered."""

    from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id
    from agent_runtime.agents.identity.persona_assignments.roster import offered_persona_instances

    found = instance_for_id(token, offered_persona_instances())
    if found is None:
        return None
    instance_id, instance = found
    return {"workspace_id": instance.workspace_id, "persona_instance_id": instance_id,
            "state": _state_value(instance),
            "working": persona_instance_working(instance, instances_in_turn(), instance_id=instance_id)}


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


# The stores call down into nothing: they keep the listener list and this lane registers into it
# when it loads, which is in the process that holds the subscribers (``runtime.persona.instance.subscribe``).
add_instance_change_listener(publish_instance_change)

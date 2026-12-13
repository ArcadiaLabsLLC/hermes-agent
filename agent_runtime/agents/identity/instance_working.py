"""Whether each agent is working, as Hermes judges it, read for one agent by its canonical id.

Row RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE.

* ``summary.persona_instance_working`` is the ONE verdict (an active lane, or a chat turn of the
  agent's in flight); ``runtime.persona.instance.list`` rows carry it as ``working``.
* :func:`instance_change` is the fact the serve pushes as ``runtime.persona.instance.changed``
  (``agent_runtime/serve/socket/instance_push.py``) when :func:`persona_instance_changes.instance_may_have_changed`
  fires.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id
from agent_runtime.agents.identity.persona_assignments.roster import offered_persona_instances
from agent_runtime.agents.identity.persona_assignments.summary import _state_value, instances_in_turn, persona_instance_working

__layer__ = "lanes"

__all__ = ["instance_change"]


def instance_change(token: str) -> dict[str, Any] | None:
    """One agent as the notification names it, by its canonical id; ``None`` when it is not offered."""

    found = instance_for_id(token, offered_persona_instances())
    if found is None:
        return None
    instance_id, instance = found
    return {"workspace_id": instance.workspace_id, "persona_instance_id": instance_id,
            "state": _state_value(instance),
            "working": persona_instance_working(instance, instances_in_turn(), instance_id=instance_id)}

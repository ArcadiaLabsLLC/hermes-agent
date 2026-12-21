"""Whether each agent is working, as Hermes judges it, read for one agent by its canonical id.

Row RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE.

* ``summary.instance_activity`` is the ONE verdict (an active lane, or a chat turn of the
  agent's in flight). List, detail and push carry its ``status`` and ``working`` together.
* :func:`instance_change` is the fact the serve pushes as ``runtime.persona.instance.changed``
  (``agent_runtime/serve/socket/instance_push.py``) when :func:`persona_instance_changes.instance_may_have_changed`
  fires.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id
from agent_runtime.agents.identity.persona_assignments.roster import offered_persona_instances
from agent_runtime.agents.identity.persona_assignments.summary import instance_activity
from agent_runtime.agents.identity.persona_assignments.in_turn import agents_in_turn

__layer__ = "lanes"

__all__ = ["instance_change"]


def instance_change(token: str) -> dict[str, Any] | None:
    """One agent as the notification names it, by its canonical id; ``None`` when it is not offered."""

    found = instance_for_id(token, offered_persona_instances())
    if found is None:
        return None
    instance_id, instance = found
    return {"workspace_id": instance.workspace_id, "persona_instance_id": instance_id,
            **instance_activity(instance, agents_in_turn((instance,)), instance_id=instance_id)}

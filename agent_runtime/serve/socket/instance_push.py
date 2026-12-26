"""``runtime.persona.instance.changed``: the push that says an agent's working state moved.

``{workspace_id, persona_instance_id, state, working, status}`` (the agents feature's ``instance_change``) goes to
the connections watching the agent's workspace (``serve_workspace_subscriptions``) on every
``instance_may_have_changed`` the agents feature fires (a turn's start and end); with no subscriber it reads nothing.
It is never held back because the last push said the same: a watcher may have listed the agents since and seen
otherwise, as in a short turn whose start is heard only when it is over. A paired caller's push goes out once the
account rule was asked again (``asked_pushes``), in the order the agent moved.
"""

from __future__ import annotations

from agent_runtime.agent_views import instance_change
from agent_runtime.agents import add_instance_change_listener
from agent_runtime.serve.socket.asked_pushes import AskedFeed
from agent_runtime.serve.socket.serve_workspace_subscriptions import PERSONA_INSTANCE_SUBSCRIPTIONS

__layer__ = "lanes"

INSTANCE_PUSHES = AskedFeed((PERSONA_INSTANCE_SUBSCRIPTIONS,), subject=lambda change: change["persona_instance_id"],
                            now=instance_change)

__all__ = ["hear_instance_changes", "publish_instance_change"]


def publish_instance_change(persona_instance_id: str) -> int:
    """Push the agent's working state to the connections watching its workspace."""

    if not PERSONA_INSTANCE_SUBSCRIPTIONS.has_subscribers():
        return 0
    change = instance_change(persona_instance_id)
    if change is None or not change["workspace_id"] or not PERSONA_INSTANCE_SUBSCRIPTIONS.watching(
            change["workspace_id"]):
        return 0
    # MUTATION: hold back a `working` equal to the last one pushed and test_persona_instance_working_push's short reply
    # never ends for who saw it run.
    return INSTANCE_PUSHES.publish(change["workspace_id"], change)


def hear_instance_changes() -> None:
    """Push every change from now on. Kept once per serve; called where a connection subscribes
    (``runtime.persona.instance.subscribe``), in the process that holds the subscribers. The agents' stores call down
    into nothing: they keep the listener list and the serve registers into it."""

    add_instance_change_listener(publish_instance_change)

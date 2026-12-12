"""Per-workspace push to this serve's own connected clients: subscribe, then ``changed``.

The shape is ``runtime.gateway.peers.subscribe`` / ``.changed``'s
(:mod:`agent_runtime.serve_peer_directory_subscriptions`): a connection registers its frame sink, a
store change fans one JSON-RPC notification out to every registered sink, a failed sink is
dropped, and the serve's connection teardown releases the connection (``release_all``). What
this adds is the WORKSPACE: a subscription names the workspace it watches, and a change is
written only to connections watching that workspace. The feed itself is the vocabulary's
``WorkspaceSubscriptions`` (``vocabulary.workspace_feeds``); a feature whose own writes are the
change owns its feed and publishes into it, and the serve only subscribes connections to it.

A notification carries ids, counters and states, never message text: it tells a client WHAT
moved so it reads the thing once, instead of asking every few seconds whether anything did.

The feeds:

* :data:`DISCUSSION_SUBSCRIPTIONS` — ``runtime.discussion.changed`` (row
  RT-FU-HERMES-TELLS-A-CONNECTED-ETERNIA-WHEN-A-WORKSPACES-DISCUSSION-CHANGES), published by
  ``discussions.service.DiscussionService``.
* :data:`PERSONA_INSTANCE_SUBSCRIPTIONS` — ``runtime.persona.instance.changed`` (row
  RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE).
* :data:`LENS_SUBSCRIPTIONS` — ``runtime.lens.changed`` (row
  RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME), published by ``lens_push``. The Lens is
  one store, so every subscription watches the one key :data:`LENS_WATCH_KEY`.
* ``DISPATCH_DELIVERY_SUBSCRIPTIONS`` — ``runtime.operator.channel.deliveries.changed`` (row
  RT-PKG-ETERNIA-HEARS-WHEN-AN-OPERATOR-CHANNELS-DELIVERIES-CHANGE-WITHOUT-THE-FRAME): lives in running
  work (``dispatch_delivery.forge``, beside ``announce_delivery``, its one publisher), read here through
  the ``agent_runtime.running_work`` door. Every agent's channel is watched at once, under
  ``DISPATCH_DELIVERY_WATCH_KEY``.
* ``CHAT_APPROVAL_SUBSCRIPTIONS`` — ``runtime.operator.conversation.approvals.changed``, keyed by chat
  root: lives in running work (``running.approval_presence``, beside ``_publish_change``, its one
  publisher), read here through the ``agent_runtime.running_work`` door.
* :data:`LIST_SUBSCRIPTIONS` — ``runtime.lists.changed`` (rows
  RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
  RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME,
  RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME), published by
  ``serve.list_changes``. One feed for every list, under :data:`LIST_WATCH_KEY`.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS, DISPATCH_DELIVERY_SUBSCRIPTIONS
from agent_runtime.vocabulary import WorkspaceSubscriptions

__layer__ = "lanes"

__all__ = [
    "DISCUSSION_CHANGED_METHOD",
    "DISCUSSION_SUBSCRIPTIONS",
    "LENS_CHANGED_METHOD",
    "LENS_SUBSCRIPTIONS",
    "LENS_WATCH_KEY",
    "LISTS_CHANGED_METHOD",
    "LIST_SUBSCRIPTIONS",
    "LIST_WATCH_KEY",
    "PERSONA_INSTANCE_CHANGED_METHOD",
    "PERSONA_INSTANCE_SUBSCRIPTIONS",
    "release_all",
]

DISCUSSION_CHANGED_METHOD = "runtime.discussion.changed"
PERSONA_INSTANCE_CHANGED_METHOD = "runtime.persona.instance.changed"
LENS_CHANGED_METHOD = "runtime.lens.changed"
LENS_WATCH_KEY = "lens"
LISTS_CHANGED_METHOD = "runtime.lists.changed"
LIST_WATCH_KEY = "lists"

DISCUSSION_SUBSCRIPTIONS = WorkspaceSubscriptions(DISCUSSION_CHANGED_METHOD)
PERSONA_INSTANCE_SUBSCRIPTIONS = WorkspaceSubscriptions(PERSONA_INSTANCE_CHANGED_METHOD)
LENS_SUBSCRIPTIONS = WorkspaceSubscriptions(LENS_CHANGED_METHOD)
LIST_SUBSCRIPTIONS = WorkspaceSubscriptions(LISTS_CHANGED_METHOD)
_ALL = (DISCUSSION_SUBSCRIPTIONS, PERSONA_INSTANCE_SUBSCRIPTIONS, CHAT_APPROVAL_SUBSCRIPTIONS, LENS_SUBSCRIPTIONS,
        DISPATCH_DELIVERY_SUBSCRIPTIONS, LIST_SUBSCRIPTIONS)


def release_all(key: Any) -> None:
    """A connection left: drop it from every per-workspace feed."""

    for subscriptions in _ALL:
        subscriptions.release(key)

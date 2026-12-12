"""The dispatch-delivery push feed: ``runtime.operator.channel.deliveries.changed`` to the connections watching the
operator channels (row RT-PKG-ETERNIA-HEARS-WHEN-AN-OPERATOR-CHANNELS-DELIVERIES-CHANGE-WITHOUT-THE-FRAME).

Every agent's channel is watched at once, under :data:`DISPATCH_DELIVERY_WATCH_KEY`;
``dispatch_delivery.forge.announce_delivery`` is its one publisher and the serve subscribes connections to it. Its own
module, outside ``dispatch_delivery/`` (whose package loads the forge and the chat-turn engine), so the serve's
subscription registry reads the feed without loading a turn.
"""

from __future__ import annotations

from agent_runtime.vocabulary import WorkspaceSubscriptions

__layer__ = "models"

__all__ = ["DISPATCH_DELIVERIES_CHANGED_METHOD", "DISPATCH_DELIVERY_SUBSCRIPTIONS", "DISPATCH_DELIVERY_WATCH_KEY"]

DISPATCH_DELIVERIES_CHANGED_METHOD = "runtime.operator.channel.deliveries.changed"
DISPATCH_DELIVERY_WATCH_KEY = "operator_channels"
DISPATCH_DELIVERY_SUBSCRIPTIONS = WorkspaceSubscriptions(DISPATCH_DELIVERIES_CHANGED_METHOD)

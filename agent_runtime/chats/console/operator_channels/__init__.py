"""The Agent Console projection's words and which instance a channel is; the projection itself is ``chat-views``
(``agent_runtime.chat_views``).

- ``vocabulary``: the Agent Console projection's words (schema versions, message kinds and statuses, terminal
  markers) and the safe coercions that read them.
- ``instances``: decides which instance a channel is: its channel key, canonical instance, recency, merged trace,
  newborn or dormant state and ancestry graph.
"""

__layer__ = "stores"

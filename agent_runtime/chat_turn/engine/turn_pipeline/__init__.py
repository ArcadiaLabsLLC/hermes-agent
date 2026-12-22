"""What is left of the old engine's front door until its last callers go. Its module:

Stores:

- ``chat_request``: Validates a chat request and builds the refusals a turn returns before it runs (model override,
  caller, clarify binding).

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
__all__: list[str] = []

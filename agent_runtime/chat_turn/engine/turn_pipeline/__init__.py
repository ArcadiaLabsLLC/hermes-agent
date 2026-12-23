"""How a chat verb hands its answer to whoever called it. Its module:

Stores:

- ``chat_request``: Gives one open, delete or create answer to the caller: printed for the command line, handed
  over in memory for a method.

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
__all__: list[str] = []

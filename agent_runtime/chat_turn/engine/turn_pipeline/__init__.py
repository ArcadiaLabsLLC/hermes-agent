"""The turn's admit, run and settle pipeline: one mission-chat message from its front door to its settled reply.

Moved here from the harness CLI (``hermes_cli/harness_parts/persona/``). Its modules, lowest layer first:

Stores:

- ``chat_request``: Validates a chat request and builds every refusal a turn returns before it runs (model override,
  caller, clarify binding).

Lanes:

- ``chat_turn_commit/``: The run-and-commit half, ``TurnCommit`` with one method per ledger phase (admit, context,
  stream, run, settle, settle-failure, stopped, the turn record, leftover steers).

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
__all__: list[str] = []

"""The turn's admit, run and settle pipeline: one mission-chat message from its front door to its settled reply.

Moved here from the harness CLI (``hermes_cli/harness_parts/persona/``). Its modules, lowest layer first:

Stores:

- ``chat_request``: Validates a chat request and builds every refusal a turn returns before it runs (model override,
  caller, clarify binding, retired target).
- ``chat_target``: Resolves the persona a chat names, decides the mission-chat target and auto-titles the chat.
- ``chat_reply_stamps``: Stamps turn visibility and reply media on a reply payload.

Lanes:

- ``chat_history_writes``: The one write path for a persona chat row: redaction, operator and assistant appends,
  mirror and token counts.
- ``chat_send_queue``: Queues an operator send whose chat root is busy and answers "queued", never refusing it.
- ``chat_turn_setup``: Sets what one turn handler runs under: its admitted window and stop handle, delivery
  capability, lease provenance and thread policy.
- ``chat_turn_instruments``: Reads the turn's receipt instruments: registry probe rounds, bundle builds and rebuilt
  components, pre-admit sub-spans and overlapped prewarms.
- ``chat_admission``: Answers a send that lost the chat-root lease: duplicate in flight, idempotent replay,
  may-have-run, queued or busy.
- ``chat_turn_target``: Decides which persona and instance a turn runs as and whether its relay chain lets it run;
  also asked by the agent-chat tool before it accepts a send.
- ``chat_turn_commit/``: The run-and-commit half, ``TurnCommit`` with one method per ledger phase (admit, context,
  stream, run, settle, settle-failure, stopped, the turn record, leftover steers).
- ``chat_turn_anchor``: Decides which chat a message turn targets and who is asking: the turn's anchor, its
  target, the named root's check and the relay bind.
- ``chat_turn_root``: Opens the store a message turn writes and, for a turn that named no session, finds or mints
  its chat root and title.
- ``chat_turn_message``: The turn's front door: anchors the turn, resolves its target, opens the store, checks the
  root, then runs the plan and the commit under the chat-root lease.

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
__all__: list[str] = []

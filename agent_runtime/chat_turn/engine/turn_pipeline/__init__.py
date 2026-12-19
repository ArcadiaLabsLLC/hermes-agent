"""The turn's admit, run and settle pipeline: one mission-chat message from its front door to its settled reply.

Moved here from the harness CLI (``hermes_cli/harness_parts/persona/``). Its modules, lowest layer first:

- ``chat_request`` (stores): request validation and the refusal payloads a turn returns before it runs (model
  override, caller, clarify binding, retired target).
- ``chat_target`` (stores): persona resolution, the mission-chat target decision and the auto-title.
- ``chat_reply_stamps`` (stores): the turn-visibility and reply-media stamps on a reply payload.
- ``chat_history_writes`` (lanes): the ONE write path for a persona chat row (redaction, appends, mirror,
  token counts).
- ``chat_send_queue`` (lanes): an operator send to a busy chat root is queued, never refused.
- ``chat_admission`` (lanes): whether and how a turn may start (busy outcome, delivery lease, visibility
  bundle reuse).
- ``chat_turn_target`` (lanes): which persona and instance a turn runs as, and whether its relay chain lets it
  run; also asked by the agent-chat tool before it accepts a send.
- ``chat_turn_commit`` (lanes): the run-and-commit half, ``TurnCommit`` with one method per ledger phase
  (admit, context, stream, run, settle, settle-failure, stopped, the turn record, leftover steers).
- ``chat_turn_message`` (lanes): ``_cmd_mission_chat_message``, the turn's front door, read as its steps (anchor,
  target, store open, explicit-root check, omitted-session root, then the plan and the commit under the lease).

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
__all__: list[str] = []

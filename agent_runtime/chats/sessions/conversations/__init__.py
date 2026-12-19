"""Independent native conversations on the authenticated Hermes service.

- ``model``: the conversation's typed records: its scope, route, turn state and receipts, owner and caller
  checks, and refusals.
- ``store``: keeps each conversation's durable route and dispatch receipts, never a second transcript.
- ``native_peer``: talks bounded JSON-RPC frames to a runtime-owned native conversation worker process.
- ``in_process_peer``: runs the native gateway (``tui_gateway``) inside this process behind the same peer seam.
- ``process_evidence``: tells whether a worker process is still the one that took a turn (pid plus start time),
  so pid reuse never reads as work.
- ``process_index``: records and forgets the hermes children in Eternia's machine-wide process index, so its
  orphan sweep spares them.
- ``prompt``: the file and media limits a chat's attachments are held to, one table for the server and Eternia.
- ``worker_app_functions``: carries Eternia's app-function tools into a native worker's session and turn.
- ``worker_permissions``: binds the conversation turn's permission mode inside the worker, per turn.
- ``worker_skills``: binds the read-only skills service into a native session and handles the worker half of
  lending a skill.
- ``worker_subagents``: registers the subagent read, steer and command contracts on the native gateway.
"""

__layer__ = "models"

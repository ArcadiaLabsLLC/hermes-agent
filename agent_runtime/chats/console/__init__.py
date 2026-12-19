"""The console part of the chats feature: the Agent Console's view of each agent's chat.

- ``operator_channels/``: the Agent Console's chat channel: listing, summaries, conversation, history messages, instances and turn interleaving.
- ``operator_conversation.py``: resolves and validates the exact operator chat a console call addresses, and
  reads its conversation and status from the existing stores.
- ``operator_session_controls.py``: reads and sets a conversation's execution settings for its exact owner, and
  lists and answers its pending approvals.
- ``operator_session_inspection.py``: reads what a console session runs with: its settings, permissions, skills
  and memory.
- ``operator_session_models.py``: lists the models a console session may use and selects one for an instance,
  a chat or a team member.
- ``session_controls.py``: decides a conversation's approval and speed policy (pending approvals, expiry, speed
  options) and routes approvals to off-desktop notifiers.
- ``session_control_store.py``: stores a conversation's settings apart from the native session metadata.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"

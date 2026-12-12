"""The console part of the chats feature: the Agent Console's view of each agent's chat.

- ``operator_channels/``: the Agent Console's chat channel: listing, summaries, conversation, history messages, instances and turn interleaving.
- ``operator_conversation.py``: the console's conversation turn calls.
- ``operator_session_controls.py``: the console's per-session controls.
- ``operator_session_inspection.py``: the console's view into a session.
- ``operator_session_models.py``: the models a console session may use.
- ``session_controls.py``: a session's settings and approvals.
- ``session_control_store.py``: where a session's controls are stored.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"

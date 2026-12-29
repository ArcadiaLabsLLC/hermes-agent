"""The operator's picks and approvals in a chat, and what a console session runs with.

The door of the fork feature ``chat-verbs``: the serve's RPC methods and every other fork feature import only the
names in ``__all__``; the modules here import one another, never this door.

Modules:

- ``operator_session_controls``: reads and sets a conversation's execution settings for its exact owner, and
  lists and answers its pending approvals.
- ``operator_session_inspection``: reads what a console session runs with: its settings, permissions, skills and
  memory.
- ``chat_level``: how much a chat's agent may do, as one choice: read, set whole, lifted for one reply.
- ``chat_chrome``: connects a Chrome of its own to one chat, or closes it.
- ``delegation_settings``: reads and sets the delegation defaults of a conversation's agent.
- ``return_summary``: posts a child agent's distilled summary back into the chat it was spawned from.
- ``operator_session_models``: lists the models a console session may use and selects one for an instance, a chat
  or a team member.
- ``session_picks``: a saved local model, the agent's own endpoint and "use the agent's default", picked in a chat on
  the session owner.

Stores written: through the owning stores only (SessionDB, ``PersonaInstanceStore``, the event log). Never imported
from here: ``hermes_cli``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS: dict[str, str] = {
    "inspect_operator": "agent_runtime.chat_verbs.delegation_settings",
    "inspect_operator_permissions": "agent_runtime.chat_verbs.operator_session_inspection",
    "inspect_operator_settings": "agent_runtime.chat_verbs.operator_session_inspection",
    "inspect_operator_skills": "agent_runtime.chat_verbs.operator_session_inspection",
    "inspection_persona": "agent_runtime.chat_verbs.operator_session_inspection",
    "return_summary_to_parent_session": "agent_runtime.chat_verbs.return_summary",
    "operator_approval_facts": "agent_runtime.chat_verbs.operator_session_controls",
    "operator_control_facts": "agent_runtime.chat_verbs.operator_session_controls",
    "connect_chat_chrome": "agent_runtime.chat_verbs.chat_chrome",
    "chat_level_facts": "agent_runtime.chat_verbs.chat_level",
    "set_chat_level": "agent_runtime.chat_verbs.chat_level",
    "authority_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "learn_eternias_model_picks": "agent_runtime.chat_verbs.session_picks",
    "offered_model": "agent_runtime.chat_verbs.operator_session_models",
    "operator_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "operator_session_controls": "agent_runtime.chat_verbs.operator_session_controls",
    "operator_session_models": "agent_runtime.chat_verbs.operator_session_models",
    "outward_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "respond_operator_approval": "agent_runtime.chat_verbs.operator_session_controls",
    "select_operator_model": "agent_runtime.chat_verbs.operator_session_models",
    "set_operator_control": "agent_runtime.chat_verbs.operator_session_controls",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)

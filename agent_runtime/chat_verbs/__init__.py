"""The operator's picks and approvals in a chat.

The door of the fork feature ``chat-verbs``: the serve's RPC methods and every other fork feature import only the
names in ``__all__``; the modules here import one another, never this door.

Modules:

- ``operator_session_controls``: reads and sets a conversation's execution settings for its exact owner, and
  lists and answers its pending approvals.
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
    "operator_approval_facts": "agent_runtime.chat_verbs.operator_session_controls",
    "operator_control_facts": "agent_runtime.chat_verbs.operator_session_controls",
    "authority_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "learn_eternias_model_picks": "agent_runtime.chat_verbs.session_picks",
    "offered_model": "agent_runtime.chat_verbs.operator_session_models",
    "operator_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "operator_selected_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "operator_session_controls": "agent_runtime.chat_verbs.operator_session_controls",
    "operator_session_models": "agent_runtime.chat_verbs.operator_session_models",
    "respond_operator_approval": "agent_runtime.chat_verbs.operator_session_controls",
    "select_member_model": "agent_runtime.chat_verbs.operator_session_models",
    "select_model_and_rewarm": "agent_runtime.chat_verbs.operator_session_models",
    "select_operator_model": "agent_runtime.chat_verbs.operator_session_models",
    "set_operator_control": "agent_runtime.chat_verbs.operator_session_controls",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)

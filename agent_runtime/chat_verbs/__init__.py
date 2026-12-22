"""The operator's change to a chat: the chat verbs the launcher drives on every chat open and first send — ONE
implementation, two doors.

The door of the fork feature ``chat-verbs``: the serve's RPC methods, the harness CLI and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door.

``harness persona chat history|delete``, ``harness persona instance create``
and ``harness mission-chat turn-resolve|queue-skill`` (argv) and their
``runtime.*`` twins (the method lane, ``rpc_methods.chat_verbs``) are the same
operations reached two ways. Each module here owns one decision and returns the
verb's ROW — the dict the argv verb prints with ``--json``: ``ok`` true or
false, and on a refusal a typed ``error_kind`` beside the human ``error``. The
argv handler prints it; the method translates it (``rpc_methods.chat_verbs``).

Modules:

- ``chat_delete``: the delete sequence: fences ownership, deletes the chat's compression lineage, clears every
  binding to it and records the deleted event.
- ``delete``: the ``runtime.persona.chat.delete`` method: reads its params and runs ``chat_delete``.
- ``archive``: hides one saved agent chat from Chat history, or brings it back.
- ``rename``: sets the user's title on one saved agent chat in SessionDB.
- ``saved_chat``: resolves a saved agent chat for a metadata write (archive, rename) without opening it, or
  refuses it.
- ``instance_create``: mints an operator chat channel for a known agent through the CLI handler
  (``mission_chat_door``).
- ``door``: runs a CLI-owned chat verb's argparse handler and hands back its row, and names the requester.
- ``turn_resolve``: dismisses one exact turn's notice.
- ``operator_session_controls``: reads and sets a conversation's execution settings for its exact owner, and
  lists and answers its pending approvals.
- ``operator_session_models``: lists the models a console session may use and selects one for an instance, a chat
  or a team member.
- ``session_picks``: a saved local model, the agent's own endpoint and "use the agent's default", picked in a chat on
  the session owner.
- ``clarify_dismiss``: closes an agent's open question without answering it, at the operator's ask.

Stores written: through the owning stores only (queued skills, the turn
journal, SessionDB, ``PersonaInstanceStore``, the event log). Never imported
from here: ``hermes_cli``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS: dict[str, str] = {
    "clarify_dismiss": "agent_runtime.chat_verbs.clarify_dismiss",
    "create_persona_instance": "agent_runtime.chat_verbs.instance_create",
    "delete_chat": "agent_runtime.chat_verbs.chat_delete",
    "delete_persona_chat": "agent_runtime.chat_verbs.delete",
    "DeleteChatAsk": "agent_runtime.chat_verbs.chat_delete",
    "dismiss_clarify_question": "agent_runtime.chat_verbs.clarify_dismiss",
    "operator_approval_facts": "agent_runtime.chat_verbs.operator_session_controls",
    "operator_control_facts": "agent_runtime.chat_verbs.operator_session_controls",
    "authority_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "learn_eternias_model_picks": "agent_runtime.chat_verbs.session_picks",
    "offered_model": "agent_runtime.chat_verbs.operator_session_models",
    "operator_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "operator_selected_model_facts": "agent_runtime.chat_verbs.operator_session_models",
    "operator_session_controls": "agent_runtime.chat_verbs.operator_session_controls",
    "operator_session_models": "agent_runtime.chat_verbs.operator_session_models",
    "rename_persona_chat": "agent_runtime.chat_verbs.rename",
    "resolve_chat_turn": "agent_runtime.chat_verbs.turn_resolve",
    "respond_operator_approval": "agent_runtime.chat_verbs.operator_session_controls",
    "select_member_model": "agent_runtime.chat_verbs.operator_session_models",
    "select_model_and_rewarm": "agent_runtime.chat_verbs.operator_session_models",
    "select_operator_model": "agent_runtime.chat_verbs.operator_session_models",
    "set_operator_control": "agent_runtime.chat_verbs.operator_session_controls",
    "set_persona_chat_archived": "agent_runtime.chat_verbs.archive",
    "turn_resolve": "agent_runtime.chat_verbs.turn_resolve",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)

"""Keeps what a person set on one chat: its models, speed, approvals and standing rule, and the skills
waiting for its next turn.

The door of the fork feature ``chat-settings``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``queue_skill``: checks the skills asked for and queues them to load on the chat's next turn only.
- ``session_model_catalog``: lists the provider-owned model choices, and their usage, for native conversation clients.
- ``session_control_store``: stores a conversation's settings apart from the native session metadata.
- ``session_controls``: decides a conversation's approval and speed policy (pending approvals, expiry, speed options)
  and routes approvals to off-desktop notifiers.
- ``standing_rule``: stores a chat's standing rule (owner-written guidance), reads it and binds it onto each turn's
  model requests.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "add_approval_raised_listener": "agent_runtime.chat_settings.session_controls",
    "apply_session_speed": "agent_runtime.chat_settings.session_controls",
    "APPROVAL_CHOICES": "agent_runtime.chat_settings.session_controls",
    "approval_row": "agent_runtime.chat_settings.session_controls",
    "bind_standing_rule": "agent_runtime.chat_settings.standing_rule",
    "chat_standing_rule": "agent_runtime.chat_settings.standing_rule",
    "choices": "agent_runtime.chat_settings.session_model_catalog",
    "dispatched_person_wait_seconds": "agent_runtime.chat_settings.session_controls",
    "inventory_provider": "agent_runtime.chat_settings.session_model_catalog",
    "model_key": "agent_runtime.chat_settings.session_model_catalog",
    "pending_session_approvals": "agent_runtime.chat_settings.session_controls",
    "provider_id": "agent_runtime.chat_settings.session_model_catalog",
    "provider_usage": "agent_runtime.chat_settings.session_model_catalog",
    "queue_skill": "agent_runtime.chat_settings.queue_skill",
    "rejected_chat_skills": "agent_runtime.chat_settings.queue_skill",
    "require_loadable_turn_skills": "agent_runtime.chat_settings.queue_skill",
    "resolved_session_controls": "agent_runtime.chat_settings.session_controls",
    "session_approval_scope": "agent_runtime.chat_settings.session_controls",
    "session_controls": "agent_runtime.chat_settings.session_controls",
    "session_model_facts": "agent_runtime.chat_settings.session_model_catalog",
    "SessionControlStore": "agent_runtime.chat_settings.session_control_store",
    "set_chat_standing_rule": "agent_runtime.chat_settings.standing_rule",
    "skills_refusal": "agent_runtime.chat_settings.queue_skill",
    "speed_options": "agent_runtime.chat_settings.session_controls",
    "STANDING_RULE_CONFIG_KEY": "agent_runtime.chat_settings.standing_rule",
    "turn_approval_policy": "agent_runtime.chat_settings.session_controls",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

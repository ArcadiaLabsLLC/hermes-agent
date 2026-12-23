"""Keeps what a person set on one chat: which models it may use, and the skills waiting for its next turn.

The door of the fork feature ``chat-settings``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``queue_skill``: checks the skills asked for and queues them to load on the chat's next turn only.
- ``session_model_catalog``: lists the provider-owned model choices, and their usage, for native conversation clients.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "choices": "agent_runtime.chat_settings.session_model_catalog",
    "inventory_provider": "agent_runtime.chat_settings.session_model_catalog",
    "model_key": "agent_runtime.chat_settings.session_model_catalog",
    "provider_id": "agent_runtime.chat_settings.session_model_catalog",
    "provider_usage": "agent_runtime.chat_settings.session_model_catalog",
    "queue_skill": "agent_runtime.chat_settings.queue_skill",
    "rejected_chat_skills": "agent_runtime.chat_settings.queue_skill",
    "require_loadable_turn_skills": "agent_runtime.chat_settings.queue_skill",
    "session_model_facts": "agent_runtime.chat_settings.session_model_catalog",
    "skills_refusal": "agent_runtime.chat_settings.queue_skill",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

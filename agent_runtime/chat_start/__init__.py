"""Starts a chat's agent side: seats the instances a chat needs, idle ones first, and says why a chat verb was refused.

The door of the fork feature ``chat-start``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``chat_refusal_codes``: the wire code of a chat verb's refusal, by its reason.
- ``staff``: staffs a workspace with N instances of an agent, reusing idle seated instances before placing new ones.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "chat_refusal_code": "agent_runtime.chat_start.chat_refusal_codes",
    "coordinator_scope": "agent_runtime.chat_start.staff",
    "idle_instances": "agent_runtime.chat_start.staff",
    "reuse_or_place": "agent_runtime.chat_start.staff",
    "running_group_chat_seats": "agent_runtime.chat_start.staff",
    "spawn_refusal": "agent_runtime.chat_start.staff",
    "staff_agent_instances": "agent_runtime.chat_start.staff",
    "StaffRefused": "agent_runtime.chat_start.staff",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

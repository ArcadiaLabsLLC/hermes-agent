"""Which persona a mission-chat target names: one resolver, composed of
:mod:`agent_runtime.agents.identity.persona_assignments` primitives, for the peer roster (``peer_directory``) and the
chat target alike.
"""

from __future__ import annotations

from agent_runtime.agents.identity.persona_assignments.lookups import (
    normalize_persona_or_template_id, persona_id_from_instance_id)
from agent_runtime.vocabulary import safe_assignment_token

__layer__ = "stores"
__all__ = ["resolve_mission_chat_persona_id"]


def resolve_mission_chat_persona_id(persona_id, persona_instance_id) -> str:
    """Resolve the chat target persona from whichever identity the caller sent.

    Prefer the persona id; when it is mangled (a stale instance-shaped id from a
    legacy SessionDB row, a display token, etc.) but the caller also supplied a
    resolvable persona_instance_id, the instance wins instead of failing the
    whole send. Raises ``ValueError`` when neither resolves.
    """
    try:
        return normalize_persona_or_template_id(persona_id)
    except ValueError:
        instance_token = safe_assignment_token(persona_instance_id)
        if instance_token:
            return persona_id_from_instance_id(instance_token)
        raise

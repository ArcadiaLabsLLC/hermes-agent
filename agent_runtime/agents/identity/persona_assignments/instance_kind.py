"""What kind of seat an instance is, read from its id and its agent, never stored.

An instance row stores no kind: the kind follows from whether the row's id is the
persona's own channel id (``persona_instance_id_for(persona_id)``) and whether the
persona is a profile persona. Callers ask :meth:`InstanceKind.of` instead of comparing
ids or testing a ``profile_`` prefix themselves.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from agent_runtime.vocabulary import is_profile_persona
from agent_runtime.agents.identity.persona_assignments.identity import persona_instance_id_for

__layer__ = "policy"

__all__ = ["InstanceKind", "is_machine_local_instance"]


class InstanceKind(StrEnum):
    """The kind of seat an instance is.

    - ``PLACED``: an agent placed by the operator or another agent; its id is not its persona's channel id.
    - ``PROFILE_CHANNEL``: a profile persona's own channel ``personainst_profile_<name>``, opened on the
      persona's id; machine-local, never a placement.
    - ``RESERVED_CHANNEL``: the retired hidden copy ``personainst_<agent>`` of an authored agent. Nothing
      mints it now; a row still on disk is machine-local and never published, and a bind on it is refused.
    """

    PLACED = "placed"
    PROFILE_CHANNEL = "profile_channel"
    RESERVED_CHANNEL = "reserved_channel"

    @classmethod
    def of(cls, instance_id: str, persona_id: str) -> InstanceKind:
        """The kind of the instance ``instance_id`` of persona ``persona_id``."""
        if not persona_id or instance_id != persona_instance_id_for(persona_id):
            return cls.PLACED
        # MUTATION: answer RESERVED_CHANNEL before asking is_profile_persona and the PROFILE_CHANNEL row of
        # test_an_instance_kind_is_read_from_its_id_and_agent reddens.
        if is_profile_persona(persona_id):
            return cls.PROFILE_CHANNEL
        return cls.RESERVED_CHANNEL


def is_machine_local_instance(instance: Any) -> bool:
    """A local stamp survives placement. A persona's own channel needs no stamp to be private."""
    return bool(getattr(instance, "adopted_from_global", None)) or InstanceKind.of(
        getattr(instance, "id", ""), getattr(instance, "persona_id", "")
    ) is not InstanceKind.PLACED

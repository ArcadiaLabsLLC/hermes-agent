"""Whether a persona instance is in flight: the typed reason that blocks a rebind.

:func:`instance_rows_for_persona` reads every instance row of one persona from the store and
classifies each: busy while a chat turn of it is in flight.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.store import EventLog

__layer__ = "lanes"

#: The one busy reason: a chat turn of the instance is in flight.
BUSY_LIVE_BINDING = "live_binding"


def instance_rows_for_persona(persona_id: str, *, event_log: EventLog | None = None) -> list[dict[str, Any]]:
    """Every live persona-instance row bound to ``persona_id``, each classified."""

    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore
    store = PersonaInstanceStore(event_log=event_log)
    rows = [
        {
            "persona_instance_id": instance.id,
            "persona_id": instance.persona_id,
            "mode": instance.mode,
            "state": str(getattr(instance.state, "value", instance.state) or "").strip().lower(),
            "busy_reason": BUSY_LIVE_BINDING if store.turn_in_flight(instance) else None,
        }
        for instance in store.list_all()
        if str(getattr(instance, "persona_id", "") or "") == persona_id
    ]
    return sorted(rows, key=lambda row: row["persona_instance_id"])


__all__ = [
    "BUSY_LIVE_BINDING",
    "instance_rows_for_persona",
]

"""Whether a persona instance is in flight: the typed reason that blocks a rebind or a retire.

:func:`instance_busy_reason` is the pure classifier; :func:`instance_rows_for_persona`
reads every instance row of one persona from the store and classifies each.
"""

from __future__ import annotations

from typing import Any, Mapping

from agent_runtime.store import EventLog
from agent_runtime.vocabulary import optional_text

__layer__ = "lanes"

#: Typed busy reasons. Ordered most- to least-authoritative; the first match wins.
BUSY_LIVE_BINDING = "live_binding"
BUSY_ACTIVE_RUN = "active_run"
# S56 removed BUSY_ACTIVE_WORKER with the worker session store: its arm read
# ``active_worker_session_id``, a field no writer can set any more.
BUSY_ASSIGNMENT_IN_FLIGHT = "assignment_in_flight"
# RT-TASK-BOUND-MISSION-LANES removed BUSY_TASK_BOUND: ``current_task_id`` has no
# live writer, and a stored mission row is archived at serve boot.
BUSY_NON_IDLE_STATE = "non_idle_state"

#: Persona-instance states that are not "in flight". Everything else
#: (``assigned``/``running``/``waiting_on_*``/``self_healing``/``possessed``)
#: is a live lane; the terminal states (``completed``/``blocked``/``closed``)
#: are also idle for rebinding purposes — nothing is executing.
_IDLE_STATES = frozenset({"", "idle", "completed", "blocked", "closed"})


def instance_busy_reason(
    row: Mapping[str, Any],
    *,
    live_binding: bool = False,
) -> str | None:
    """PURE: the typed reason this persona-instance row is in flight, or None.

    ``live_binding`` is the store-verified liveness check
    (``PersonaInstanceStore._has_live_binding``: the referenced run is actually in an
    active state) and outranks the raw pointers, which can be stale. ``goal_id`` is
    deliberately NOT a busy signal — a chat instance can carry a goal pointer while
    nothing is executing.
    """

    if live_binding:
        return BUSY_LIVE_BINDING
    if optional_text(row.get("active_run_id")):
        return BUSY_ACTIVE_RUN
    if optional_text(row.get("current_assignment_id")):
        return BUSY_ASSIGNMENT_IN_FLIGHT
    if _state_text(row.get("state")) not in _IDLE_STATES:
        return BUSY_NON_IDLE_STATE
    return None


def instance_rows_for_persona(persona_id: str, *, event_log: EventLog | None = None) -> list[dict[str, Any]]:
    """Every live persona-instance row bound to ``persona_id``, each classified.

    The whole projection: the canonical ``personainst_<persona>`` channel, the
    ``personainst_<persona>_agent_<hex>`` placement rows and any other row whose
    ``persona_id`` matches.
    """

    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore

    store = PersonaInstanceStore(event_log=event_log)
    rows = [
        _classified_row(store, instance)
        for instance in store.list_all()
        if str(getattr(instance, "persona_id", "") or "") == persona_id
    ]
    return sorted(rows, key=lambda row: row["persona_instance_id"])


def _classified_row(store: Any, instance: Any) -> dict[str, Any]:
    from agent_runtime.vocabulary import to_jsonable

    raw = to_jsonable(instance)
    return {
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "mode": instance.mode,
        "profile_id": instance.profile_id,
        "state": _state_text(raw.get("state")),
        "busy_reason": instance_busy_reason(raw, live_binding=_verified_live(store, instance)),
    }


def _verified_live(store: Any, instance: Any) -> bool:
    """``_has_live_binding`` already fails soft; when it cannot resolve the run the raw
    pointer checks still catch the row, so the gate never opens on an unverifiable one."""

    try:
        return store._has_live_binding(instance)  # the rebind gate IS store maintenance
    except Exception:
        return False


def _state_text(value: Any) -> str:
    return str(getattr(value, "value", value) or "").strip().lower()


__all__ = [
    "BUSY_ACTIVE_RUN",
    "BUSY_ASSIGNMENT_IN_FLIGHT",
    "BUSY_LIVE_BINDING",
    "BUSY_NON_IDLE_STATE",
    "instance_busy_reason",
    "instance_rows_for_persona",
]

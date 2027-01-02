"""The schedule verbs — ``arm | disarm | list | pause | resume | move`` — shared by ``runtime.schedule.*`` and the ``schedule_manage`` tool.

Dispatcher plan §2.3, §4 (B4). Each verb builds a :class:`ServeTickScheduler` view over the files
(``schedule_store``) and answers a JSON-able dict; the serve's ticker reads the same files at its next
look, so a verb needs no handle on the running ticker. Refusals raise ``WorkRefused``.

``arm`` params: ``key``; ``trigger`` (the wire: ``{kind, at, minutes, expr, tz, root, settle_seconds}``); ``action``
(``{type: persona_prompt | run_assignment | run_task, …}``); ``replace: true`` overwrites the
record already under the key (an edit) where a plain second arm joins it. A run_task may supply its
queue note; otherwise the scheduler binds it from the board when creating the record.

``arm`` takes ``chat_id``, the saved chat every run goes to, and a ``title``; an edit that leaves one out keeps it. The
agent that holds the chat runs it, whatever copy ``action`` names. A schedule of before, with ``chat_id`` null, runs
nothing until an edit names one (``needs_chat``).

``arm`` also takes ``ends`` (``{after_fires: <int >= 1> | null, until: <aware ISO time> | null}``) and
``skip_while_running`` (default true for a ``run_task``). ``enabled``: false arms it paused, true turns a paused one on;
without it a replaced schedule stays paused or on, as it was. ``pause`` / ``resume`` take ``key`` and answer
``{schedule}``, as ``move`` does, which takes the ``chat_id`` it goes to and ``enabled: true`` to turn it on there; a key
nothing is armed under refuses ``schedule_not_found``. A schedule a paired device armed or
resumed carries ``device`` and is paused once that device is removed; whoever resumes it, it is theirs. Every answered
record is ``schedule_store.record_wire``: the stored record plus ``last_result``
(``RT-SCHEDULE-PAUSE-END-AND-LAST-RESULT``).

Asked for an account (``account``), ``list`` answers that account's schedules, and every other verb refuses another
account's (``other_account``); ``others`` is how many more run on this computer. Each goes on running whoever asks.

``list`` answers ``supports`` beside ``schedules``: the words (:data:`SUPPORTS`) a client waits for before it
shows a control (``RT-SCHEDULE-RUN-TASK-REPEATS``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work_schedules import schedule_store
from agent_runtime.work_schedules.schedule_verbs import SCHEDULE_VERBS
from agent_runtime.work_schedules.scheduler import Trigger
from agent_runtime.work_schedules.serve_scheduler import ServeTickScheduler

__layer__ = "lanes"
__all__ = ["SUPPORTS", "execute"]

#: What this scheduler serves, as ``runtime.schedule.list`` says it: ``run_task`` (the action), ``replace``
#: (``arm``'s overwrite), ``chat`` (``arm``'s ``chat_id`` and ``title``, and ``move``), ``pause`` (the
#: pause and resume verbs), ``ends`` and ``skip_while_running`` (``arm``'s
#: fields), ``last_result`` (on every record), ``monitor_readings`` (a ``persona_prompt``'s ``monitor_id``: that Lens
#: monitor's readings are written into the message at each fire).
SUPPORTS: tuple[str, ...] = ("run_task", "replace", "chat", "pause", "ends", "skip_while_running", "last_result",
                            "monitor_readings")


#: The longest ``chat_id`` or ``title``.
_WORDS = 200


def _schedule_key(params: Mapping[str, Any]) -> str:
    key = str(params.get("key") or "").strip()
    if not key:
        raise WorkRefused(Reason.INVALID, "key is required")
    return key


def _trigger(raw: Any) -> Trigger:
    if not isinstance(raw, Mapping):
        raise WorkRefused(Reason.INVALID, "trigger is required")
    return schedule_store.trigger_from_wire(raw)


def _arm(scheduler: ServeTickScheduler, params: Mapping[str, Any], armed_by: str) -> dict[str, Any]:
    key = _schedule_key(params)
    raw_action = params.get("action")
    if not isinstance(raw_action, Mapping):
        raise WorkRefused(Reason.INVALID, "action is required")
    scheduler.arm(key, _trigger(params.get("trigger")), schedule_store.action_from_wire(raw_action), armed_by=armed_by,
                  replace=params.get("replace") is True, ends=schedule_store.ends_from_wire(params.get("ends")),
                  skip_while_running=_flag(params, "skip_while_running"), enabled=_flag(params, "enabled"),
                  chat_id=_words(params, "chat_id"), title=_words(params, "title"))
    record = schedule_store.load_one(key)
    return {"schedule": None if record is None else schedule_store.record_wire(record)}


def _words(params: Mapping[str, Any], name: str) -> str | None:
    value = params.get(name)
    if value is not None and (not isinstance(value, str) or len(value) > _WORDS):
        raise WorkRefused(Reason.SCHEDULE_INVALID, f"{name} is at most {_WORDS} characters")
    return None if value is None else " ".join(value.split())


def _flag(params: Mapping[str, Any], name: str) -> bool | None:
    value = params.get(name)
    if value is not None and not isinstance(value, bool):
        raise WorkRefused(Reason.SCHEDULE_INVALID, f"{name} is true or false")
    return value


def _pause(scheduler: ServeTickScheduler, params: Mapping[str, Any], _armed_by: str) -> dict[str, Any]:
    return {"schedule": schedule_store.record_wire(scheduler.set_enabled(_schedule_key(params), False))}


def _resume(scheduler: ServeTickScheduler, params: Mapping[str, Any], _armed_by: str) -> dict[str, Any]:
    return {"schedule": schedule_store.record_wire(scheduler.set_enabled(_schedule_key(params), True))}


def _move(scheduler: ServeTickScheduler, params: Mapping[str, Any], _armed_by: str) -> dict[str, Any]:
    return {"schedule": schedule_store.record_wire(scheduler.move(
        _schedule_key(params), _words(params, "chat_id"), enabled=_flag(params, "enabled")))}


def _disarm(scheduler: ServeTickScheduler, params: Mapping[str, Any], _armed_by: str) -> dict[str, Any]:
    key = _schedule_key(params)
    return {"key": key, "disarmed": scheduler.disarm(key)}


def _list(scheduler: ServeTickScheduler, _params: Mapping[str, Any], _armed_by: str) -> dict[str, Any]:
    records = scheduler.records()
    own = [record for record in records if scheduler.is_asked_by_its_own(record)]
    return {"schedules": [schedule_store.record_wire(record) for record in own],
            "others": sum(record.enabled for record in records) - sum(record.enabled for record in own),
            "supports": list(SUPPORTS)}


_OPS: dict[str, Callable[[ServeTickScheduler, Mapping[str, Any], str], dict[str, Any]]] = dict(
    zip(SCHEDULE_VERBS, (_arm, _disarm, _list, _pause, _resume, _move), strict=True))


def execute(op: str, params: Mapping[str, Any] | None, *, armed_by: str,
            scheduler: ServeTickScheduler | None = None, device: Mapping[str, str] | None = None,
            own_only: bool = False, account: str | None = None) -> dict[str, Any]:
    """``account``: the account that asks, which is told of its own schedules and changes no other. ``own_only``: an agent asks, and changes no schedule but those ``armed_by`` armed. ``device`` (``devices.device_note``): the paired device that asks, whose the schedule it arms or resumes is."""

    verb = _OPS.get(op)
    if verb is None:
        raise WorkRefused(Reason.INVALID, f"unknown schedule verb {op!r}")
    scheduler = scheduler or ServeTickScheduler()
    scheduler.device = device
    scheduler.account = account
    scheduler.only_of = armed_by if own_only else None
    return verb(scheduler, dict(params or {}), armed_by)

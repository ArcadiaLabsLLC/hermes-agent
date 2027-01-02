"""Scheduled work: armed schedules fire on the serve's tick, each fire a queued turn or a claimed board row.

The door of the fork feature ``work-schedules``: the serve, its RPC methods (``runtime.schedule.*``), the plugin's
``schedule_manage`` tool and every other fork feature import only the names in ``__all__``; the modules here import
one another, never this door. Its modules:

- ``serve_scheduler.py``: ``ServeTickScheduler`` — the serve's scheduler and its ticker thread.
- ``scheduler.py``: the SCHEDULER contract: triggers, actions and what an armed schedule is (dispatcher plan §2.3).
- ``schedule_clock.py``: our own EVERY / CRON maths, the same on every platform (no upstream cron).
- ``schedule_store.py``: armed schedules on disk, ``store/schedules/<key>.json``.
- ``job_chat.py``: the one chat a schedule runs in: whether it can, and which agent copy holds it now.
- ``monitor_look.py``: whether a fire may carry a Lens monitor's readings, and the message with them.
- ``schedule_ops.py``: the ``arm | disarm | list | pause | resume | move`` verbs ``runtime.schedule.*`` and the tool share.
- ``schedule_verbs.py``: the verbs' names, for what registers them without loading the scheduler.
- ``schedule_tool.py``: ``schedule_manage``, the opt-in ``schedule`` toolset's one tool.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS: dict[str, str] = {
    "execute": "agent_runtime.work_schedules.schedule_ops",
    "handle_schedule_manage": "agent_runtime.work_schedules.schedule_tool",
    "SCHEDULE_MANAGE_SCHEMA": "agent_runtime.work_schedules.schedule_tool",
    "schedule_ops": "agent_runtime.work_schedules.schedule_ops",
    "SCHEDULE_VERBS": "agent_runtime.work_schedules.schedule_verbs",
    "SCHEDULE_TOOLSET": "agent_runtime.work_schedules.schedule_tool",
    "ServeTickScheduler": "agent_runtime.work_schedules.serve_scheduler",
    "start_schedule_ticker": "agent_runtime.work_schedules.serve_scheduler",
    "wake_schedule_ticker": "agent_runtime.work_schedules.serve_scheduler",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)

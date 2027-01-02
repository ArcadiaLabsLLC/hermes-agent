"""A schedule's look at a Lens monitor: whether this fire may have the monitor's readings, and the message with them.

Judged at EACH fire, before the agent's chat is touched, so a refused look starts nothing. Every no is
``monitor_unreadable`` and says why; the schedule's ``last_result`` shows it."""

from __future__ import annotations

from datetime import datetime

from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work_schedules.schedule_store import ScheduleRecord
from agent_runtime.work_schedules.scheduler import PersonaPrompt

__layer__ = "lanes"

#: What ``runtime.schedule.arm`` stamps on a schedule its person set; an agent's tool stamps its own name.
PERSON = "operator"


def monitor_look(record: ScheduleRecord, action: PersonaPrompt, chat_account: str | None, now: datetime) -> str:
    """The message. ``chat_account``: the account the schedule's chat names, which must be the monitor's."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.devices import own_account_scope
    from agent_runtime.lens import LensPrincipal, LensRefusal, LensStore, MonitorState, look_message
    from agent_runtime.vocabulary import NotFound

    def no(why: str) -> WorkRefused:
        return WorkRefused(Reason.MONITOR_UNREADABLE, why)

    # MUTATION: drop this and test_monitor_look's schedule set by an agent's tool reads the monitor.
    if record.armed_by != PERSON:
        raise no("an agent set this schedule; only you can have a monitor's readings sent")
    try:
        owner = LensStore().owner_of(action.monitor_id)
        if owner is None:
            raise no("the monitor belongs to no account")
        # MUTATION: skip this and test_monitor_look's look for another account than this computer's is sent.
        if own_account_scope() not in (None, owner):
            raise no("the monitor is not of this computer's account")
        # MUTATION: skip this and test_a_chat_that_does_not_name_the_account_is_not_sent_the_readings reddens.
        if chat_account != owner:
            raise no("the schedule's chat is not of the monitor's account")
        store = LensStore(principal=LensPrincipal(owner))
        monitor = store.get(action.monitor_id)
    except LensRefusal as gone:
        raise no("the monitor is not on this computer any more") from gone
    if monitor["state"] != MonitorState.ENABLED.value:
        raise no(f"the monitor is {monitor['state']}")
    try:
        workspace = PersonaInstanceStore().get(action.persona_instance_id).workspace_id
    except NotFound as gone:
        raise WorkRefused(Reason.PERSONA_UNAVAILABLE, action.persona_instance_id) from gone
    # MUTATION: drop this and test_monitor_look's agent of another workspace is sent the readings.
    if not workspace or workspace != monitor["workspace_id"]:
        raise no("the agent is not in the monitor's workspace")
    return look_message(store, monitor["sealed"]["manifest"], action.prompt, since=record.last_fire, now=now)

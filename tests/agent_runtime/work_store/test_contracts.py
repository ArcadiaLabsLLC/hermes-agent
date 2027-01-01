"""The work library contract: SCHEDULER (plan §2, stage B1).

Killing mutation: ``Reason`` drops ``already_taken`` → ``test_reasons_cover_writer_refusals`` red.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work_schedules.scheduler import Trigger, TriggerKind

@pytest.mark.parametrize("build", [
    lambda: Trigger.every(0),
    lambda: Trigger.at_utc(datetime(2026, 10, 18, 12)),  # naive
    lambda: Trigger.when_idle(""),
    lambda: Trigger(TriggerKind.WHEN_IDLE, root="r", settle_seconds=0),
])
def test_malformed_trigger_is_schedule_invalid(build):
    with pytest.raises(WorkRefused) as refused:
        build()
    assert refused.value.reason is Reason.SCHEDULE_INVALID


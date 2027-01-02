"""The shared schedule cases (``tests/fixtures/schedule_cases.json``) through ``runtime.schedule.*``.

Each case arms its trigger at ``after`` and ticks at each fire: the schedule's ``next_fire`` must walk the
case's fires, the same answer on every platform (``schedule_clock`` uses the standard library only).
Each refused trigger is refused at arm and stores nothing.

Killing mutations, each watched red (``_lane_logs/hmsched2/mut.log``):
- ``CronSpec`` matches day of month AND day of week always -> "... both set match either" red.
- ``next_after`` never looks behind a clock change -> "... armed just after the spring change ..." red.
- a skipped wall time is read at the offset after the change (fold=1) -> the New York 02:30 case red.
- ``parse_cron`` takes six fields -> refused "six fields" red.
- ``_item`` takes a step on a single value -> refused "a step on a single value" red.
- ``zone`` answers UTC for an unknown zone -> refused "an unknown zone" red.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.work_schedules import schedule_store
from agent_runtime.work_schedules import schedule_ops
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work_schedules import ServeTickScheduler
from tests.agent_runtime.job_chats import every_job_has_a_chat

CASES = json.loads((Path(__file__).parents[2] / "fixtures" / "schedule_cases.json").read_text(encoding="utf-8"))
#: A turn door that queues nothing: the cases read when a schedule fires, not what the fire runs.
_ran = lambda *_args, **_kw: SimpleNamespace(run_id="run-1")  # noqa: E731
TURNS = SimpleNamespace(queue_message=_ran, submit_message=_ran)
ACTION = {"type": "persona_prompt", "persona_instance_id": "inst-1", "prompt": "hello"}


@pytest.fixture(autouse=True)
def chats(monkeypatch):
    every_job_has_a_chat(monkeypatch)


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def _next_fire(scheduler: ServeTickScheduler) -> datetime:
    [wire] = schedule_ops.execute("list", {}, armed_by="operator", scheduler=scheduler)["schedules"]
    return datetime.fromisoformat(wire["next_fire"])


@pytest.mark.parametrize("case", CASES["cases"], ids=[case["name"] for case in CASES["cases"]])
def test_a_shared_case_fires_where_the_cases_say(case):
    clock = _Clock(datetime.fromisoformat(case["after"]))
    scheduler = ServeTickScheduler(executor=TURNS, clock=clock, machine=lambda: "machine-a")
    schedule_ops.execute("arm", {"key": "case", "trigger": case["trigger"], "action": ACTION}, armed_by="operator",
                         scheduler=scheduler)
    walked = []
    for _ in case["next"]:
        walked.append(_next_fire(scheduler))
        clock.now = walked[-1]
        scheduler.tick()
    assert walked == [datetime.fromisoformat(stamp) for stamp in case["next"]]


@pytest.mark.parametrize("case", CASES["refused"], ids=[case["name"] for case in CASES["refused"]])
def test_a_trigger_outside_our_kinds_is_refused_at_arm(case):
    with pytest.raises(WorkRefused) as refused:
        schedule_ops.execute("arm", {"key": "bad", "trigger": case["trigger"], "action": ACTION},
                             armed_by="operator", scheduler=ServeTickScheduler(machine=lambda: "machine-a"))
    assert refused.value.reason is Reason.SCHEDULE_INVALID and schedule_store.load_all() == []

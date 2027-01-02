"""An agent changes a schedule in the chats' process in the moment the serve fires it: what the agent did stays.

Two real processes: this one fires, the other runs the ``schedule_manage`` tool while the fire's door is open.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from agent_runtime.work import GoalMode
from agent_runtime.work_schedules import ServeTickScheduler, schedule_ops, schedule_store
from agent_runtime.work_schedules.scheduler import RunTask, Trigger

from tests.agent_runtime.job_chats import every_job_has_a_chat

T0 = datetime(2026, 10, 18, 12, 0, tzinfo=UTC)
TASK = RunTask("ws-1", "repo", "RT-N", "inst-1", GoalMode.NONE, note="queue.md")
PROMPT = {"persona_instance_id": "inst-2", "prompt": "the new words"}

_CHATS_PROCESS = """
import json, os, sys
from agent_runtime.work_schedules import handle_schedule_manage
from agent_runtime.work_schedules import schedule_tool
schedule_tool._calling_agent = lambda: "inst-2"
schedule_tool._told_schedules = lambda records, _chat: {record.key: True for record in records}  # no chat is saved here
from agent_runtime.work_schedules import serve_scheduler
from agent_runtime.work_schedules.job_chat import JobChat
serve_scheduler.chat_to_run_in = lambda chat, **_: JobChat(chat or "chat-1", "inst-2", None)
print("ready", flush=True)
for line in sys.stdin:
    env, args = json.loads(line)
    os.environ.update(env)
    print(handle_schedule_manage(args), flush=True)
"""


@pytest.fixture(autouse=True)
def chats(monkeypatch):
    every_job_has_a_chat(monkeypatch)


@pytest.fixture(scope="module")
def chats_process():
    with subprocess.Popen([sys.executable, "-c", _CHATS_PROCESS], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as child:
        assert child.stdout.readline() == "ready\n"
        yield child
        child.stdin.close()


@pytest.fixture
def agent(chats_process):
    """The agent's tool, run in the chats' process on this test's home."""

    def call(action, **args):
        env = {name: value for name, value in os.environ.items() if "HERMES" in name}
        chats_process.stdin.write(json.dumps([env, {"action": action, "key": "job", **args}]) + "\n")
        chats_process.stdin.flush()
        answer = json.loads(chats_process.stdout.readline())
        assert "error" not in answer, answer
        return answer
    return call


def _fire_while(change, trigger=Trigger.every(5)):
    """Fire ``job`` once; ``change`` runs while the fire is under way."""

    def door(_ref, _persona, request_id, *_args, **_kw):
        change()
        return SimpleNamespace(run_id=f"root/{request_id}")

    serve = ServeTickScheduler(start_row=door, machine=lambda: "machine-a", clock=lambda: T0)
    serve.arm("job", trigger, TASK, armed_by="tool:schedule_manage:inst-2")
    [receipt] = serve.tick(T0 + timedelta(minutes=5))
    assert receipt["refused"] is None
    return serve


def test_a_schedule_paused_while_it_fires_stays_paused(agent):
    _fire_while(lambda: agent("pause"))
    record = schedule_store.load_one("job")
    assert record.enabled is False
    assert record.fires == 1 and record.last_fire == T0 + timedelta(minutes=5)  # and its fire still counts


def test_a_schedule_removed_while_it_fires_stays_gone(agent):
    _fire_while(lambda: agent("disarm"))
    assert schedule_store.load_one("job") is None


def test_a_schedule_paused_while_another_fires_does_not_fire(agent):
    fired = []

    def door(_ref, _persona, request_id, *_args, **_kw):
        fired.append(request_id)
        agent("pause")
        return SimpleNamespace(run_id=f"root/{request_id}")

    serve = ServeTickScheduler(start_row=door, machine=lambda: "machine-a", clock=lambda: T0)
    for key in ("first", "job"):
        serve.arm(key, Trigger.every(5), TASK, armed_by="tool:schedule_manage:inst-2")
    serve.tick(T0 + timedelta(minutes=5))
    assert len(fired) == 1 and fired[0].startswith("first")


@pytest.mark.parametrize("fired", [Trigger.every(5), Trigger.at_utc(T0)], ids=["repeating", "once"])
def test_a_schedule_edited_while_it_fires_keeps_the_edit(agent, fired):
    _fire_while(lambda: agent("arm", replace=True, trigger={"kind": "every", "minutes": 99}, **PROMPT), fired)
    record = schedule_store.load_one("job")
    assert record.trigger.minutes == 99 and record.action.prompt == PROMPT["prompt"]
    assert record.next_fire > datetime.now(UTC)  # from the edit on, not from the fire

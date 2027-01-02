"""A schedule's runs go to the one chat it names, whatever chat its agent is in, and it pauses when that chat is gone."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_binding import bind_chat
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work_schedules import ServeTickScheduler, execute, schedule_store
from agent_runtime.work_schedules.scheduler import PersonaPrompt, Trigger
from tests.agent_runtime.chat_seed import agent_with_profile, chat_store
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

T0 = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
HOURLY = {"kind": "every", "minutes": 60}


@pytest.fixture
def desk(recorded_owner):  # noqa: F811
    """An agent with two chats, ``other`` its current one, and the scheduler with a clock of its own."""
    home, agent = agent_with_profile("neko")
    made = SimpleNamespace(owner=recorded_owner, home=home, agent=agent.id, now=T0)
    made.chat, made.other = (recorded_owner.create_chat(home, agent.id, title=name, request_id=name) for name in ("job", "other"))
    bind_chat(PersonaInstanceStore(), persona_id="neko", session_id=made.other, persona_instance_id=agent.id)
    made.scheduler = ServeTickScheduler(machine=lambda: "machine-a", clock=lambda: made.now)

    def ask(op, key="daily", **params):
        answer = execute(op, {"key": key, **params}, armed_by="operator", scheduler=made.scheduler)
        return answer.get("schedule", answer)

    def arm(key="daily", **params):
        action = {"type": "persona_prompt", "persona_instance_id": agent.id, "prompt": f"water for {key}"}
        return ask("arm", key, **{"trigger": HOURLY, "action": action, "chat_id": made.chat, **params})

    def hour():
        made.now += timedelta(hours=1)
        return made.scheduler.tick()

    def sent():
        return [(message["session_id"], message["text"]) for message in recorded_owner.sent]
    made.ask, made.arm, made.hour, made.sent = ask, arm, hour, sent
    return made


def _refused(call, *args, **kwargs):
    with pytest.raises(WorkRefused) as no:
        call(*args, **kwargs)
    return no.value.reason


def test_a_job_runs_in_its_chat_while_another_is_the_current_one(desk):
    made = desk.arm(title="Morning round")
    assert (made["chat_id"], made["title"]) == (desk.chat, "Morning round")
    [fire] = desk.hour()
    assert fire["refused"] is None and desk.sent() == [(desk.chat, "water for daily")]
    assert PersonaInstanceStore().get(desk.agent).default_chat_session_id == desk.other
    # An edit that names neither keeps both, and a paused one stays paused.
    desk.ask("pause")
    edited = desk.arm(chat_id=None, replace=True)
    assert (edited["chat_id"], edited["title"], edited["enabled"]) == (desk.chat, "Morning round", False)


def test_a_job_without_a_chat_runs_nothing_and_says_what_it_needs(desk):
    assert _refused(desk.arm, chat_id=None) is Reason.NEEDS_CHAT and schedule_store.load_all() == []
    desk.arm()
    schedule_store.save(schedule_store.load_one("daily").evolve(chat_id=None))  # a schedule of before
    desk.hour()
    [told] = execute("list", {}, armed_by="operator", scheduler=desk.scheduler)["schedules"]
    assert desk.sent() == [] and (told["enabled"], told["chat_id"]) == (False, None)
    assert told["last_result"]["verdict"] == "paused" and "needs a chat" in told["last_result"]["detail"]
    assert desk.arm(replace=True, enabled=True)["last_result"] is None
    desk.hour()
    assert desk.sent() == [(desk.chat, "water for daily")]


def test_a_store_that_does_not_open_pauses_no_job(desk, monkeypatch):
    from agent_runtime import chats

    desk.arm()

    def unread(_chat):
        raise chats.ChatNotFound("session_db_unavailable")
    with monkeypatch.context() as patch:
        patch.setattr(chats, "open_chat", unread)
        assert [told["kind"] for told in desk.hour()] == ["schedule.queued"]
    assert schedule_store.load_one("daily").enabled
    desk.scheduler.tick()
    assert desk.sent() == [(desk.chat, "water for daily")]

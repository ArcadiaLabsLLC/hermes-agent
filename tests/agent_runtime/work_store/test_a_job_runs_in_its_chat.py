"""A schedule's runs go to the one chat it names, whatever chat its agent is in, and it pauses when that chat is gone."""

from __future__ import annotations

import dataclasses
import threading
from contextlib import closing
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

    def unread(_chat, **_):
        raise chats.ChatNotFound("session_db_unavailable")
    with monkeypatch.context() as patch:
        patch.setattr(chats, "open_chat", unread)
        assert [told["kind"] for told in desk.hour()] == ["schedule.queued"]
    assert schedule_store.load_one("daily").enabled
    desk.scheduler.tick()
    assert desk.sent() == [(desk.chat, "water for daily")]


def test_a_job_has_at_most_one_run_waiting(desk):
    """Two jobs due during a reply run one after the other once it is done; one due again meanwhile is skipped."""
    desk.owner.start(desk.chat, desk.home)
    desk.arm()
    desk.arm("nightly")
    desk.hour()
    assert desk.sent() == [(desk.chat, "water for daily"), (desk.chat, "water for nightly")]
    first = schedule_store.load_one("daily").last_fire
    assert [(told["kind"], told["reason"]) for told in desk.hour()] == [("schedule.skipped", "still_waiting")] * 2
    result = schedule_store.last_result("daily")
    assert (result["verdict"], result["detail"]) == ("skipped", "its last run still waits for its chat")
    assert result["run_id"].startswith(f"{desk.chat}/sched:daily:") and len(desk.sent()) == 2
    assert schedule_store.load_one("daily").last_fire > first and schedule_store.load_one("daily").fires == 1
    for _run in ("daily", "nightly"):
        desk.owner.end(desk.chat)
        desk.owner.take(desk.chat, desk.home)
    desk.hour()  # one runs, none waits
    assert len(desk.sent()) == 4


def test_a_full_chat_is_tried_again(desk):
    from hermes_cli.gateway_client import GatewayRPCError

    desk.arm()
    desk.owner.refuses = GatewayRPCError("queue_full")
    [held] = desk.hour()
    assert (held["kind"], held["reason"]) == ("schedule.queued", "work_unavailable")
    desk.owner.refuses = None
    [fire] = desk.scheduler.tick()
    assert fire["refused"] is None and desk.sent() == [(desk.chat, "water for daily")]


def test_one_chat_takes_one_until_done_job(desk):
    task = {"type": "run_task", "workspace_id": "ws1", "slot": "repo", "task_id": "RT-N", "note": "q.md",
            "persona_instance_id": desk.agent, "goal_mode": "until_done"}
    desk.arm("first", action=task)
    assert _refused(desk.arm, "second", action=task) is Reason.SCHEDULE_INVALID
    desk.arm("second", action={**task, "goal_mode": "none"})
    desk.arm("third", action=task, chat_id=desk.other)
    desk.arm("first", action=task, replace=True)  # its own edit


def _paused(desk, key="daily"):
    [told] = [one for one in execute("list", {}, armed_by="operator")["schedules"] if one["key"] == key]
    return None if told["enabled"] else (told["last_result"] or {}).get("detail")


@pytest.mark.parametrize(("gone", "why"), [("delete", "its chat was deleted"), ("archive", "its chat is archived"),
                                           ("retire", "the agent copy that had its chat was removed")])
def test_a_deleted_or_archived_chats_job_pauses_and_says_why(desk, gone, why):
    desk.arm()
    desk.arm("elsewhere", chat_id=desk.other)
    with closing(chat_store(desk.home)) as db:
        if gone == "delete":
            db.sessions.delete(desk.chat, media_root=desk.home)
        elif gone == "archive":
            db.sessions.set_archived(desk.chat, True)
        else:
            PersonaInstanceStore().retire(desk.agent)
    told = desk.scheduler.tick()  # not first when it is due
    assert {one["key"] for one in told} == ({"daily", "elsewhere"} if gone == "retire" else {"daily"})
    assert _paused(desk) == why
    assert _refused(desk.ask, "resume") is Reason.NEEDS_CHAT and _paused(desk) == why
    assert desk.hour() == [] if gone == "retire" else len(desk.hour()) == 1
    if gone == "archive":
        with closing(chat_store(desk.home)) as db:
            db.sessions.set_archived(desk.chat, False)
        assert desk.ask("resume")["last_result"] is None


def test_what_takes_a_chat_away_wakes_the_scheduler(desk):
    from agent_runtime.chat_binding.owner_chat_moves import _tell_moves
    from agent_runtime.store import RING_SCHEDULES, wake_on

    woken = threading.Event()
    wake_on(RING_SCHEDULES, woken)
    for move, wakes in (("renamed", False), ("deleted", True), ("archived", True)):
        woken.clear()
        _tell_moves(desk.chat, desk.agent, "neko", None, [move])
        assert woken.is_set() is wakes, move
    woken.clear()
    PersonaInstanceStore().retire(desk.agent)
    assert woken.is_set()


def _second_copy(desk):
    store = PersonaInstanceStore()
    store.write(dataclasses.replace(store.get(desk.agent), id="personainst_neko_2", default_chat_session_id=None))
    return store, "personainst_neko_2"


def test_a_moved_chats_job_runs_with_the_copy_that_has_it_now(desk):
    from agent_runtime.chat_binding.persona_chat_move import move_chat
    from agent_runtime.chats import open_chat_writer

    desk.arm()
    store, second = _second_copy(desk)
    with open_chat_writer(desk.chat) as db:
        move_chat(session_db=db, session_id=desk.chat, to_instance_id=second, requested_by="operator", store=store)
    store.retire(desk.agent)
    [fire] = desk.hour()
    assert fire["refused"] is None and desk.sent() == [(desk.chat, "water for daily")]
    assert schedule_store.load_one("daily").action.persona_instance_id == second


def test_a_job_moves_to_another_chat(desk):
    made = desk.arm()
    _store, second = _second_copy(desk)
    theirs = desk.owner.create_chat(desk.home, second, title="second", request_id="second")
    moved = desk.ask("move", chat_id=theirs)
    assert (moved["chat_id"], moved["action"]["persona_instance_id"]) == (theirs, second)
    assert moved["next_fire"] == made["next_fire"]
    assert _refused(desk.ask, "move", chat_id=None) is Reason.NEEDS_CHAT
    assert _refused(desk.ask, "move", "nope", chat_id=theirs) is Reason.SCHEDULE_NOT_FOUND
    desk.ask("pause")
    assert desk.ask("move", chat_id=desk.other)["enabled"] is False
    assert desk.ask("move", chat_id=desk.chat, enabled=True)["enabled"] is True
    desk.hour()
    assert desk.sent() == [(desk.chat, "water for daily")]


def test_a_job_moved_while_it_fires_stays_moved(desk, monkeypatch):
    desk.arm()
    submit = desk.owner.submit

    def moved_meanwhile(*args, **kwargs):
        desk.ask("move", chat_id=desk.other)
        return submit(*args, **kwargs)
    monkeypatch.setattr(desk.owner, "submit", moved_meanwhile)
    desk.hour()
    after = schedule_store.load_one("daily")
    assert after.chat_id == desk.other and after.next_fire == desk.now + timedelta(hours=1)
    assert desk.scheduler.tick() == [] and desk.sent() == [(desk.chat, "water for daily")]

"""``ServeTickScheduler`` — the serve's scheduler over ``store/schedules/`` (dispatcher plan §2.3, §6 B4).

The schedule files, the agent and its chat are this test's isolated home; the chat's session owner is a
recorded one, the clock and the machine are pinned.

Killing mutations (each recorded red in the B4 commit body):
* ``tick`` ignores ``can_dispatch`` → ``test_tick_fires_nothing_once_the_drain_begins`` red;
* ``max_parallel`` ignored → ``test_overcap_queues_with_waited_s`` red;
* ``WHEN_IDLE`` fires at its first idle look → ``test_when_idle_needs_a_minute_of_rest`` red.
"""

from __future__ import annotations

import dataclasses
import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from agent_runtime.turn_requests import lent_runs
from agent_runtime.work_schedules.schedule_store import schedules_dir
from agent_runtime.work_schedules import schedule_store
from agent_runtime.work_schedules import schedule_ops
from agent_runtime.work.boards.work_store.executor import Assignment, GoalMode
from agent_runtime.work.boards.work_store.models import Brief
from agent_runtime.work import RowRef
from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work_schedules.scheduler import PersonaPrompt, RunAssignment, RunTask, Trigger
from agent_runtime.work_schedules import ServeTickScheduler
from agent_runtime.work_schedules.serve_scheduler import ABANDON_AFTER, NEXT_DUE_FILE, ORIGIN_KEY

from tests.agent_runtime.chat_seed import agent_with_profile
from tests.agent_runtime.job_chats import every_job_has_a_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

ROOT = "persona_chat_root_sched"
T0 = datetime(2026, 10, 18, 12, 0, tzinfo=UTC)
AGENT = "personainst_neko_1"
PROMPT = PersonaPrompt(AGENT, "Morning: read the queue and say what is READY.")


@pytest.fixture(autouse=True)
def sent(recorded_owner, monkeypatch):  # noqa: F811
    """What the owner of the agent's chat was sent."""
    home, agent = agent_with_profile("neko")
    chat = recorded_owner.create_chat(home, agent.id, title="neko", request_id="open")
    every_job_has_a_chat(monkeypatch, agent=agent.id, chat=chat)
    return recorded_owner.sent


class _Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def _scheduler(**kw):
    clock = kw.pop("clock", _Clock())
    executor = PersonaTurnExecutor()
    kw.setdefault("machine", lambda: "machine-a")
    return ServeTickScheduler(executor=executor, clock=clock, **kw), clock


def test_a_schedule_due_while_no_serve_ran_fires_once_at_the_next_boot():
    """RT-NAMESPACE-STAMP (namespace plan §2.2, G7): a namespace with no serve fires nothing; when its
    serve next boots, a record that missed twenty periods fires exactly ONCE, never once per period."""
    scheduler, clock = _scheduler()
    scheduler.arm("morning", Trigger.every(30), PROMPT)
    clock.now = T0 + timedelta(hours=10)
    booted, _ = _scheduler(clock=clock)  # the next boot: a fresh ticker over the same schedule files
    assert [receipt["kind"] for receipt in booted.tick()] == ["schedule.fire"]
    assert booted.tick() == []
    assert len(lent_runs(ORIGIN_KEY)) == 1
    assert booted.armed()[0].next_fire > clock.now


def test_every_fire_sends_a_turn_and_advances_next_fire(sent):
    scheduler, clock = _scheduler()
    armed = scheduler.arm("morning", Trigger.every(30), PROMPT)
    assert armed.next_fire == T0 + timedelta(minutes=30) and armed.owner_machine == "machine-a"
    assert json.loads((schedules_dir() / "morning.json").read_text(encoding="utf-8"))["key"] == "morning"
    assert scheduler.tick(T0 + timedelta(minutes=29)) == []
    clock.now = T0 + timedelta(minutes=31)
    [receipt] = scheduler.tick()
    assert receipt["kind"] == "schedule.fire" and receipt["refused"] is None and receipt["waited_s"] == 0
    [run] = lent_runs(ORIGIN_KEY)
    assert [(ask["session_id"], ask["text"]) for ask in sent] == [(run.root_session_id, PROMPT.prompt)]
    assert run.origin[ORIGIN_KEY] == "morning" and receipt["run_id"] == run.run_id
    [record] = schedule_store.load_all()
    assert record.last_fire == clock.now and record.next_fire == clock.now + timedelta(minutes=30)
    # The same fire re-presented (a crash before the advance was written) is the same run.
    schedule_store.save(record.evolve(next_fire=T0 + timedelta(minutes=30)))
    scheduler.tick()
    assert len(lent_runs(ORIGIN_KEY)) == 1


def test_a_fire_waits_behind_the_turn_its_chat_runs(recorded_owner):  # noqa: F811
    """RT-D3 by construction: a fire is a message of its own behind whatever the chat runs, never a steer."""
    scheduler, _ = _scheduler()
    for key in ("now", "then"):
        scheduler.arm(key, Trigger.at_utc(T0), PROMPT)
        [receipt] = scheduler.tick(T0)
        if key == "now":
            recorded_owner.take(receipt["run_id"].partition("/")[0], recorded_owner.sent[0]["home"])
    assert {run.origin[ORIGIN_KEY]: run.phase for run in lent_runs(ORIGIN_KEY)} == {"now": "running", "then": "queued"}
    assert schedule_store.load_all() == []  # AT is one-shot


@pytest.mark.parametrize("trigger", [Trigger.at_utc(T0), Trigger.every(5)], ids=["once", "repeating"])
def test_a_fire_refused_for_now_stays_due_under_its_own_id_and_one_refused_for_good_stays_visible(trigger):
    calls = []
    answers = [WorkRefused(Reason.UNAVAILABLE, "stopping"), WorkRefused(Reason.UNAVAILABLE, "stopping"),
               WorkRefused(Reason.PERSONA_UNAVAILABLE, "gone")]

    def door(ref, persona, request_id, *args, **kwargs):
        calls.append(request_id)
        raise answers.pop(0)

    scheduler, _ = _scheduler(start_row=door)
    scheduler.arm("job", trigger, RunTask("ws-1", "repo", "RT-N", AGENT, note="q.md"))
    first, second, last = (scheduler.tick(T0 + timedelta(minutes=5 + n)) for n in range(3))
    assert [r["kind"] for r in first] == ["schedule.queued"] and second == []  # still due, said once
    assert len(calls) == 3 and len(set(calls)) == 1  # each try is the same run
    assert last[0]["refused"] == "persona_unavailable"
    assert schedule_store.load_one("job").enabled is (trigger.kind.value != "at")
    assert schedule_store.last_result("job")["detail"] == "persona_unavailable: gone"


def test_tick_fires_nothing_once_the_drain_begins():
    draining = {"on": True}
    scheduler, _ = _scheduler(can_dispatch=lambda: not draining["on"])
    scheduler.arm("now", Trigger.at_utc(T0), PROMPT)
    assert scheduler.tick(T0 + timedelta(minutes=1)) == [] and lent_runs(ORIGIN_KEY) == []
    draining["on"] = False
    assert [r["kind"] for r in scheduler.tick(T0 + timedelta(minutes=1))] == ["schedule.fire"]


def test_overcap_queues_with_waited_s():
    flying = {"n": 1}
    scheduler, clock = _scheduler(max_parallel=1, in_flight=lambda: flying["n"])
    scheduler.arm("a", Trigger.at_utc(T0), PROMPT)
    clock.now = T0 + timedelta(minutes=1)
    [held] = scheduler.tick()
    assert held["kind"] == "schedule.queued" and held["reason"] == "cap_reached"
    clock.now = T0 + timedelta(minutes=2)
    assert scheduler.tick() == []  # still held; the hold is logged once
    flying["n"] = 0
    clock.now = T0 + timedelta(minutes=5)
    [fired] = scheduler.tick()
    assert fired["kind"] == "schedule.fire" and fired["waited_s"] == 240


def test_when_idle_needs_a_minute_of_rest():
    """However often it is looked at meanwhile: other schedules' times and every edit make a look too."""
    idle = {"root": True}
    scheduler, clock = _scheduler(root_idle=lambda root: idle["root"])
    scheduler.arm("after-reply", Trigger.when_idle(ROOT), PROMPT)
    assert scheduler.tick() == [] and scheduler.seconds_to_next_look() == 60
    clock.now += timedelta(seconds=50)
    assert scheduler.tick() == [] and scheduler.seconds_to_next_look() == 10
    idle["root"] = False
    clock.now += timedelta(seconds=10)
    assert scheduler.tick() == []  # busy: the rest starts over
    idle["root"] = True
    clock.now += timedelta(seconds=10)
    assert scheduler.tick() == []
    clock.now -= timedelta(minutes=5)  # the clock is set back
    assert scheduler.tick() == []
    clock.now += timedelta(seconds=59)
    assert scheduler.tick() == []
    clock.now += timedelta(seconds=1)
    assert [r["kind"] for r in scheduler.tick()] == ["schedule.fire"]
    assert schedule_store.load_all() == []


def test_the_ticker_sleeps_to_the_next_due_time_and_a_moved_clock_fires_nothing_twice():
    scheduler, clock = _scheduler()
    assert scheduler.seconds_to_next_look() == 60  # nothing armed
    scheduler.arm("job", Trigger.every(5), PROMPT)
    scheduler.arm("far", Trigger.at_utc(T0 + timedelta(days=1)), PROMPT)
    assert scheduler.seconds_to_next_look() == 60
    clock.now = T0 + timedelta(minutes=4, seconds=40)
    assert scheduler.tick() == [] and scheduler.seconds_to_next_look() == 20
    clock.now = T0 + timedelta(minutes=27)  # slept over five due times, or the clock was set forward
    [fire] = scheduler.tick()
    assert fire["key"] == "job" and schedule_store.load_one("job").missed == 4
    clock.now = T0 + timedelta(minutes=10)  # set back
    assert scheduler.tick() == [] and scheduler.seconds_to_next_look() == 60
    clock.now = T0 + timedelta(minutes=31, seconds=59)
    assert scheduler.tick() == [] and scheduler.seconds_to_next_look() == 1


def test_a_schedule_set_while_the_ticker_sleeps_fires_on_time_and_the_end_wakes_it():
    """MUTATION: arm without waking the ticker and it fires at the minute's look, long after this test gave up."""
    import threading

    from agent_runtime.work_schedules import start_schedule_ticker, wake_schedule_ticker

    fired, slept, stop = threading.Event(), threading.Event(), threading.Event()

    def door(*_args, **_kw):
        fired.set()
        return SimpleNamespace(run_id="root/run")

    serve = ServeTickScheduler(start_row=door, machine=lambda: "machine-a")
    look = serve.seconds_to_next_look
    serve.seconds_to_next_look = lambda: (look(), slept.set())[0]
    thread = start_schedule_ticker(stop_event=stop, scheduler=serve)
    try:
        assert slept.wait(5)
        due = datetime.now(UTC) + timedelta(seconds=1)
        ServeTickScheduler(machine=lambda: "machine-a").arm("soon", Trigger.at_utc(due), TASK)
        assert fired.wait(10)
    finally:
        stop.set()
        wake_schedule_ticker()
        thread.join(5)
    assert not thread.is_alive()


def test_eternia_hears_that_a_job_stopped(monkeypatch):
    """MUTATION: tell it before the list says so and the reader below finds the job still on."""
    import threading

    from types import SimpleNamespace

    from agent_runtime.serve import LIST_SUBSCRIPTIONS, LIST_WATCH_KEY
    from agent_runtime.serve_process.work_engine import start_serve_scheduler
    from agent_runtime.work_schedules import wake_schedule_ticker

    heard, stop, found = threading.Event(), threading.Event(), []

    def emit(frame):
        if frame["params"]["kind"] == "schedules":
            record = schedule_store.load_one("mine")
            found.append((record.enabled, (schedule_store.last_result("mine") or {}).get("verdict")))
            heard.set()
        return True

    assert LIST_SUBSCRIPTIONS.register("open-eternia", emit, LIST_WATCH_KEY)
    serve = ServeTickScheduler()  # this computer, as the serve's own is
    serve.arm("mine", Trigger.every(60), PROMPT)
    schedule_store.save(schedule_store.load_one("mine").evolve(device={"device_id": "gone"}))
    monkeypatch.setattr(type(serve), "_device_is_gone", lambda _self, _device: True)
    session = SimpleNamespace(work_executor=None, drain_state=None, liveness_stop=stop)
    start_serve_scheduler(session)
    try:
        wake_schedule_ticker()
        assert heard.wait(5) and found == [(False, "paused")]
    finally:
        LIST_SUBSCRIPTIONS.unwatch("open-eternia", LIST_WATCH_KEY)
        stop.set()
        wake_schedule_ticker()
        session.scheduler_thread.join(5)


def test_when_idle_gives_up_after_fifteen_minutes():
    scheduler, clock = _scheduler(root_idle=lambda root: False)
    scheduler.arm("after-reply", Trigger.when_idle(ROOT), PROMPT)
    clock.now = T0 + ABANDON_AFTER + timedelta(seconds=1)
    [receipt] = scheduler.tick()
    assert receipt["kind"] == "schedule.abandoned" and receipt["waited_s"] == 901
    assert schedule_store.load_all() == [] and lent_runs(ORIGIN_KEY) == []


def test_only_the_owning_machine_fires():
    scheduler, _ = _scheduler()
    scheduler.arm("a", Trigger.at_utc(T0), PROMPT)
    other, _ = _scheduler(machine=lambda: "machine-b")
    assert other.due(T0) == [] and other.tick(T0) == []
    assert [f.key for f in scheduler.due(T0)] == ["a"]


def test_run_assignment_fire_sends_the_brief_naming_the_schedule():
    brief = Brief(title="nightly", objective="Run the nightly row.")
    action = RunAssignment(Assignment((RowRef("repo", "q.md", "RT-N"),), PROMPT.persona_instance_id, brief, "ws:repo:RT-N:x"))
    def door(ref, persona, request_id, goal_mode, origin, **_):
        return scheduler._turns().start_from(Assignment((ref,), persona, brief, request_id, goal_mode=goal_mode), origin)

    scheduler, _ = _scheduler(start_row=door)
    scheduler.arm("nightly", Trigger.at_utc(T0), action)
    assert schedule_store.load_one("nightly").action == action  # the wire round-trips
    scheduler.tick(T0)
    [run] = lent_runs(ORIGIN_KEY)
    origin = run.origin
    assert origin[ORIGIN_KEY] == "nightly" and origin["work"] == "ws:repo:RT-N:x"


def test_cron_trigger_fires_on_its_expression_in_its_zone():
    pytest.importorskip("croniter")
    scheduler, _ = _scheduler()
    armed = scheduler.arm("nine", Trigger.cron("0 9 * * *", "Europe/London"), PROMPT)
    assert armed.next_fire == datetime(2026, 10, 19, 8, 0, tzinfo=UTC)  # 09:00 BST


def test_a_colon_key_is_a_safe_file_name():
    scheduler, _ = _scheduler()
    scheduler.arm("work:nightly", Trigger.every(5), PROMPT)
    assert [r.key for r in schedule_store.load_all()] == ["work:nightly"]
    assert all(":" not in p.name for p in schedules_dir().iterdir())


def test_run_assignment_fire_without_a_bound_row_door_is_refused_and_advanced():
    """A RunAssignment is the row door's (``engine.fire_row``); with no door bound it never queues an
    orphan run whose settle nobody writes back (RT-SCHEDULE-RUN-ASSIGNMENT-CLAIM)."""

    action = RunAssignment(Assignment((RowRef("repo", "q.md", "RT-N"),), AGENT, Brief(title="n", objective="n"),
                                      "ws:repo:RT-N:y"))
    scheduler, _ = _scheduler()
    scheduler.arm("orphan", Trigger.at_utc(T0), action)
    [fire] = scheduler.tick(T0)
    assert fire["refused"] == Reason.DOOR_UNBOUND.value and lent_runs(ORIGIN_KEY) == []


@pytest.mark.parametrize(("raw", "cap"), [(None, 4), ("1", 1), ("0", 0), ("-2", 4), ("true", 4), ("'3'", 4)])
def test_max_parallel_is_the_root_config_knob_read_each_tick(raw, cap):
    """RT-SCHEDULE-SYNC-AND-KNOB: ``agent_runtime.scheduler.max_parallel`` in the ROOT config, read at call time.
    Killing mutation: ``_cap`` returns ``DEFAULT_MAX_PARALLEL`` without reading the knob → the ``1``/``0`` rows red."""

    from agent_runtime.runtime_config import harness_root_config_path

    path = harness_root_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "" if raw is None else f"agent_runtime:\n  scheduler:\n    max_parallel: {raw}\n"
    path.write_text(body, encoding="utf-8")
    scheduler, _ = _scheduler()
    assert scheduler._cap() == cap
    first = path.stat()
    path.write_text("agent_runtime:\n  scheduler:\n    max_parallel: 2\n", encoding="utf-8")
    # The edit lands a tick later, as a real one does (FH-SCHEDULER-CONFIG-TEST-STABILITY): the knob is
    # read through ``parse_cache``'s (mtime, size) stamp, and a same-size rewrite inside one Windows
    # clock tick (~15.6 ms) keeps the stamp, so the ``1``/``0`` rows read the stale parse at random.
    os.utime(path, ns=(first.st_atime_ns, first.st_mtime_ns + 1_000_000_000))
    assert scheduler._cap() == 2  # call time: the next tick reads the edit


def test_a_scheduled_assignment_names_one_row_with_its_queue_note():
    """Killing mutation: ``_fire_assignment`` drops its shape check → a two-row or note-less assignment reaches the
    row door, red."""

    calls = []
    scheduler, _ = _scheduler(start_row=_row_door(calls))
    brief = Brief(title="n", objective="n")
    for key, rows in (("none", ()), ("two", (RowRef("repo", "q.md", "RT-A"), RowRef("repo", "q.md", "RT-B"))),
                      ("bare", (RowRef("repo", "", "RT-A"),))):
        scheduler.arm(key, Trigger.at_utc(T0), RunAssignment(Assignment(rows, AGENT, brief, f"ws:{key}")))
    fires = scheduler.tick(T0)
    assert [f["refused"] for f in fires] == [Reason.SCHEDULE_INVALID.value] * 3 and calls == []


def test_a_run_task_the_bind_left_without_a_note_is_refused_at_its_fire():
    """Killing mutation: ``_fire_task`` drops its note check → the fire reaches the row door note-less, red."""

    calls = []
    scheduler, _ = _scheduler(start_row=_row_door(calls), bind_task=lambda action: dataclasses.replace(action, note=None))
    scheduler.arm("unbound", Trigger.every(5), RunTask("ws-1", "repo", "RT-N", AGENT))
    [fire] = scheduler.tick(T0 + timedelta(minutes=5))
    assert fire["refused"] == Reason.SCHEDULE_INVALID.value and calls == []


def test_each_fire_of_a_repeating_assignment_runs_under_its_own_request_id():
    """RT-SCHEDULE-REPEAT-REQUEST-ID: a repeating ``RunAssignment`` fires as ``<armed id>:<fire stamp>``, so a
    second fire after a release claims and writes back under its own id; a one-shot keeps the armed id.
    Killing mutation: ``_fire`` hands the fire ``record.action`` (the armed id) → both fires share one id, red."""

    adopted = []
    scheduler, _ = _scheduler(start_row=_row_door(adopted))
    armed = Assignment((RowRef("repo", "q.md", "RT-N"),), AGENT, Brief(title="n", objective="n"), "ws:repo:RT-N:r")
    scheduler.arm("repeat", Trigger.every(5), RunAssignment(armed))
    scheduler.tick(T0 + timedelta(minutes=5))
    scheduler.tick(T0 + timedelta(minutes=10))
    first, second = (call[2] for call in adopted)
    assert first == "ws:repo:RT-N:r:20261018T120500Z" and second == "ws:repo:RT-N:r:20261018T121000Z"
    assert (adopted[0][0],) == armed.rows and schedule_store.load_one("repeat").action.assignment == armed


# ── RT-SCHEDULE-RUN-TASK-REPEATS ──

TASK = RunTask("ws-1", "repo", "RT-N", AGENT, GoalMode.UNTIL_DONE, note="queue.md")


def _row_door(calls, refuse=None):
    """A ``start_row`` stand-in: records ``(ref, persona, request_id, goal_mode, origin, kwargs)``."""

    def start(ref, persona, request_id, goal_mode, origin, **kw):
        calls.append((ref, persona, request_id, goal_mode, dict(origin), kw))
        if refuse is not None:
            raise refuse
        return SimpleNamespace(run_id=f"root/work-{request_id}")
    return start


def test_each_fire_of_a_run_task_asks_the_row_door_under_key_at_fire_stamp():
    """Killing mutation: ``_fire_task`` passes ``repeats=False`` → the ``every`` rows' flag is False, red."""

    calls = []
    scheduler, _ = _scheduler(start_row=_row_door(calls))
    scheduler.arm("nightly", Trigger.every(5), TASK, chat_id="chat-7")
    [first] = scheduler.tick(T0 + timedelta(minutes=5))
    scheduler.tick(T0 + timedelta(minutes=10))
    assert [c[2] for c in calls] == ["nightly:20261018T120500Z", "nightly:20261018T121000Z"]
    assert all((c[0], c[1], c[3]) == (RowRef("repo", "queue.md", "RT-N"), AGENT, GoalMode.UNTIL_DONE)
               and c[5] == {"workspace_id": "ws-1", "repeats": True, "chat_id": "chat-7"} and c[4][ORIGIN_KEY] == "nightly" for c in calls)
    assert first["refused"] is None and first["run_id"] == "root/work-nightly:20261018T120500Z"
    assert schedule_store.load_one("nightly").action == TASK, "the record still carries the action as armed"
    once = []
    scheduler, _ = _scheduler(start_row=_row_door(once))
    scheduler.arm("once", Trigger.at_utc(T0), TASK)
    scheduler.tick(T0)
    assert once[0][5]["repeats"] is False, "a one-shot's run archives its task like any other"


def test_a_run_task_fire_that_finds_the_row_gone_removes_the_schedule():
    """Killing mutation: drop the ``row_gone`` arm of ``_fire`` → the schedule stays and refuses for ever, red."""

    scheduler, _ = _scheduler(start_row=_row_door([], WorkRefused(Reason.ROW_GONE, "repo/RT-N")))
    scheduler.arm("gone", Trigger.every(5), TASK)
    [receipt] = scheduler.tick(T0 + timedelta(minutes=5))
    assert receipt["kind"] == "schedule.abandoned" and receipt["reason"] == "row_gone"
    assert schedule_store.load_one("gone") is None
    busy, _ = _scheduler(start_row=_row_door([], WorkRefused(Reason.ALREADY_TAKEN, "lane-x")))
    busy.arm("busy", Trigger.every(5), TASK)
    [fire] = busy.tick(T0 + timedelta(minutes=5))
    assert fire["kind"] == "schedule.fire" and fire["refused"] == "already_taken"
    assert schedule_store.load_one("busy") is not None, "any other refusal keeps the schedule for its next fire"


def test_arm_with_replace_overwrites_the_record_under_the_key():
    scheduler, clock = _scheduler()
    scheduler.arm("a", Trigger.every(10), PROMPT)
    clock.now = T0 + timedelta(hours=1)
    edited = scheduler.arm("a", Trigger.every(99), TASK, replace=True)
    assert edited.action == TASK and edited.trigger.minutes == 99
    assert edited.next_fire == clock.now + timedelta(minutes=99), "an edit's next fire counts from the edit"
    assert schedule_store.load_one("a").action == TASK


def test_an_edit_leaves_a_paused_schedule_paused():
    """Until its caller says otherwise. MUTATION: in ``arm`` answer ``on = True`` for an edit and it fires, red."""
    scheduler, clock = _scheduler()
    scheduler.arm("p", Trigger.every(5), PROMPT)
    scheduler.set_enabled("p", False)
    assert scheduler.arm("p", Trigger.every(9), PROMPT, replace=True).enabled is False
    assert scheduler.tick(clock.now + timedelta(hours=1)) == [] and schedule_store.load_one("p").trigger.minutes == 9
    assert scheduler.set_enabled("p", False).enabled is False  # Eternia pauses again after an edit

    def armed(**more):
        return schedule_ops.execute("arm", {"key": "p", "trigger": {"kind": "every", "minutes": 7}, "replace": True, "action": {
            "type": "persona_prompt", "persona_instance_id": AGENT, "prompt": "ping"}, **more},
            armed_by="operator", scheduler=scheduler)["schedule"]["enabled"]

    assert (armed(), armed(enabled=True), armed(), armed(enabled=False)) == (False, True, True, False)


def test_the_serve_binds_run_task_to_its_row_door():
    import threading

    from agent_runtime.serve_process.work_engine import start_serve_scheduler

    stop = threading.Event()
    stop.set()
    calls = []
    session = SimpleNamespace(work_executor=None, start_row=_row_door(calls), liveness_stop=stop, drain_state=None,
                              serve_request_home=None)
    scheduler = start_serve_scheduler(session)
    scheduler._machine = lambda: "machine-a"
    scheduler.arm("bound", Trigger.at_utc(T0), TASK)
    [receipt] = scheduler.tick(T0)
    assert receipt["refused"] is None and calls[0][0] == RowRef("repo", "queue.md", "RT-N")


# ── RT-SCHEDULE-PAUSE-END-AND-LAST-RESULT ──


def test_a_paused_schedule_never_fires_and_resume_counts_from_now():
    scheduler, clock = _scheduler()
    scheduler.arm("p", Trigger.every(5), PROMPT)
    assert scheduler.set_enabled("p", False).enabled is False
    clock.now = T0 + timedelta(hours=2)
    assert scheduler.tick(clock.now) == [] and lent_runs(ORIGIN_KEY) == []
    resumed = scheduler.set_enabled("p", True)
    assert resumed.enabled is True and resumed.next_fire == clock.now + timedelta(minutes=5)
    assert scheduler.tick(clock.now) == [], "the two paused hours are not caught up"
    [fire] = scheduler.tick(clock.now + timedelta(minutes=5))
    assert fire["kind"] == "schedule.fire" and len(lent_runs(ORIGIN_KEY)) == 1
    with pytest.raises(WorkRefused) as refused:
        scheduler.set_enabled("nope", False)
    assert refused.value.reason is Reason.SCHEDULE_NOT_FOUND


def test_a_schedule_ends_after_its_number_of_started_fires_and_a_refused_fire_counts_nothing():
    """Killing mutation: ``_fire`` never checks ``_ended`` → the schedule outlives its count, red."""

    calls, refusal = [], [WorkRefused(Reason.ALREADY_TAKEN, "lane-x")]

    def door(ref, persona, request_id, goal_mode, origin, **_):
        calls.append(request_id)
        if refusal:
            raise refusal.pop()
        return SimpleNamespace(run_id=f"root/work-{request_id}")

    scheduler, _ = _scheduler(start_row=door)
    scheduler.arm("twice", Trigger.every(5), TASK, ends=(2, None))
    [refused] = scheduler.tick(T0 + timedelta(minutes=5))
    assert refused["refused"] == "already_taken" and schedule_store.load_one("twice").fires == 0
    assert schedule_store.last_result("twice")["verdict"] == "refused"
    assert "already_taken" in schedule_store.last_result("twice")["detail"]
    [first] = scheduler.tick(T0 + timedelta(minutes=10))
    assert first["refused"] is None and schedule_store.load_one("twice").fires == 1
    fire, ended = scheduler.tick(T0 + timedelta(minutes=15))
    assert fire["kind"] == "schedule.fire" and ended["kind"] == "schedule.ended" and ended["fires"] == 2
    assert schedule_store.load_one("twice") is None and schedule_store.last_result("twice") is None
    assert scheduler.tick(T0 + timedelta(minutes=20)) == [] and len(calls) == 3


def test_a_schedule_ends_on_its_date():
    """The last fire at or before ``until`` runs; the schedule is removed once its next would fall after it."""

    scheduler, _ = _scheduler()
    scheduler.arm("dated", Trigger.every(5), PROMPT, ends=(None, T0 + timedelta(minutes=7)))
    fire, ended = scheduler.tick(T0 + timedelta(minutes=5))
    assert fire["kind"] == "schedule.fire" and ended["kind"] == "schedule.ended"
    assert schedule_store.load_one("dated") is None and len(lent_runs(ORIGIN_KEY)) == 1
    scheduler.arm("late", Trigger.every(5), PROMPT, ends=(None, T0 + timedelta(minutes=2)))
    [ended] = scheduler.tick(T0 + timedelta(minutes=5))
    assert ended["kind"] == "schedule.ended" and len(lent_runs(ORIGIN_KEY)) == 1, "past its date it never fires"


def test_a_fire_while_the_last_run_is_still_going_is_skipped_not_counted():
    """Killing mutation: ``_fire`` ignores ``skip_while_running`` → the fire reads ``refused``, red."""

    live = WorkRefused(Reason.ALREADY_TAKEN, "run nightly@x", data={"live_run": "nightly@x"})
    scheduler, _ = _scheduler(start_row=_row_door([], live))
    scheduler.arm("skip", Trigger.every(5), TASK)
    [receipt] = scheduler.tick(T0 + timedelta(minutes=5))
    record = schedule_store.load_one("skip")
    assert receipt["kind"] == "schedule.skipped" and receipt["run_id"] == "nightly@x"
    assert record.fires == 0 and record.next_fire == T0 + timedelta(minutes=10)
    result = schedule_store.last_result("skip")
    assert result["verdict"] == "skipped" and result["run_id"] == "nightly@x" and result["at"]
    scheduler.arm("noskip", Trigger.every(5), TASK, skip_while_running=False, chat_id="chat-2")
    [fire] = [r for r in scheduler.tick(T0 + timedelta(minutes=5)) if r["key"] == "noskip"]
    assert fire["kind"] == "schedule.fire" and fire["refused"] == "already_taken"
    assert schedule_store.last_result("noskip")["verdict"] == "refused"


def test_an_edit_keeps_the_count_and_a_fresh_arm_starts_clean():
    scheduler, _ = _scheduler(start_row=_row_door([]))
    scheduler.arm("e", Trigger.every(5), TASK)
    scheduler.tick(T0 + timedelta(minutes=5))
    schedule_store.write_result("e", "done", at=T0, detail="ran", run_id="r/1")
    scheduler.arm("e", Trigger.every(9), TASK, replace=True)
    assert schedule_store.load_one("e").fires == 1 and schedule_store.last_result("e")["verdict"] == "done"
    scheduler.disarm("e")
    assert schedule_store.write_result("e", "done", at=T0) is False, "a removed schedule takes no result"
    scheduler.arm("e", Trigger.every(5), TASK)
    assert schedule_store.load_one("e").fires == 0 and schedule_store.last_result("e") is None


def _last_result(scheduler, key):
    [wire] = [s for s in schedule_ops.execute("list", {}, armed_by="operator", scheduler=scheduler)["schedules"]
              if s["key"] == key]
    return wire["last_result"]


def test_a_missed_slot_fires_once_and_its_last_result_counts_the_misses(recorded_owner):  # noqa: F811
    """Killing mutations: ``_fire`` advances from ``record.next_fire`` instead of now → the second tick fires
    another missed slot, red; ``_missed_slots`` answers 0 → ``missed == 19`` red; ``record_wire`` answers
    ``record.missed`` for an older result → the pre-restart result's ``missed == 0`` red."""

    scheduler, clock = _scheduler()
    scheduler.arm("half-hourly", Trigger.every(30), PROMPT)
    clock.now = T0 + timedelta(minutes=30)
    scheduler.tick()
    recorded_owner.take(recorded_owner.sent[0]["session_id"], recorded_owner.sent[0]["home"])
    schedule_store.write_result("half-hourly", "done", at=clock.now)
    assert _last_result(scheduler, "half-hourly")["missed"] == 0
    clock.now = T0 + timedelta(hours=10, minutes=30)  # off since 12:30: twenty slots, 13:00 to 22:30, passed
    booted, _ = _scheduler(clock=clock)
    assert [receipt["kind"] for receipt in booted.tick()] == ["schedule.fire"]
    assert booted.tick() == [] and len(lent_runs(ORIGIN_KEY)) == 2
    assert _last_result(booted, "half-hourly")["missed"] == 0, "the result before the restart missed nothing"
    schedule_store.write_result("half-hourly", "done", at=clock.now + timedelta(minutes=3))
    assert _last_result(booted, "half-hourly")["missed"] == 19, "one fire stood in for twenty slots"


def test_a_paused_stretch_is_never_caught_up_and_counts_no_miss():
    """Killing mutation: ``set_enabled`` keeps the stored ``next_fire`` on resume → the paused hours fire at
    once with ``missed`` 23, red."""

    scheduler, clock = _scheduler()
    scheduler.arm("p", Trigger.every(5), PROMPT)
    scheduler.set_enabled("p", False)
    clock.now = T0 + timedelta(hours=2)
    scheduler.set_enabled("p", True)
    assert scheduler.tick() == [], "the paused hours are not caught up"
    clock.now += timedelta(minutes=5)
    [fire] = scheduler.tick()
    schedule_store.write_result("p", "done", at=clock.now)
    assert fire["kind"] == "schedule.fire" and _last_result(scheduler, "p")["missed"] == 0


def test_eternia_is_told_when_the_next_one_is_due():
    """Eternia starts this service for a due schedule, and reads when from this file while nothing runs here."""
    scheduler, clock = _scheduler()

    def told():
        scheduler.note_next_due()
        return json.loads((schedules_dir().parent / NEXT_DUE_FILE).read_text(encoding="utf-8"))["next_due"]

    assert told() is None
    for key, minutes in (("later", 90), ("soon", 30)):
        schedule_ops.execute("arm", {"key": key, "trigger": {"kind": "every", "minutes": minutes},
                                     "action": {"type": "persona_prompt", "persona_instance_id": "personainst_neko_1",
                                                "prompt": "hi"}}, armed_by="operator", scheduler=scheduler)
    assert told() == (clock.now + timedelta(minutes=30)).isoformat()
    schedule_ops.execute("pause", {"key": "soon"}, armed_by="operator", scheduler=scheduler)
    assert told() == (clock.now + timedelta(minutes=90)).isoformat()


def test_the_serve_boot_path_and_a_clock_schedule_load_no_cron_module(tmp_path):
    """Booting the serve, arming an EVERY and a CRON schedule and firing both load nothing of upstream's
    cron package, whose facade loads its runner, ledger and delivery and which a phone does not ship.
    Killing mutation: ``_clock_next`` reads a CRON spec through ``cron.jobs`` again -> red."""

    import subprocess
    import sys

    probe = """
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import agent_runtime.serve_process.boot
from agent_runtime.work_schedules import schedule_ops
from agent_runtime.work_schedules.serve_scheduler import ServeTickScheduler
from agent_runtime.work_schedules import serve_scheduler
from agent_runtime.work_schedules.job_chat import JobChat
serve_scheduler.chat_to_run_in = lambda _named, **_: JobChat("chat-1", "inst-1", None)
now = [datetime(2027, 1, 4, 12, tzinfo=UTC)]
turns = SimpleNamespace(submit_message=lambda *_a, **_k: SimpleNamespace(run_id="r"))
scheduler = ServeTickScheduler(executor=turns, clock=lambda: now[0], machine=lambda: "machine-a")
action = {"type": "persona_prompt", "persona_instance_id": "inst-1", "prompt": "hi"}
for key, trigger in (("every", {"kind": "every", "minutes": 5}),
                     ("cron", {"kind": "cron", "expr": "*/5 * * * *", "tz": "Europe/London"})):
    schedule_ops.execute("arm", {"key": key, "trigger": trigger, "action": action}, armed_by="operator",
                         scheduler=scheduler)
now[0] += timedelta(minutes=12)
fires = [receipt["kind"] for receipt in scheduler.tick()]
assert fires == ["schedule.fire", "schedule.fire"], fires
print(sorted(m for m in sys.modules if m == "cron" or m.startswith("cron.") or m == "croniter"))
"""
    env = {**os.environ, "HERMES_HOME": str(tmp_path / "home")}
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=env,
                         cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "[]"

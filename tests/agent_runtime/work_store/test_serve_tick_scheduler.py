"""``ServeTickScheduler`` — the serve's scheduler over ``store/schedules/`` (dispatcher plan §2.3, §6 B4).

The schedule files, the send queue and the instance's chat root are this test's isolated home; the
executor's instance store and root lookup are fakes, the clock and the machine are pinned.

Killing mutations (each recorded red in the B4 commit body):
* ``tick`` ignores ``can_dispatch`` → ``test_tick_fires_nothing_once_the_drain_begins`` red;
* ``max_parallel`` ignored → ``test_overcap_queues_with_waited_s`` red;
* ``WHEN_IDLE`` fires on its first idle tick → ``test_when_idle_needs_two_ticks`` red.
"""

from __future__ import annotations

import dataclasses
import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import mission_chat_door
from agent_runtime.install_roots import roots
from agent_runtime.work import schedules_dir
from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.work import schedule_ops, schedule_store
from agent_runtime.work import Assignment, Brief
from agent_runtime.work import RowRef
from agent_runtime.work import PersonaTurnExecutor
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work import GoalMode
from agent_runtime.work import PersonaPrompt, RunAssignment, RunTask, StartBatch, Trigger
from agent_runtime.work import ServeTickScheduler
from agent_runtime.work.boards.work_store.serve_scheduler import ABANDON_AFTER, ORIGIN_KEY

ROOT = "persona_chat_root_sched"
T0 = datetime(2026, 10, 18, 12, 0, tzinfo=UTC)
PROMPT = PersonaPrompt("inst-1", "Morning: read the queue and say what is READY.")


class _Instances:
    def get(self, instance_id):
        if instance_id != "inst-1":
            raise KeyError(instance_id)
        return SimpleNamespace(id="inst-1", persona_id="neko", runtime_root=str(roots.store_root()))


@pytest.fixture(autouse=True)
def no_direct_turns(monkeypatch):
    def refuse(args):
        raise AssertionError("a scheduled fire ran a turn directly instead of queueing it")

    monkeypatch.setattr(mission_chat_door, "run_mission_chat_turn", refuse)


class _Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def _scheduler(**kw):
    clock = kw.pop("clock", _Clock())
    executor = PersonaTurnExecutor(instances=_Instances(), root_of=lambda store, **_: ROOT, wake=lambda: None,
                                   workdir_of=lambda instance: None)
    kw.setdefault("machine", lambda: "machine-a")
    return ServeTickScheduler(executor=executor, clock=clock, **kw), clock


def _scheduled_entries():
    return send_queue.entries_from(ORIGIN_KEY)


def test_nothing_fires_unless_armed():
    scheduler, clock = _scheduler()
    clock.now = T0 + timedelta(days=3)
    assert scheduler.tick() == [] and _scheduled_entries() == []


def test_a_schedule_due_while_no_serve_ran_fires_once_at_the_next_boot():
    """RT-NAMESPACE-STAMP (namespace plan §2.2, G7): a namespace with no serve fires nothing; when its
    serve next boots, a record that missed twenty periods fires exactly ONCE, never once per period."""
    scheduler, clock = _scheduler()
    scheduler.arm("morning", Trigger.every(30), PROMPT)
    clock.now = T0 + timedelta(hours=10)
    booted, _ = _scheduler(clock=clock)  # the next boot: a fresh ticker over the same schedule files
    assert [receipt["kind"] for receipt in booted.tick()] == ["schedule.fire"]
    assert booted.tick() == []
    assert len(_scheduled_entries()) == 1
    assert booted.armed()[0].next_fire > clock.now


def test_every_fires_queues_a_turn_and_advances_next_fire():
    scheduler, clock = _scheduler()
    armed = scheduler.arm("morning", Trigger.every(30), PROMPT)
    assert armed.next_fire == T0 + timedelta(minutes=30) and armed.owner_machine == "machine-a"
    assert json.loads((schedules_dir() / "morning.json").read_text(encoding="utf-8"))["key"] == "morning"
    assert scheduler.tick(T0 + timedelta(minutes=29)) == []
    clock.now = T0 + timedelta(minutes=31)
    [receipt] = scheduler.tick()
    assert receipt["kind"] == "schedule.fire" and receipt["refused"] is None and receipt["waited_s"] == 0
    [entry] = _scheduled_entries()
    assert entry.root_session_id == ROOT and entry.args["message"] == PROMPT.prompt
    assert entry.args[send_queue.ORIGIN_ARG][ORIGIN_KEY] == "morning"
    [record] = schedule_store.load_all()
    assert record.last_fire == clock.now and record.next_fire == clock.now + timedelta(minutes=30)
    # The same fire re-presented (a crash before the advance was written) converges on one entry.
    schedule_store.save(record.evolve(next_fire=T0 + timedelta(minutes=30)))
    scheduler.tick()
    assert len(_scheduled_entries()) == 1


def test_a_busy_root_holds_the_fire_behind_the_running_turn():
    """RT-D3 by construction: a fire is a queued send behind whatever holds the root, never a steer."""

    send_queue.enqueue(ROOT, "operator-1", {send_queue.ORIGIN_ARG: {"owner": "operator"}, "message": "hi"})
    scheduler, _ = _scheduler()
    scheduler.arm("now", Trigger.at_utc(T0), PROMPT)
    [receipt] = scheduler.tick(T0)
    root, _sep, cmid = receipt["run_id"].partition("/")
    assert send_queue.position(root, cmid) == 2
    assert schedule_store.load_all() == []  # AT is one-shot


def test_tick_fires_nothing_once_the_drain_begins():
    draining = {"on": True}
    scheduler, _ = _scheduler(can_dispatch=lambda: not draining["on"])
    scheduler.arm("now", Trigger.at_utc(T0), PROMPT)
    assert scheduler.tick(T0 + timedelta(minutes=1)) == [] and _scheduled_entries() == []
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


def test_zero_max_parallel_is_unlimited():
    scheduler, _ = _scheduler(max_parallel=0, in_flight=lambda: 99)
    scheduler.arm("a", Trigger.at_utc(T0), PROMPT)
    assert [r["kind"] for r in scheduler.tick(T0)] == ["schedule.fire"]


def test_when_idle_needs_two_ticks():
    idle = {"root": True}
    scheduler, clock = _scheduler(root_idle=lambda root: idle["root"])
    scheduler.arm("after-reply", Trigger.when_idle(ROOT), PROMPT)
    assert scheduler.tick() == []  # idle once
    idle["root"] = False
    clock.now += timedelta(minutes=1)
    assert scheduler.tick() == []  # busy resets the count
    idle["root"] = True
    clock.now += timedelta(minutes=1)
    assert scheduler.tick() == []
    clock.now += timedelta(minutes=1)
    assert [r["kind"] for r in scheduler.tick()] == ["schedule.fire"]
    assert schedule_store.load_all() == []


def test_when_idle_gives_up_after_fifteen_minutes():
    scheduler, clock = _scheduler(root_idle=lambda root: False)
    scheduler.arm("after-reply", Trigger.when_idle(ROOT), PROMPT)
    clock.now = T0 + ABANDON_AFTER + timedelta(seconds=1)
    [receipt] = scheduler.tick()
    assert receipt["kind"] == "schedule.abandoned" and receipt["waited_s"] == 901
    assert schedule_store.load_all() == [] and _scheduled_entries() == []


def test_only_the_owning_machine_fires():
    scheduler, _ = _scheduler()
    scheduler.arm("a", Trigger.at_utc(T0), PROMPT)
    other, _ = _scheduler(machine=lambda: "machine-b")
    assert other.due(T0) == [] and other.tick(T0) == []
    assert [f.key for f in scheduler.due(T0)] == ["a"]


def test_arm_joins_an_existing_key():
    scheduler, clock = _scheduler()
    first = scheduler.arm("a", Trigger.every(10), PROMPT)
    clock.now = T0 + timedelta(hours=1)
    assert scheduler.arm("a", Trigger.every(99), PersonaPrompt("inst-1", "other")) == first
    assert scheduler.disarm("a") is True and scheduler.disarm("a") is False


def test_start_batch_refuses_while_the_workspace_automation_is_off():
    scheduler, _ = _scheduler()
    with pytest.raises(WorkRefused) as refused:
        scheduler.arm("batch", Trigger.every(60), StartBatch("ws-1", "BATCH-ABCDEF"))
    assert refused.value.reason is Reason.AUTOMATION_OFF


def test_start_batch_fire_without_a_bound_door_is_refused_and_advanced():
    scheduler, _ = _scheduler(automation=lambda workspace_id: "start")
    scheduler.arm("batch", Trigger.at_utc(T0), StartBatch("ws-1", "BATCH-ABCDEF"))
    [receipt] = scheduler.tick(T0)
    assert receipt["refused"] == "door_unbound" and schedule_store.load_all() == []


def test_run_assignment_fire_queues_the_brief_naming_the_schedule():
    brief = Brief(title="nightly", objective="Run the nightly row.")
    action = RunAssignment(Assignment((RowRef("repo", "q.md", "RT-N"),), "inst-1", brief, "ws:repo:RT-N:x"))
    def door(ref, persona, request_id, goal_mode, origin, **_):
        return scheduler._turns().start_from(Assignment((ref,), persona, brief, request_id, goal_mode=goal_mode), origin)

    scheduler, _ = _scheduler(start_row=door)
    scheduler.arm("nightly", Trigger.at_utc(T0), action)
    assert schedule_store.load_one("nightly").action == action  # the wire round-trips
    scheduler.tick(T0)
    [entry] = _scheduled_entries()
    origin = entry.args[send_queue.ORIGIN_ARG]
    assert origin[ORIGIN_KEY] == "nightly" and origin["work"] == "ws:repo:RT-N:x"


def test_cron_trigger_fires_on_its_expression_in_its_zone():
    pytest.importorskip("croniter")
    scheduler, _ = _scheduler()
    armed = scheduler.arm("nine", Trigger.cron("0 9 * * *", "Europe/London"), PROMPT)
    assert armed.next_fire == datetime(2026, 10, 19, 8, 0, tzinfo=UTC)  # 09:00 BST


def test_a_malformed_key_or_action_is_schedule_invalid():
    scheduler, _ = _scheduler()
    with pytest.raises(WorkRefused) as refused:
        scheduler.arm("no spaces", Trigger.every(5), PROMPT)
    assert refused.value.reason is Reason.SCHEDULE_INVALID
    with pytest.raises(WorkRefused) as refused:
        schedule_store.action_from_wire({"type": "script", "command": "rm -rf /"})
    assert refused.value.reason is Reason.SCHEDULE_INVALID


def test_a_colon_key_is_a_safe_file_name():
    scheduler, _ = _scheduler()
    scheduler.arm("work:nightly", Trigger.every(5), PROMPT)
    assert [r.key for r in schedule_store.load_all()] == ["work:nightly"]
    assert all(":" not in p.name for p in schedules_dir().iterdir())


# ── the serve's StartBatch door (land w5: B4's scheduler bound to B2's dispatcher) ─────────────────

_SETTINGS_START = "---\ntype: batch_settings\nbatch_automation: start\n---\n"


def test_the_serve_hooks_read_the_batch_settings_note(monkeypatch):
    """Mutation: drop ``automation`` from ``serve_hooks.scheduler_hooks`` -> refused ``automation_off`` (red
    recorded 2026-12-20, w1220m-hmrealms2: the scheduler built with no hooks)."""
    from agent_runtime.work import BrainManifestStore, scheduler_hooks

    monkeypatch.setattr(BrainManifestStore, "settings", lambda self, workspace_id: _SETTINGS_START)
    scheduler, _ = _scheduler(**scheduler_hooks())
    armed = scheduler.arm("batch", Trigger.at_utc(T0), StartBatch("ws-1", "BATCH-ABCDEF"))
    assert armed.key == "batch"


def test_the_serve_binds_start_batch_to_its_dispatcher_as_a_scheduled_start(monkeypatch):
    import threading

    from agent_runtime.work import BrainManifestStore
    from agent_runtime.serve_process.queued_turns import start_serve_scheduler

    monkeypatch.setattr(BrainManifestStore, "settings", lambda self, workspace_id: _SETTINGS_START)
    started = []

    class _Dispatcher:
        def tick(self):
            pass

        def start(self, workspace_id, plan_id, *, personas=None, scheduled=False):
            started.append((workspace_id, plan_id, scheduled))
            return SimpleNamespace(wire=lambda: {"id": plan_id, "state": "RUNNING"})

    stop = threading.Event()
    stop.set()
    session = SimpleNamespace(work_executor=None, batch_dispatcher=_Dispatcher(), liveness_stop=stop,
                              drain_state=None, serve_request_home=None)
    scheduler = start_serve_scheduler(session)
    scheduler._machine = lambda: "machine-a"
    scheduler._clock = lambda: T0
    scheduler.arm("batch", Trigger.at_utc(T0), StartBatch("ws-1", "BATCH-ABCDEF"))
    [receipt] = scheduler.tick(T0)
    assert receipt["refused"] is None and receipt["batch"]["id"] == "BATCH-ABCDEF"
    assert started == [("ws-1", "BATCH-ABCDEF", True)]


def test_run_assignment_fire_without_a_bound_row_door_is_refused_and_advanced():
    """A RunAssignment is the row door's (``engine.fire_row``); with no door bound it never queues an
    orphan run whose settle nobody writes back (RT-SCHEDULE-RUN-ASSIGNMENT-CLAIM)."""

    action = RunAssignment(Assignment((RowRef("repo", "q.md", "RT-N"),), "inst-1", Brief(title="n", objective="n"),
                                      "ws:repo:RT-N:y"))
    scheduler, _ = _scheduler()
    scheduler.arm("orphan", Trigger.at_utc(T0), action)
    [fire] = scheduler.tick(T0)
    assert fire["refused"] == Reason.DOOR_UNBOUND.value and _scheduled_entries() == []


def test_the_serve_binds_run_assignment_to_its_row_door():
    import threading

    from agent_runtime.serve_process.queued_turns import start_serve_scheduler

    stop = threading.Event()
    stop.set()
    calls = []
    session = SimpleNamespace(work_executor=None, start_row=_row_door(calls), liveness_stop=stop, drain_state=None,
                              serve_request_home=None)
    scheduler = start_serve_scheduler(session)
    scheduler._machine = lambda: "machine-a"
    action = RunAssignment(Assignment((RowRef("repo", "q.md", "RT-N"),), "inst-1", Brief(title="n", objective="n"),
                                      "ws:repo:RT-N:z"))
    scheduler.arm("adopted", Trigger.at_utc(T0), action)
    [receipt] = scheduler.tick(T0)
    assert receipt["refused"] is None and receipt["run_id"] == "root/work-ws:repo:RT-N:z"
    [(ref, persona, request_id, _goal, origin, _kw)] = calls
    assert (ref, persona, request_id) == (action.assignment.rows[0], "inst-1", "ws:repo:RT-N:z")
    assert origin[ORIGIN_KEY] == "adopted"


@pytest.mark.parametrize(("raw", "cap"), [(None, 4), ("1", 1), ("0", 0), ("-2", 4), ("true", 4), ("'3'", 4)])
def test_max_parallel_is_the_root_config_knob_read_each_tick(raw, cap):
    """RT-SCHEDULE-SYNC-AND-KNOB: ``agent_runtime.scheduler.max_parallel`` in the ROOT config, read at call time.
    Killing mutation: ``_cap`` returns ``DEFAULT_MAX_PARALLEL`` without reading the knob → the ``1``/``0`` rows red."""

    from agent_runtime.store import harness_root_config_path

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
        scheduler.arm(key, Trigger.at_utc(T0), RunAssignment(Assignment(rows, "inst-1", brief, f"ws:{key}")))
    fires = scheduler.tick(T0)
    assert [f["refused"] for f in fires] == [Reason.SCHEDULE_INVALID.value] * 3 and calls == []


def test_a_run_task_the_bind_left_without_a_note_is_refused_at_its_fire():
    """Killing mutation: ``_fire_task`` drops its note check → the fire reaches the row door note-less, red."""

    calls = []
    scheduler, _ = _scheduler(start_row=_row_door(calls), bind_task=lambda action: dataclasses.replace(action, note=None))
    scheduler.arm("unbound", Trigger.every(5), RunTask("ws-1", "repo", "RT-N", "inst-1"))
    [fire] = scheduler.tick(T0 + timedelta(minutes=5))
    assert fire["refused"] == Reason.SCHEDULE_INVALID.value and calls == []


def test_each_fire_of_a_repeating_assignment_runs_under_its_own_request_id():
    """RT-SCHEDULE-REPEAT-REQUEST-ID: a repeating ``RunAssignment`` fires as ``<armed id>:<fire stamp>``, so a
    second fire after a release claims and writes back under its own id; a one-shot keeps the armed id.
    Killing mutation: ``_fire`` hands the fire ``record.action`` (the armed id) → both fires share one id, red."""

    adopted = []
    scheduler, _ = _scheduler(start_row=_row_door(adopted))
    armed = Assignment((RowRef("repo", "q.md", "RT-N"),), "inst-1", Brief(title="n", objective="n"), "ws:repo:RT-N:r")
    scheduler.arm("repeat", Trigger.every(5), RunAssignment(armed))
    scheduler.tick(T0 + timedelta(minutes=5))
    scheduler.tick(T0 + timedelta(minutes=10))
    first, second = (call[2] for call in adopted)
    assert first == "ws:repo:RT-N:r:20261018T120500Z" and second == "ws:repo:RT-N:r:20261018T121000Z"
    assert (adopted[0][0],) == armed.rows and schedule_store.load_one("repeat").action.assignment == armed


# ── RT-SCHEDULE-RUN-TASK-REPEATS ──

TASK = RunTask("ws-1", "repo", "RT-N", "inst-1", GoalMode.UNTIL_DONE, note="queue.md")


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
    scheduler.arm("nightly", Trigger.every(5), TASK)
    [first] = scheduler.tick(T0 + timedelta(minutes=5))
    scheduler.tick(T0 + timedelta(minutes=10))
    assert [c[2] for c in calls] == ["nightly:20261018T120500Z", "nightly:20261018T121000Z"]
    assert all((c[0], c[1], c[3]) == (RowRef("repo", "queue.md", "RT-N"), "inst-1", GoalMode.UNTIL_DONE)
               and c[5] == {"workspace_id": "ws-1", "repeats": True} and c[4][ORIGIN_KEY] == "nightly" for c in calls)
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


def test_a_run_task_fire_without_a_bound_row_door_is_refused():
    scheduler, _ = _scheduler()
    scheduler.arm("unbound", Trigger.every(5), TASK)
    [fire] = scheduler.tick(T0 + timedelta(minutes=5))
    assert fire["refused"] == Reason.DOOR_UNBOUND.value and _scheduled_entries() == []


def test_arm_with_replace_overwrites_the_record_under_the_key():
    scheduler, clock = _scheduler()
    scheduler.arm("a", Trigger.every(10), PROMPT)
    clock.now = T0 + timedelta(hours=1)
    edited = scheduler.arm("a", Trigger.every(99), TASK, replace=True)
    assert edited.action == TASK and edited.trigger.minutes == 99
    assert edited.next_fire == clock.now + timedelta(minutes=99), "an edit's next fire counts from the edit"
    assert schedule_store.load_one("a").action == TASK


def test_the_serve_binds_run_task_to_its_row_door():
    import threading

    from agent_runtime.serve_process.queued_turns import start_serve_scheduler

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
    assert scheduler.tick(clock.now) == [] and _scheduled_entries() == []
    resumed = scheduler.set_enabled("p", True)
    assert resumed.enabled is True and resumed.next_fire == clock.now + timedelta(minutes=5)
    assert scheduler.tick(clock.now) == [], "the two paused hours are not caught up"
    [fire] = scheduler.tick(clock.now + timedelta(minutes=5))
    assert fire["kind"] == "schedule.fire" and len(_scheduled_entries()) == 1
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
    assert schedule_store.load_one("dated") is None and len(_scheduled_entries()) == 1
    scheduler.arm("late", Trigger.every(5), PROMPT, ends=(None, T0 + timedelta(minutes=2)))
    [ended] = scheduler.tick(T0 + timedelta(minutes=5))
    assert ended["kind"] == "schedule.ended" and len(_scheduled_entries()) == 1, "past its date it never fires"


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
    scheduler.arm("noskip", Trigger.every(5), TASK, skip_while_running=False)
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


def test_a_missed_slot_fires_once_and_its_last_result_counts_the_misses():
    """Killing mutations: ``_fire`` advances from ``record.next_fire`` instead of now → the second tick fires
    another missed slot, red; ``_missed_slots`` answers 0 → ``missed == 19`` red; ``record_wire`` answers
    ``record.missed`` for an older result → the pre-restart result's ``missed == 0`` red."""

    scheduler, clock = _scheduler()
    scheduler.arm("half-hourly", Trigger.every(30), PROMPT)
    clock.now = T0 + timedelta(minutes=30)
    scheduler.tick()
    schedule_store.write_result("half-hourly", "done", at=clock.now)
    assert _last_result(scheduler, "half-hourly")["missed"] == 0
    clock.now = T0 + timedelta(hours=10, minutes=30)  # off since 12:30: twenty slots, 13:00 to 22:30, passed
    booted, _ = _scheduler(clock=clock)
    assert [receipt["kind"] for receipt in booted.tick()] == ["schedule.fire"]
    assert booted.tick() == [] and len(_scheduled_entries()) == 2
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
from agent_runtime.work.boards.work_store import schedule_ops
from agent_runtime.work.boards.work_store.serve_scheduler import ServeTickScheduler
now = [datetime(2027, 1, 4, 12, tzinfo=UTC)]
turns = SimpleNamespace(queue_prompt=lambda *_a, **_k: SimpleNamespace(run_id="r"))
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

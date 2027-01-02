"""``ServeTickScheduler`` — the desktop runtime's scheduler, ticked by the serve (dispatcher plan §2.3, §4; B4).

RULED 2026-10-18 (``RT-DISPATCH-B4-SCHEDULER``, owner 2026-12-11: it stands): upstream cron's runner, ledger,
lock, delivery and per-profile config are scrapped for this scheduler, and its schedule maths are our own
``schedule_clock`` (owner 2026-12-11: the same on every platform, no upstream cron loaded). On a
phone a schedule rides the OS scheduler (the Launcher's ``OsReminderScheduler``); this module builds
nothing mobile, and its wire (``schedule_store.ScheduleRecord.wire``) is what a mirror reads.

Manual by default: nothing fires unless an operator armed it (``runtime.schedule.arm``, or the
``schedule_manage`` tool of a persona the operator opted into the ``schedule`` toolset).

* **State is files** (``schedule_store``): every verb and every tick reads ``store/schedules/``; the
  ticker holds nothing of its own.
* **A fire is one lent turn** of the chat the schedule names (``job_chat``) on its session owner, which holds it behind a running reply
  and never steers (RT-D3 by construction); the run's origin names the schedule, which is what the
  ``running_work`` ``scheduled_turn`` lane reads. A ``RunAssignment`` goes through the row door the serve
  binds (``engine.fire_row``: claim, start the row's turn; ``door_unbound`` until it does); the agent marks the
  row itself. An Action is never a script (RT-D1).
* **A ``RunTask``** (``RT-SCHEDULE-RUN-TASK-REPEATS``) names a board task, an agent and a goal mode and
  no brief: each fire goes through the same ``engine.fire_row`` under the request id ``<key>:<fire stamp>``,
  which builds the assignment from the row as it reads THEN; a run of an ``every`` / ``cron`` schedule
  is marked repeating, so the row tool's ``done`` leaves the row open and unclaimed, and a fire that finds the row gone removes the
  schedule (``schedule.abandoned``, ``reason: row_gone``).
* **``arm(..., replace=True)``** overwrites the record under the key (an edit); without it a second arm
  joins the first. An edit keeps the schedule's ``fires`` count, its ``last_result`` and, unless ``enabled`` says
  otherwise, whether it is paused.
* **A missed slot fires once.** A record due while no serve ran (or held past several slots) fires ONCE
  on the next tick and its next fire counts from now; the slots it stood in for are counted (up to
  :data:`MAX_COUNTED_SLOTS`) into the record's ``missed``, which its ``last_result`` carries.
* **Pause / resume** (``RT-SCHEDULE-PAUSE-END-AND-LAST-RESULT``) flip ``enabled``; a paused record never
  fires, and ``resume`` computes ``next_fire`` from now (a paused hour is not caught up).
* **An end.** ``ends_after_fires`` / ``ends_until``: a schedule whose started fires reached the count, or
  whose next fire falls after the time, is removed with a ``schedule.ended`` receipt.
* **``skip_while_running``** (default on for a ``RunTask``): a fire that finds the task's last run still
  live advances ``next_fire``, counts nothing and records a ``skipped`` ``last_result`` (``schedule.skipped``).
  A repeating ``RunTask`` whose row asks the owner a question is skipped the same way until it is answered.
* **``last_result``** (``schedule_store.write_result``): written here for a ``skipped`` or ``refused`` fire. A
  started run's ending is the row and the chat (nothing keeps a record of it, owner ruling 2026-12-20).
* **The cap.** At most ``max_parallel`` scheduled turns in flight — the root config's
  ``agent_runtime.scheduler.max_parallel``, read each tick (default 4, ``0`` unlimited); a due fire
  over the cap stays due, logs ``schedule.queued`` once, and its ``schedule.fire`` carries ``waited_s``
  (RT-D5 by construction).
* **A refused fire is never lost** (coordinator 2026-12-21). One refused for now (:data:`_FOR_NOW`: a drain, a chat
  owner that does not answer) stays due under the same fire id, so the next tick's try is the same run. One refused
  for good is that fire's ``last_result``; a schedule with no fire left after it stays, paused, instead of going.
* **A schedule whose chat is gone** (deleted, archived, its agent copy removed) is paused at the next look and says why;
  whoever takes a chat or a copy away rings for that look. A chat that moved to another copy takes its schedules along.
* **WHEN_IDLE** is the Launcher's ``AfterReplyScheduler`` rule: every look for ``settle_seconds`` found the root idle
  (its chat's owner runs no turn of it), else it gives up after 15 minutes (``schedule.abandoned``).
* **When it looks** (:func:`start_schedule_ticker`): at the next due time, at once when this process changed a
  schedule, and every :data:`LOOK_SECONDS` besides. That look finds what nothing announces: a schedule an agent armed
  from the chats' process, a computer that slept or whose clock was set, a chat gone idle, a held fire's next try.
* **Two processes write** (``schedule_store``). No lock is held while a fire runs, which may take as long as claiming
  its row; its outcome goes onto the record as it reads then, so a pause, an edit or a removal made meanwhile stays.
* **Never during a drain** (``can_dispatch``), and only the owning machine fires a record.

Receipts: ``schedule.arm | disarm | move | fire | queued | abandoned | pause | resume | ended | skipped``.

Pinned by ``tests/agent_runtime/work_store/test_serve_tick_scheduler.py``, ``test_schedule_tool.py`` and
``test_engine.py`` (the scheduled-run rows).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from agent_runtime.turn_requests import SCHEDULE_ORIGIN_KEY
from agent_runtime.install_roots import store_root
from agent_runtime.observability import receipts
from agent_runtime.vocabulary import write_json_atomic
from agent_runtime.store import RING_SCHEDULES, owner_runs_chat, ring, schedules_lock, wake_on
from agent_runtime.work import GoalMode, Reason, RowRef, WorkRefused, this_machine
from agent_runtime.work_schedules import schedule_clock, schedule_store
from agent_runtime.work_schedules.job_chat import JobChat, chat_to_run_in, is_job_of
from agent_runtime.work_schedules.monitor_look import monitor_look
from agent_runtime.work_schedules.schedule_store import ScheduleRecord
from agent_runtime.work_schedules.scheduler import (
    KEY, Action, Armed, Fire, PersonaPrompt, RunAssignment, RunTask, Trigger, TriggerKind,
)
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"
__all__ = ["ABANDON_AFTER", "DEFAULT_MAX_PARALLEL", "LOOK_SECONDS", "MAX_COUNTED_SLOTS", "NEXT_DUE_FILE", "ORIGIN_KEY",
           "ServeTickScheduler", "fire_request_id", "start_schedule_ticker", "wake_schedule_ticker"]

logger = logging.getLogger(__name__)

#: In the store's root, ``{"next_due": ISO time | null}``: when Eternia has to start this service by itself.
NEXT_DUE_FILE = "schedules_next_due.json"
#: The longest the ticker sleeps.
LOOK_SECONDS = 60.0
DEFAULT_MAX_PARALLEL = 4
ABANDON_AFTER = timedelta(minutes=15)
#: Counting a catch-up walks the schedule slot by slot; a once-a-minute schedule off for a month stops here.
MAX_COUNTED_SLOTS = 1000
#: Why the scheduler paused a schedule by itself, as its ``last_result`` says it.
DEVICE_REMOVED = "the device that set it was removed"
#: The send-queue origin key a scheduled fire carries (the ``scheduled_turn`` lane reads it).
ORIGIN_KEY = SCHEDULE_ORIGIN_KEY
#: Set when a verb of this process changed a schedule, and at the serve's end: the ticker looks at once.
_woken = threading.Event()
#: What only an edit, or the resume of a ``WHEN_IDLE`` schedule, changes.
_ARMED_AS = ("armed_at", "trigger", "action", "ends_after_fires", "ends_until", "skip_while_running", "title")
_ONE_SHOT = frozenset({TriggerKind.AT, TriggerKind.WHEN_IDLE})
#: Refusals that pass by themselves: the fire waits for the next tick.
_FOR_NOW = frozenset({Reason.DRAIN_BEGUN, Reason.UNAVAILABLE, Reason.UNKNOWN, Reason.INDEX_LOCKED, Reason.PUSH_CONTENDED})
#: ``last_result.detail`` of a skipped fire, by why it was skipped.
_SKIP_RUNNING = "the task's last run was still going"
_SKIP_WAITS = "the task is waiting on your answer"
_SKIP_QUEUED = "its last run still waits for its chat"
#: The kinds whose schedule fires again: a ``RunTask`` run of one leaves its task open when it ends DONE.
_REPEATING = frozenset({TriggerKind.EVERY, TriggerKind.CRON})


def _clock_next(trigger: Trigger, after: datetime) -> datetime:
    """The first slot of an EVERY / CRON trigger strictly after ``after``, in the trigger's zone."""

    if trigger.kind is TriggerKind.EVERY:
        return schedule_clock.every_next(trigger.minutes, after)
    try:
        return schedule_clock.parse_cron(trigger.expr).next_after(after, trigger.tz)
    except ValueError as exc:
        raise WorkRefused(Reason.SCHEDULE_INVALID, f"cron {trigger.expr!r}: {exc}") from exc


def _missed_slots(record: ScheduleRecord, now: datetime) -> int:
    """How many slots after the due one also passed by ``now``: the fire about to run stands in for them all."""

    if record.trigger.kind not in _REPEATING or record.next_fire is None:
        return 0
    missed, cursor = 0, record.next_fire
    while missed < MAX_COUNTED_SLOTS:
        cursor = _clock_next(record.trigger, cursor)
        if cursor > now:
            break
        missed += 1
    return missed


#: Trigger kind -> its next fire after ``now`` (None: it never fires on the clock).
_NEXT_FIRE: dict[TriggerKind, Callable[[Trigger, datetime], datetime | None]] = {
    TriggerKind.MANUAL: lambda _t, _now: None,
    TriggerKind.AT: lambda t, _now: t.at.astimezone(UTC),
    TriggerKind.EVERY: _clock_next,
    TriggerKind.CRON: _clock_next,
    TriggerKind.WHEN_IDLE: lambda _t, _now: None,
}


def _root_idle(root: str) -> bool:
    """The chat's owner runs no turn of it and holds none back; an owner that does not answer reads busy."""

    return not owner_runs_chat(root)


def _in_flight() -> int:
    from agent_runtime.turn_requests import lent_runs

    return len(lent_runs(ORIGIN_KEY))


def _waiting_run(key: str, fire_id: str) -> str | None:
    """The run of an earlier fire of ``key`` that its chat has not started yet."""
    from agent_runtime.turn_requests import scheduled_sends

    return next((f"{run.root_session_id}/{run.message_id}" for run in scheduled_sends()
                 if run.key == key and run.queued and run.origin.get("fire") != fire_id), None)


def _goes_on(action: Action) -> bool:
    """Whether its run sets the chat a goal and works on until that is done."""

    goal = action.assignment.goal_mode if isinstance(action, RunAssignment) else getattr(action, "goal_mode", GoalMode.NONE)
    return GoalMode(goal) is GoalMode.UNTIL_DONE


def _refuse_a_second_goal(key: str, action: Action, chat_id: str) -> None:
    """A chat holds one goal. Asked under the schedules' lock."""

    # MUTATION: drop this and test_one_chat_takes_one_until_done_job reddens.
    other = next((record for record in schedule_store.load_all() if record.key != key and record.chat_id == chat_id
                  and _goes_on(record.action)), None) if _goes_on(action) else None
    if other is not None:
        raise WorkRefused(Reason.SCHEDULE_INVALID, f"{other.title or other.key} already works in that chat until it is done; "
                                                   "choose another chat")


def _stamp(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def fire_request_id(base: str, when: datetime) -> str:
    """The request id ONE fire runs under: ``<base>:<fire stamp>`` (``RT-SCHEDULE-TASK-RUN-NEVER-STARTS``).

    ``base`` is the schedule's key (a ``RunTask``) or the armed request id (a repeating ``RunAssignment``).
    The fire claims the row and queues its turn under ids derived from this one, and the board
    writer refuses an id outside ``writer.REQUEST_ID`` — so the separator is one of that pattern's own
    characters. It was ``@`` until 2026-11-12, which the writer refuses: every fire of a scheduled task
    ended ``invalid_request`` and no run started. Pinned against the real writer by
    ``tests/agent_runtime/work_store/test_scheduled_task_real_board.py``.
    """

    # MUTATION: join with "@" and test_scheduled_task_real_board reddens (the real writer refuses the claim).
    return f"{base}:{_stamp(when)}"


def _per_fire(record: ScheduleRecord) -> Action:
    """The action one fire runs. A repeating ``RunAssignment`` fires under ``<armed request id>:<fire stamp>``,
    so each fire's claim, queued cmid and write-back replay by that fire's own id and a second fire after
    a release never converges on the first fire's replayed ops; a re-fire of the SAME due time (a crash
    before ``next_fire`` advanced) keeps the same stamp and so joins its own replay. A one-shot fires once
    under the armed id."""

    action = record.action
    if not isinstance(action, RunAssignment) or record.trigger.kind in _ONE_SHOT:
        return action
    request_id = fire_request_id(action.assignment.request_id, record.next_fire or record.armed_at)
    return RunAssignment(replace(action.assignment, request_id=request_id))


def _agent_of(action: Action) -> str:
    return (action.assignment if isinstance(action, RunAssignment) else action).persona_instance_id


def _as_armed(record: ScheduleRecord) -> list[Any]:
    """What only an edit changes: a move to another chat, which may change its agent, is none."""

    return [getattr(record.evolve(action=_held_by(record.action, "")), name) for name in _ARMED_AS]


def _gone_chat(record: ScheduleRecord) -> str | None:
    """Why the schedule can run in no chat until somebody chooses one; None when it can, or when it is not known."""

    try:
        chat_to_run_in(record.chat_id, was_with=_agent_of(record.action))
    except WorkRefused as refused:
        return refused.detail if refused.reason is Reason.NEEDS_CHAT else None
    return None


def _held_by(action: Action, instance_id: str) -> Action:
    """``action`` with the copy that holds the schedule's chat as its agent."""

    if isinstance(action, RunAssignment):
        return RunAssignment(replace(action.assignment, persona_instance_id=instance_id))
    return replace(action, persona_instance_id=instance_id)


class ServeTickScheduler:
    """The ``Scheduler`` contract over ``store/schedules/``, fired by :meth:`tick`."""

    def __init__(
        self,
        *,
        executor: Any = None,
        start_row: Callable[..., Any] | None = None,
        can_dispatch: Callable[[], bool] = lambda: True,
        root_idle: Callable[[str], bool] = _root_idle,
        in_flight: Callable[[], int] = _in_flight,
        bind_task: Callable[[RunTask], RunTask] | None = None,
        machine: Callable[[], str] = this_machine,
        max_parallel: int | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._executor = executor
        self._start_row = start_row
        self._can_dispatch = can_dispatch
        self._root_idle = root_idle
        self._in_flight = in_flight
        # A task's board pin comes from the wiring (``boards.serve_hooks.scheduler_hooks``): read off the board
        # sync, which this store does not import. Handed none, a task with no note is refused.
        self._bind_task = bind_task
        self._machine = machine
        self._max_parallel = None if max_parallel is None else max(0, int(max_parallel))
        self._clock = clock
        #: The paired device this view acts for, when one asks (``schedule_ops.execute``).
        self.device: Mapping[str, str] | None = None
        #: The account that asks, whose schedules alone this view tells of and changes; None: every one.
        self.account: str | None = None
        #: The ``armed_by`` whose schedules alone this view changes, when an agent asks; None: every one.
        self.only_of: str | None = None
        self._ticking = threading.Lock()
        self._fires: dict[type, Callable[[ScheduleRecord, JobChat, Any, str, dict[str, Any]], dict[str, Any]]] = {
            PersonaPrompt: self._fire_prompt, RunAssignment: self._fire_assignment,
            RunTask: self._fire_task,
        }

    # ── the contract ─────────────────────────────────────────────────────

    def arm(self, key: str, trigger: Trigger, action: Action, *, armed_by: str = "operator",
            replace: bool = False, ends: tuple[int | None, datetime | None] = (None, None),
            skip_while_running: bool | None = None, enabled: bool | None = None, chat_id: str | None = None,
            title: str | None = None) -> Armed:
        """Idempotent by key: a second arm JOINS the first and returns it unchanged — unless ``replace``,
        which overwrites the record under the key (an edit: new trigger, new action, ``next_fire`` from now).
        ``enabled`` False arms it paused, True turns a paused one on; None leaves an edited one as it was, as it does
        for ``chat_id`` and ``title``. A new one names its chat, whose agent runs it."""

        if not KEY.match(str(key or "")):
            raise WorkRefused(Reason.SCHEDULE_INVALID, f"schedule key {key!r}")
        if isinstance(action, RunTask) and action.note is None and (replace or schedule_store.load_one(key) is None):
            if self._bind_task is None:
                raise WorkRefused(Reason.SLOT_UNBOUND, f"no board sync pins {action.slot}/{action.task_id} here")
            action = self._bind_task(action)
        with schedules_lock():
            existing = schedule_store.load_one(key)
            replaced = existing is not None and replace
            # MUTATION: drop ``or replaced`` and test_serve_tick_scheduler's "replace overwrites" reddens.
            if existing is None or replaced:
                self._refuse_anothers(existing)
                chat = chat_to_run_in(chat_id or (existing.chat_id if existing else None))
                _refuse_a_second_goal(key, action, chat.chat_id)
                now = self._clock()
                if not replaced:
                    schedule_store.remove(key)  # a result file a removed schedule's late settle left behind
                # MUTATION: leave ``existing.enabled`` out and test_an_edit_leaves_a_paused_schedule_paused reddens.
                on = enabled if enabled is not None else not replaced or existing.enabled
                if replaced and on and not existing.enabled:
                    self._clear_own_pause(key)
                skip = isinstance(action, RunTask) and skip_while_running is not False
                existing = ScheduleRecord(key, trigger, _held_by(action, chat.instance_id), _NEXT_FIRE[trigger.kind](trigger, now), now,
                                          owner_machine=self._machine(), armed_by=armed_by,
                                          ends_after_fires=ends[0], ends_until=ends[1], skip_while_running=skip,
                                          fires=existing.fires if replaced else 0, device=self.device, enabled=on,
                                          chat_id=chat.chat_id,
                                          title=title if title is not None else existing.title if replaced else "",
                                          account=self.account or (existing.account if replaced else None) or chat.account)
                schedule_store.save(existing)
                joined = False
            else:
                # MUTATION: drop this and test_a_job_is_its_persons' arm answers what the other person's job says.
                self._refuse_another_accounts(existing)
                joined = True
        wake_schedule_ticker()
        receipts.emit("schedule.arm", key=key, trigger=existing.trigger.kind.value, next_fire=existing.next_fire,
                      action=type(existing.action).__name__, joined=joined, replaced=replaced,
                      armed_by=existing.armed_by)
        return existing.armed()

    def disarm(self, key: str) -> bool:
        with schedules_lock():
            self._refuse_anothers(schedule_store.load_one(key))
            gone = schedule_store.remove(key)
        wake_schedule_ticker()
        receipts.emit("schedule.disarm", key=key, disarmed=gone)
        return gone

    def set_enabled(self, key: str, enabled: bool) -> ScheduleRecord:
        """Pause (``enabled=False``) or resume the schedule under ``key``; ``schedule_not_found`` for none.

        A resume counts from NOW: ``next_fire`` is recomputed (a paused stretch is never caught up), and a
        ``WHEN_IDLE`` schedule's 15-minute give-up starts over. Idempotent: the same state is returned as is.
        """

        with schedules_lock():
            record = schedule_store.load_one(key)
            if record is None:
                raise WorkRefused(Reason.SCHEDULE_NOT_FOUND, key)
            self._refuse_anothers(record)
            if record.enabled != enabled:
                # MUTATION: skip this and test_a_deleted_or_archived_chats_job_pauses_and_says_why resumes it for nothing.
                if enabled:
                    chat_to_run_in(record.chat_id)
                changes: dict[str, Any] = {"enabled": enabled, "held_since": None, "idle_since": None}
                if enabled:
                    now = self._clock()
                    changes["device"] = self.device
                    self._clear_own_pause(key)
                    # MUTATION: keep the stored next_fire and test_serve_tick_scheduler's "resume counts
                    # from now" reddens (the paused fires all run at once).
                    changes["next_fire"] = _NEXT_FIRE[record.trigger.kind](record.trigger, now)
                    if record.trigger.kind is TriggerKind.WHEN_IDLE:
                        changes["armed_at"] = now
                record = record.evolve(**changes)
                schedule_store.save(record)
        wake_schedule_ticker()
        receipts.emit("schedule.resume" if enabled else "schedule.pause", key=key, next_fire=record.next_fire)
        return record

    def move(self, key: str, chat_id: str | None, *, enabled: bool | None = None) -> ScheduleRecord:
        """The schedule under ``key`` runs in ``chat_id`` from now on, with the agent that holds it. A paused one stays
        paused unless ``enabled`` is True; its times stay."""

        with schedules_lock():
            record = schedule_store.load_one(key)
            if record is None:
                raise WorkRefused(Reason.SCHEDULE_NOT_FOUND, key)
            self._refuse_anothers(record)
            chat = chat_to_run_in(chat_id)
            _refuse_a_second_goal(key, record.action, chat.chat_id)
            record = record.evolve(chat_id=chat.chat_id, action=_held_by(record.action, chat.instance_id))
            schedule_store.save(record)
        wake_schedule_ticker()
        receipts.emit("schedule.move", key=key, chat_id=record.chat_id)
        return self.set_enabled(key, True) if enabled and not record.enabled else record

    def _refuse_anothers(self, record: ScheduleRecord | None) -> None:
        """Asked under the lock the change is written in."""

        self._refuse_another_accounts(record)
        # MUTATION: drop this and test_an_agent_changes_the_schedules_it_armed_and_lists_the_others reddens.
        if record is not None and self.only_of is not None and record.armed_by != self.only_of:
            raise WorkRefused(Reason.DENIED, "you did not arm this schedule; the person can change it")

    def is_asked_by_its_own(self, record: ScheduleRecord) -> bool:
        return self.account is None or is_job_of(
            self.account, record.account, record.chat_id, _agent_of(record.action))

    def _refuse_another_accounts(self, record: ScheduleRecord | None) -> None:
        if record is not None and not self.is_asked_by_its_own(record):
            raise WorkRefused(Reason.OTHER_ACCOUNT, "This job is another account's on this computer.")

    @staticmethod
    def _clear_own_pause(key: str) -> None:
        """A schedule that runs again no longer says why the scheduler paused it."""

        if (schedule_store.last_result(key) or {}).get("verdict") == schedule_store.PAUSED:
            schedule_store.clear_result(key)

    def armed(self) -> list[Armed]:
        return [record.armed() for record in schedule_store.load_all()]

    def records(self) -> list[ScheduleRecord]:
        return schedule_store.load_all()

    def due(self, now: datetime) -> list[Fire]:
        """Pure: the clock triggers of this machine due at ``now`` (WHEN_IDLE is decided by the tick's probe)."""

        mine = self._mine()
        return [Fire(r.key, r.action, r.next_fire) for r in schedule_store.load_all()
                if r.enabled and r.owner_machine == mine and r.next_fire is not None and r.next_fire <= now]

    def tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Fire what is due, advance ``next_fire``, persist; one receipt per fire, hold or give-up."""

        now = now or self._clock()
        if not self._can_dispatch():
            return []
        with self._ticking:
            mine = self._mine()
            out: list[dict[str, Any]] = []
            due: list[ScheduleRecord] = []
            for record in schedule_store.load_all():
                if not record.enabled or record.owner_machine != mine:
                    continue
                # MUTATION: skip this and test_a_removed_devices_schedule_pauses fires on.
                if record.device and self._device_is_gone(record.device):
                    out += self._pause_itself(record, now, DEVICE_REMOVED, "device_removed")
                # MUTATION: skip this and test_a_deleted_or_archived_chats_job_pauses_and_says_why waits for its hour.
                elif (gone := _gone_chat(record)) is not None:
                    out += self._pause_itself(record, now, gone, Reason.NEEDS_CHAT.value)
                elif self._ended(record, record.next_fire, now):
                    if schedule_store.change(record, None):
                        out.append(self._say_ended(record))
                elif record.trigger.kind is TriggerKind.WHEN_IDLE:
                    if (rested := self._idle_step(record, now, out)) is not None:
                        due.append(rested)
                elif record.next_fire is not None and record.next_fire <= now:
                    due.append(record)
            flying, cap = self._in_flight(), self._cap()
            for record in sorted(due, key=lambda r: (r.next_fire or now, r.key)):
                if cap and flying >= cap:
                    out += self._hold(record, now, Reason.CAP_REACHED, max_parallel=cap)
                    continue
                # MUTATION: skip this and test_a_schedule_paused_while_another_fires_does_not_fire starts it.
                if schedule_store.unchanged(record):
                    out += self._fire(record, now)
                    flying += 1
            return out

    def seconds_to_next_look(self) -> float:
        """Until the earliest time a schedule of this machine is due, at most :data:`LOOK_SECONDS`. One that is due
        already was held or refused for now: it waits for that look."""

        now, mine = self._clock(), self._mine()
        ahead = [(due - now).total_seconds() for record in schedule_store.load_all()
                 if record.enabled and record.owner_machine == mine and (due := self._due_at(record)) and due > now]
        return min([LOOK_SECONDS, *ahead])

    def note_next_due(self) -> None:
        """Keep :data:`NEXT_DUE_FILE` true: when the soonest schedule of this machine is due, for Eternia, which starts
        this service for it and cannot ask while it does not run. Written only when it moved."""

        mine = self._mine()
        due = [self._due_at(record) or record.armed_at for record in schedule_store.load_all()
               if record.enabled and record.owner_machine == mine
               and (record.next_fire or record.trigger.kind is TriggerKind.WHEN_IDLE)]
        now = {"next_due": min(due).astimezone(UTC).isoformat() if due else None}
        path = store_root() / NEXT_DUE_FILE
        try:
            if json.loads(path.read_text(encoding="utf-8")) == now:
                return
        except (OSError, ValueError):
            pass
        # MUTATION: leave it unwritten and test_eternia_is_told_when_the_next_one_is_due reddens.
        write_json_atomic(path, now)

    @staticmethod
    def _due_at(record: ScheduleRecord) -> datetime | None:
        if record.idle_since is not None:
            return record.idle_since + timedelta(seconds=record.trigger.settle_seconds)
        return record.next_fire

    # ── the tick's steps ─────────────────────────────────────────────────

    def _cap(self) -> int:
        """The constructor's ``max_parallel`` when given, else the root-config knob, read now."""

        if self._max_parallel is not None:
            return self._max_parallel
        from agent_runtime.runtime_config import scheduler_max_parallel

        return scheduler_max_parallel(DEFAULT_MAX_PARALLEL)

    def _mine(self) -> str:
        try:
            return self._machine()
        except WorkRefused:
            return "\0unidentified"

    def _idle_step(self, record: ScheduleRecord, now: datetime, out: list[dict[str, Any]]) -> ScheduleRecord | None:
        """The record when it is to fire now."""

        if record.held_since is not None:
            return record  # it was due at an earlier look and held: fire it, do not wait for the chat again
        if now - record.armed_at > ABANDON_AFTER:
            if schedule_store.change(record, None):
                out.append(receipts.emit("schedule.abandoned", key=record.key, trigger=record.trigger.kind.value,
                                         root=record.trigger.root, action=type(record.action).__name__,
                                         waited_s=int((now - record.armed_at).total_seconds())))
            return None
        since = None
        if self._root_idle(record.trigger.root):
            # A clock set back leaves a time ahead of now: the rest starts over.
            since = record.idle_since if record.idle_since is not None and record.idle_since <= now else now
        if since != record.idle_since:
            waiting = record.evolve(idle_since=since)
            if not schedule_store.change(record, waiting):
                return None
            record = waiting
        return record if since is not None and now >= self._due_at(record) else None

    @staticmethod
    def _hold(record: ScheduleRecord, now: datetime, reason: Reason, **why: Any) -> list[dict[str, Any]]:
        if record.held_since is not None or not schedule_store.change(record, record.evolve(held_since=now)):
            return []
        return [receipts.emit("schedule.queued", key=record.key, trigger=record.trigger.kind.value,
                              next_fire=record.next_fire, action=type(record.action).__name__,
                              reason=reason.value, **why)]

    @staticmethod
    def _ended(record: ScheduleRecord, next_fire: datetime | None, now: datetime) -> bool:
        """The schedule has run its course: its count is reached, or what it would fire next is past its date."""

        if record.ends_after_fires is not None and record.fires >= record.ends_after_fires:
            return True
        return record.ends_until is not None and (next_fire or now) > record.ends_until

    @staticmethod
    def _device_is_gone(device: Mapping[str, str]) -> bool:
        from agent_runtime.devices import noted_device_is_gone, peer_store_root

        return noted_device_is_gone(peer_store_root(), device)

    @staticmethod
    def _pause_itself(record: ScheduleRecord, now: datetime, why: str, reason: str) -> list[dict[str, Any]]:
        """``why`` is what its ``last_result`` tells the person."""

        if not schedule_store.change(record, record.evolve(enabled=False, held_since=None, idle_since=None)):
            return []
        schedule_store.write_result(record.key, schedule_store.PAUSED, at=now, detail=why)
        return [receipts.emit("schedule.pause", key=record.key, next_fire=record.next_fire, reason=reason)]

    @staticmethod
    def _say_ended(record: ScheduleRecord) -> dict[str, Any]:
        return receipts.emit("schedule.ended", key=record.key, trigger=record.trigger.kind.value,
                             action=type(record.action).__name__, fires=record.fires,
                             after_fires=record.ends_after_fires, until=record.ends_until)

    @staticmethod
    def _write_fired(record: ScheduleRecord, after: ScheduleRecord, *, over: bool = False) -> bool:
        """Put the fire of ``record`` on the schedule as it reads now: ``after``, or removed when it is ``over``;
        whether it was removed."""

        with schedules_lock():
            stored = schedule_store.load_one(record.key)
            if stored is None:
                return False
            if _as_armed(stored) != _as_armed(record):
                # Edited: it goes on by its new words and times, and this fire still counts.
                schedule_store.save(stored.evolve(last_fire=after.last_fire, missed=after.missed,
                                                  fires=stored.fires + after.fires - record.fires))
                return False
            if over:
                return schedule_store.remove(record.key)
            # MUTATION: leave the move out and test_a_job_moved_while_it_fires_stays_moved reddens.
            moved = {} if stored.chat_id == record.chat_id else {"chat_id": stored.chat_id, "action": stored.action}
            # MUTATION: save ``after`` as it is and test_a_schedule_paused_while_it_fires_stays_paused reddens.
            schedule_store.save(after.evolve(enabled=after.enabled and stored.enabled, device=stored.device, **moved))
            return False

    def _fire(self, record: ScheduleRecord, now: datetime) -> list[dict[str, Any]]:
        fire_id = f"{record.key}:{_stamp(record.next_fire or record.armed_at)}"
        origin = {ORIGIN_KEY: record.key, "fire": fire_id, "fired_at": now.isoformat(timespec="seconds")}
        waited = int((now - record.held_since).total_seconds()) if record.held_since else 0
        running = record
        try:
            # MUTATION: run it with the action as armed and test_a_moved_chats_job_runs_with_the_copy_that_has_it_now reddens.
            chat = chat_to_run_in(record.chat_id, was_with=_agent_of(record.action))
            # MUTATION: skip this and test_a_job_has_at_most_one_run_waiting fills the chat's queue.
            if (waiting := _waiting_run(record.key, fire_id)) is not None:
                raise WorkRefused(Reason.ALREADY_TAKEN, _SKIP_QUEUED, data={"waiting_run": waiting})
            running = record.evolve(action=_held_by(record.action, chat.instance_id))
            result, refused = self._fires[type(record.action)](running, chat, _per_fire(running), fire_id, origin), None
        except WorkRefused as refusal:
            result, refused = {}, refusal
        if refused is not None and refused.reason is Reason.NEEDS_CHAT:
            return self._pause_itself(record, now, refused.detail, Reason.NEEDS_CHAT.value)
        # MUTATION: drop this and test_serve_tick_scheduler's fire refused for now is lost.
        if refused is not None and refused.reason in _FOR_NOW:
            if record.held_since is None:
                schedule_store.write_result(record.key, "refused", at=now, detail=f"{refused.reason.value}: {refused.detail}")
            return self._hold(record, now, refused.reason, detail=refused.detail)
        if refused is not None and refused.reason is Reason.ROW_GONE and isinstance(record.action, RunTask):
            # The task was closed or deleted: nothing is left to run, on this fire or any later one.
            if not self._write_fired(record, record, over=True):
                return []
            return [receipts.emit("schedule.abandoned", key=record.key, trigger=record.trigger.kind.value,
                                  action=type(record.action).__name__, fire=fire_id,
                                  reason=refused.reason.value, detail=refused.detail)]
        # A missed slot fires once: the next fire counts from now, never from the slots this fire stood in for.
        # MUTATION: advance from ``record.next_fire`` instead of ``now`` and test_serve_tick_scheduler's
        # "a missed slot fires once" reddens (each tick fires one more of the missed slots).
        nxt = None if record.trigger.kind in _ONE_SHOT else _NEXT_FIRE[record.trigger.kind](record.trigger, now)
        told = refused.data if refused is not None else {}
        # A repeating task whose last run asked the owner a question is skipped until it is answered,
        # whatever ``skip_while_running`` says (``engine.fire_row`` refuses it ``waits_on_owner``).
        skipped = ((_SKIP_WAITS, "waits_on_owner", None) if told.get("waits_on_owner")
                   else (_SKIP_QUEUED, "still_waiting", told["waiting_run"]) if told.get("waiting_run")
                   else (_SKIP_RUNNING, "still_running", str(told["live_run"]))
                   if told.get("live_run") and record.skip_while_running else None)
        # MUTATION: count every fire (``fires + 1`` unconditionally) and test_serve_tick_scheduler's "a refused
        # fire counts nothing" reddens.
        after = running.evolve(next_fire=nxt, last_fire=now, held_since=None, idle_since=None,
                              fires=record.fires + (1 if refused is None else 0), missed=_missed_slots(record, now))
        if skipped:
            schedule_store.write_result(record.key, "skipped", at=now, run_id=skipped[2], detail=skipped[0])
        elif refused is not None:
            schedule_store.write_result(record.key, "refused", at=now,
                                        detail=f"{refused.reason.value}: {refused.detail}")
        if skipped:
            receipt = receipts.emit("schedule.skipped", key=record.key, trigger=record.trigger.kind.value,
                                    next_fire=nxt, action=type(record.action).__name__, fire=fire_id,
                                    run_id=skipped[2], reason=skipped[1])
        else:
            receipt = receipts.emit("schedule.fire", key=record.key, trigger=record.trigger.kind.value, next_fire=nxt,
                                    action=type(record.action).__name__, fire=fire_id, waited_s=waited, **result,
                                    refused=None if refused is None else refused.reason.value,
                                    detail=None if refused is None else refused.detail)
        # Terminal cleanup would erase the refusal with the record. Keep it visible
        # and paused, without retrying a one-shot or running past the end date.
        # MUTATION: remove the record here and test_serve_tick_scheduler's refused one-shot is gone.
        if refused is not None and (nxt is None or self._ended(after, nxt, now)):
            self._write_fired(record, after.evolve(enabled=False, next_fire=None))
            return [receipt]
        ended = nxt is not None and self._ended(after, nxt, now)
        removed = self._write_fired(record, after, over=nxt is None or ended)
        return [receipt, self._say_ended(after)] if ended and removed else [receipt]

    # ── the fires, one per Action type ───────────────────────────────────

    def _turns(self) -> Any:
        if self._executor is None:
            from agent_runtime.work import PersonaTurnExecutor

            self._executor = PersonaTurnExecutor(draining=lambda: not self._can_dispatch())
        return self._executor

    def _fire_prompt(self, record: ScheduleRecord, chat: JobChat, action: PersonaPrompt, fire_id: str,
                     origin: dict[str, Any]) -> dict[str, Any]:
        origin = {"owner": None, "gateway": False, **origin}
        from agent_runtime.turn_requests import AuthorityClient

        message = action.prompt
        if action.monitor_id is not None:
            message = monitor_look(record, action, chat.account, self._clock())
        run = self._turns().submit_message(AuthorityClient(), action.persona_instance_id, message, chat_id=chat.chat_id,
                                           key=record.key, fire_id=fire_id, origin=origin)
        return {"run_id": run.run_id}

    def _row_door(self) -> Callable[..., Any]:
        if self._start_row is None:
            raise WorkRefused(Reason.DOOR_UNBOUND, "no Work executor is bound to this serve")
        return self._start_row

    def _fire_assignment(self, _record: ScheduleRecord, chat: JobChat, action: RunAssignment, fire_id: str,
                         origin: dict[str, Any]) -> dict[str, Any]:
        a = action.assignment
        if len(a.rows) != 1 or not a.rows[0].note:
            raise WorkRefused(Reason.SCHEDULE_INVALID, "a scheduled assignment needs one row with its queue note")
        return {"run_id": self._row_door()(a.rows[0], a.persona_instance_id, a.request_id, a.goal_mode, origin,
                                           chat_id=chat.chat_id).run_id}

    def _fire_task(self, record: ScheduleRecord, chat: JobChat, action: RunTask, fire_id: str,
                   origin: dict[str, Any]) -> dict[str, Any]:
        """The row as it reads at THIS fire. A run of a repeating schedule is marked so the row tool's ``done``
        releases the row for the next fire, and is not started while the row asks the owner a question
        (``task_not_ready`` with ``data.waits_on_owner``)."""

        start_row = self._row_door()
        if not action.note:
            raise WorkRefused(Reason.SCHEDULE_INVALID, "unbound task note; re-arm the schedule")
        repeats = record.trigger.kind in _REPEATING
        request_id = fire_request_id(record.key, record.next_fire or record.armed_at)
        run = start_row(RowRef(action.slot, action.note, action.task_id), action.persona_instance_id, request_id,
                        GoalMode(action.goal_mode), origin, workspace_id=action.workspace_id, repeats=repeats,
                        chat_id=chat.chat_id)
        return {"run_id": run.run_id, "request_id": request_id}


def wake_schedule_ticker() -> None:
    """Have the ticker look at the schedules now: this process' own, or the serve's when the chats' process asks."""

    _woken.set()
    ring(RING_SCHEDULES)


def _tell_eternia() -> None:
    """A schedule ran, stopped or ended: whoever shows them reads them again."""

    from agent_runtime.serve import ListKind, publish_list_change

    publish_list_change(ListKind.SCHEDULES, {})


def start_schedule_ticker(*, stop_event: threading.Event, scheduler: ServeTickScheduler, home: Any = None) -> threading.Thread:
    """Tick ``scheduler`` on a daemon thread whenever something is due (the module's "When it looks") until
    ``stop_event``, whose setter calls :func:`wake_schedule_ticker`; a failed tick is logged, never fatal.

    ``home`` is the serve's request home, bound around every tick (``engine.home_scope``).
    """

    from agent_runtime.work import home_scope

    wake_on(RING_SCHEDULES, _woken)

    def _loop() -> None:
        while not stop_event.is_set():
            try:
                with home_scope(home):
                    scheduler.note_next_due()
                    wait_s = scheduler.seconds_to_next_look()
            except Exception:
                wait_s = LOOK_SECONDS
                logger.warning("the schedules could not be read", exc_info=True)
            _woken.wait(wait_s)
            _woken.clear()  # before the tick reads: a change made meanwhile wakes the next wait
            if stop_event.is_set():
                return
            try:
                with home_scope(home):
                    # MUTATION: tick alone and test_eternia_hears_that_a_job_stopped hears nothing.
                    if scheduler.tick():
                        _tell_eternia()
            except Exception:
                logger.warning("schedule tick failed", exc_info=True)

    return start_serve_thread(_loop, name="harness-serve-scheduler")

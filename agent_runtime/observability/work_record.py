"""What this process works on while Eternia's Insights records: requests, chat turns and their named steps.

Nothing is kept while nobody records. A recording is one bounded list: when it is full the oldest lines go and are
counted. It has the identity Eternia gave it: started again under that, it goes on,
so whoever appears meanwhile may be told at any time. It ends with its stop, or by itself at the next line or look after :data:`SILENT_S` without a word from the
recorder, so no timer runs for it. A line holds a name written in our code, times on ``time.monotonic_ns`` and how it
ended: never words of a chat, a command, a path, a key or a name somebody else chose.
"""

from __future__ import annotations

import asyncio
import functools
import threading
import time
from collections import deque
from collections.abc import Hashable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from agent_runtime.observability.kept_memory import Growth
from agent_runtime.observability.processor_time import computed_here
from agent_runtime.observability.work_looks import LOOK_S, Looks
from agent_runtime.vocabulary import when_whole

__layer__ = "models"
__all__ = ["A_CHATS", "BEHIND", "CANCELLED", "FAILED", "FEATURE", "FINISHED", "FOLDERS", "PERSON_WAITS", "REQUEST", "TURN",
           "call_ended", "helpers_turns_are_steps", "record_work", "somebody_records", "work_inside", "work_opened",
           "work_passed", "work_step", "work_summed"]

#: Who waits for it, and what it is.
PERSON_WAITS, A_CHATS, BEHIND = 0, 1, 2
REQUEST, TURN, FEATURE = 0, 1, 2
FINISHED, CANCELLED, FAILED = 0, 1, 2

#: Lines kept. The control socket carries 512 KB in one answer, a line takes up to 90 bytes; what :mod:`work_looks` adds fits beside them.
KEPT = 4800
SILENT_S = 600.0
#: Where our own fixed places are (the root, the profiles, the stores), and where a link leads: asked in several features.
FOLDERS = "folders looked for"
#: The span one line of :func:`work_summed` stands for.
SUMMED_US = 1_000_000
#: What a person's stop raises in the code it stops.
_STOPS = (InterruptedError, asyncio.CancelledError, KeyboardInterrupt)


class Work:
    """One job. ``line`` is what is handed over, its times in microseconds: ``[name, rank, asked, waited, ran, parent,
    cpu, end, kind, thread]``, null where it did not happen yet or was not measured. ``stood``: the microseconds
    the looks found it waiting for the interpreter's lock, for something outside, for what is not known, and running; handed
    over where a look found it open."""

    __slots__ = ("began_us", "cpu_ns", "ident", "key", "line", "name", "of", "outer", "stands", "stood")

    def __init__(self, of: "_Recording", name: str, number: int, rank: int, kind: int, asked_us: int, parent: int | None) -> None:
        self.of, self.name, self.began_us, self.cpu_ns, self.key = of, name, None, None, 0
        self.outer: Work | None = None
        self.stands, self.ident, self.stood = 0, 0, [0, 0, 0, 0]
        self.line: list[Any] = [number, rank, asked_us, None, None, parent, None, None, kind, None]

    def began(self, *, here: bool = False) -> None:
        """*here*: on this thread until it ends, so what the thread waits for is what the job waits for."""
        self.began_us, self.cpu_ns = time.monotonic_ns() // 1000, computed_here()
        self.line[3], self.line[9] = self.began_us - self.line[2], self.of.thread()
        if here:
            self.stands, self.ident = threading.get_native_id(), threading.get_ident()
            self.outer = self.of.looks.standing.get(self.stands)
            self.of.looks.standing[self.stands] = self

    def ended(self, how: int = FINISHED, *, cpu_ns: int | None = None, ran_ms: float | None = None) -> None:
        """Ended now, or *ran_ms* after it began. ``cpu_ns`` is what its thread computed for it; a job that changed
        threads has none to give."""
        if self.began_us is not None:
            self.line[4] = time.monotonic_ns() // 1000 - self.began_us if ran_ms is None else int(ran_ms * 1000)
        self.line[6], self.line[7] = None if cpu_ns is None else cpu_ns // 1000, how
        # MUTATION: leave it standing and every test in test_work_looks that has one reddens.
        if self.stands:
            if self.outer is None:
                self.of.looks.standing.pop(self.stands, None)
            else:
                self.of.looks.standing[self.stands] = self.outer


class _Recording:
    def __init__(self, identity: str | None = None) -> None:
        self.growth = Growth()
        self.identity, self.since_ns = identity, time.monotonic_ns()
        self.names: dict[str, int] = {}
        self.threads: dict[int, int] = {}
        self.works: deque[Work] = deque(maxlen=KEPT)
        self.calls: dict[Hashable, Work] = {}  # tool calls nobody said the outcome of yet
        self.sums: dict[str, list[int]] = {}  # name -> its first and last moment (microseconds), nanoseconds computed
        self.noted, self.heard, self.lock = 0, time.monotonic(), threading.Lock()
        self.looks = Looks(lambda: _kept_for() is self)

    def thread(self) -> int:
        with self.lock:
            return self.threads.setdefault(threading.get_native_id(), len(self.threads))

    def note(self, name: str, rank: int, kind: int, asked_us: int, parent: int | None) -> Work:
        with self.lock:
            work = Work(self, name, self.names.setdefault(name, len(self.names)), rank, kind, asked_us, parent)
            work.key = self.noted
            self.noted += 1
            self.works.append(work)
            return work

    def sum_up(self, name: str, began_us: int, cpu_ns: int) -> None:
        now_us = time.monotonic_ns() // 1000
        with self.lock:
            kept = self.sums.get(name)
            # MUTATION: a line for each and test_what_runs_many_times_a_second_is_one_line_a_second counts hundreds.
            if kept is not None and now_us - kept[0] < SUMMED_US:
                kept[1], kept[2] = now_us, kept[2] + cpu_ns
                return
            self.sums[name] = [began_us, now_us, cpu_ns]
        if kept is not None:
            self._summed(name, kept)

    def _summed(self, name: str, kept: list[int]) -> None:
        began_us, last_us, cpu_ns = kept
        line = self.note(name, BEHIND, FEATURE, began_us, None).line
        # MUTATION: end it now and test_a_quiet_time_is_no_part_of_what_runs_for_moments finds a bar over the quiet.
        line[3], line[4], line[6], line[7] = 0, last_us - began_us, cpu_ns // 1000, FINISHED

    def handed_over(self) -> dict[str, Any]:
        self.looks.end()
        with self.lock:
            sums, self.sums = self.sums, {}
        for name, kept in sums.items():
            self._summed(name, kept)
        looked = self.looks.lines()
        with self.lock:
            works, lost = list(self.works), self.noted - len(self.works)
            lines = [[*work.line, *([list(work.stood)] if any(work.stood) else [])] for work in works]
            place = {name: self.names.setdefault(name, len(self.names)) for line in looked for name in (line[0], line[5]) if name}
            names = list(self.names)
        for line in lines:  # a parent is its place in this list, null for one that was lost
            if line[5] is not None:
                line[5] = line[5] - lost if line[5] >= lost else None
        for name, began, ran, cpu, native, inside in looked:
            on = self.threads.setdefault(native, len(self.threads))
            lines.append([place[name], BEHIND, began, 0, ran, None, cpu, FINISHED, FEATURE, on])
            if inside:
                lines.append([place[inside], BEHIND, began, 0, ran, len(lines) - 1, None, FINISHED, FEATURE, on])
        return {"lost": lost, "names": names, "jobs": lines, "look_ms": round(LOOK_S * 1000),
                "left_out": self.looks.left_out, "look_cpu_us": self.looks.own_us, "grown": self.growth.said(),
                "parts": sorted(([name, us] for name, us in self.looks.parts.items()), key=lambda each: -each[1])[:200]}


#: What a stop without its recording hands over.
_NOTHING = {"lost": 0, "names": [], "jobs": []}
_recording: _Recording | None = None
_inside: ContextVar[Work | None] = ContextVar("work_inside", default=None)


def _kept_for() -> _Recording | None:
    global _recording

    recording = _recording
    # MUTATION: drop the silence and test_a_recording_whose_recorder_is_gone_ends_by_itself keeps lines for ever.
    if recording is not None and time.monotonic() - recording.heard > SILENT_S:
        _recording = recording = None
    return recording


def somebody_records() -> bool:
    return _kept_for() is not None


def work_opened(name: str, rank: int, kind: int) -> Work | None:
    """A job that was asked for now, by the job this thread is inside if any; None while nobody records. Call ``began`` and ``ended`` on it."""

    if _recording is None or (recording := _kept_for()) is None:
        return None
    parent = _inside.get()
    return recording.note(name, rank, kind, time.monotonic_ns() // 1000,
                          parent.key if parent is not None and parent.of is recording else None)


@contextmanager
def work_inside(work: Work | None) -> Iterator[None]:
    """What is noted in here, on this thread or one that carries its context, is a step of *work*."""

    if work is None:
        yield
        return
    token = _inside.set(work)
    try:
        yield
    finally:
        _inside.reset(token)


@contextmanager
def work_step(name: str, rank: int | None = None, kind: int | None = None, *, call: Hashable = None) -> Iterator[None]:
    """A named step that runs on this thread, with what it computed. Of the job it is inside, else one of its own.
    *call* is what :func:`call_ended` finds it by; it is handed to nobody."""

    if _recording is None or (recording := _kept_for()) is None:
        yield
        return
    step = _step(recording, name, time.monotonic_ns() // 1000, rank, kind)
    step.began(here=True)
    if call is not None:
        recording.calls[call] = step
    how = FAILED
    try:
        with work_inside(step):
            yield
        how = FINISHED
    except BaseException as broke:
        # The plugin middleware wraps what the call itself raised, so a stop is the cause of what arrives here.
        if isinstance(broke, _STOPS) or isinstance(broke.__cause__, _STOPS):
            how = CANCELLED
        raise
    finally:
        if step.line[7] is not None:  # who ran it gave up on it before its thread came back
            how = step.line[7]
        step.ended(how, cpu_ns=computed_here() - (step.cpu_ns or 0))


@contextmanager
def work_summed(name: str) -> Iterator[None]:
    """For what runs for a moment, many times a second, on any thread, as a word on its way to the readers: one line a
    second for all of it, from the first moment to the last, that says what it computed."""

    if _recording is None or (recording := _kept_for()) is None:
        yield
        return
    began_us, before = time.monotonic_ns() // 1000, computed_here()
    try:
        yield
    finally:
        recording.sum_up(name, began_us, computed_here() - before)


def call_ended(call: Hashable, status: str | None) -> None:
    """A tool answers in words also where it failed or was stopped, and who ran it says so beside the step."""

    recording = _recording
    if recording is None or (step := recording.calls.pop(call, None)) is None or status in (None, "ok", "success"):
        return
    step.line[7] = CANCELLED if status == "cancelled" else FAILED


def helpers_turns_are_steps() -> None:
    """A helper agent's turn is a step of the tool that asked for it: its run carries that tool's context."""

    when_whole("agent.subagents.child_run", "helper-turn", _step_around_a_helper)


def _step_around_a_helper(child_run: Any) -> None:
    awaiting = child_run._ChildRun.await_child
    if hasattr(awaiting, "__wrapped__"):
        return

    @functools.wraps(awaiting)
    def as_a_step(self: Any) -> Any:
        # MUTATION: leave the step out and test_a_turn_holds_its_calls_and_a_tool_its_helpers_turn finds no helper turn.
        work = work_opened("helper turn", A_CHATS, TURN)
        if work is None:
            return awaiting(self)
        work.began()
        how = FAILED
        try:
            with work_inside(work):
                answer = awaiting(self)
            result, wrong = answer[0] or {}, answer[1]  # what went wrong is handed back, not raised
            how = (FAILED if wrong is not None or result.get("failed") and not result.get("interrupted")
                   else CANCELLED if result.get("interrupted") else FINISHED)
            return answer
        finally:
            work.ended(how)

    child_run._ChildRun.await_child = as_a_step


def work_passed(name: str, ran_ms: float, *, failed: bool = False) -> None:
    """A step that ended now after *ran_ms*, told by whoever timed it: not on which thread, nor what it computed."""

    if _recording is None or (recording := _kept_for()) is None:
        return
    ran_us = int(ran_ms * 1000)
    step = _step(recording, name, time.monotonic_ns() // 1000 - ran_us, None, None)
    step.line[3], step.line[4], step.line[7] = 0, ran_us, FAILED if failed else FINISHED


def _step(recording: _Recording, name: str, asked_us: int, rank: int | None, kind: int | None) -> Work:
    parent = _inside.get()
    if parent is None or parent.of is not recording:
        return recording.note(name, BEHIND if rank is None else rank, FEATURE if kind is None else kind, asked_us, None)
    return recording.note(name, parent.line[1] if rank is None else rank, parent.line[8], asked_us, parent.key)


def record_work(word: str, identity: str | None = None) -> dict[str, Any]:
    """``start``, ``clock`` or ``stop`` in this process: ``{now_ns, since_ns}``, and at the stop ``lost``, ``names`` and
    ``jobs`` with them. ``since_ns``: when this process began to keep *identity*'s recording, null where it does not.
    A start under the same *identity* goes on with what is kept; any other drops it. A clock starts one that is not kept
    here, for a program that came later. A stop without its recording hands over an empty one."""

    global _recording

    recording = _kept_for()
    same = recording is not None and recording.identity == identity
    # MUTATION: start anew each time and test_a_recording_goes_on_when_it_is_started_again loses the first job.
    if (word == "start" and not (same and identity)) or (word == "clock" and recording is None and identity):
        if recording is not None:
            recording.looks.end()
        _recording = recording = _Recording(identity)
        same = True
    if same:
        recording.heard = time.monotonic()
    said: dict[str, Any] = {"since_ns": recording.since_ns if same else None}
    if word == "stop":
        if same:
            _recording = None
        said |= recording.handed_over() if same else dict(_NOTHING)
    return {**said, "now_ns": time.monotonic_ns()}

"""What this process did while it started, kept for Eternia's Insights from the first statement on, asked for or not.

One short list: a name written in our code, when the step began and how long it ran, on ``time.monotonic_ns``. Steps may
overlap and repeat; of one name the first :data:`KEPT_OF_A_NAME` are kept. Beside it what was spent in it, by the whole
process and by the thread the step ran on: computing in our code, computing in the system; the rest of its time it waited.
What others did meanwhile is in the process's part, so that may be more than the clock. ``BootTimeline`` tells its own marks here;
``hermes_cli.fork_install.start_watch`` times upstream's functions in which a chat owner's start takes its time and says
where the import marks are. Stdlib only: it is in place before the program's own modules are imported.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from itertools import zip_longest
from typing import Any

__layer__ = "models"
__all__ = ["LIFE", "command_began", "first_reached", "import_marks_from", "loads_from", "looked_at", "start_reached", "start_step",
           "start_was", "step_ended", "waits_from",
           "what_it_did_at_the_start", "what_it_waited_for", "what_loading_cost", "when_reached"]

KEPT_OF_A_NAME = 8
#: ``(thread, process, its own)``, sums since the process began (``hermes_cli.fork_install.spent``).
Look = tuple[int, list[int], list[int] | None]

#: Another start of the same program has another one.
LIFE = secrets.token_hex(6)


class _Start:
    def __init__(self) -> None:
        self.steps: list[list[Any]] = []  # [name, began_ns, ran_ns | None, the look where it began, the one where it ended]
        self.looks: dict[float, Look] = {}  # of marks that the next step begins at
        self.look: Callable[[], Look | None] = lambda: None
        self.marks_looks: Callable[[], Mapping[str, Look]] = dict
        self.columns: tuple[str, ...] = ("user_us", "system_us")
        self.step_us = 1
        self.lock = threading.Lock()
        self.marks: Callable[[], Mapping[str, float | None]] = dict
        self.command: float | None = None
        self.loads: Callable[[], dict[str, Any] | None] = lambda: None
        self.waits: Callable[[], dict[str, Any] | None] = lambda: None
        self.reached: Callable[[str], None] = lambda _name: None


_start = _Start()


def start_was(name: str, began: float, ended: float | None) -> list[Any]:
    """A step between two looks at ``time.monotonic()``; *ended* None while it goes on."""
    look = looked_at(ended)
    step = [name, int(began * 1e9), None if ended is None else max(0, int((ended - began) * 1e9)),
            *((look, None) if ended is None else (_start.looks.get(began), look))]
    with _start.lock:
        # MUTATION: keep them all and test_a_step_that_keeps_coming_back_is_kept_a_few_times counts twenty.
        if sum(each[0] == name for each in _start.steps) < KEPT_OF_A_NAME:
            _start.steps.append(step)
    return step


def step_ended(step: list[Any]) -> None:
    step[2], step[4] = time.monotonic_ns() - step[1], _start.look()


def looked_at(at: float | None) -> Look | None:
    """What was spent until now, kept for a step that will be said to have begun at *at*."""
    look = _start.look()
    if at is not None and look is not None:
        _start.looks[at] = look
    return look


@contextmanager
def start_step(name: str) -> Iterator[None]:
    """A step of this process's start, whoever asks for it later."""
    step = start_was(name, time.monotonic(), None)
    try:
        yield
    finally:
        step_ended(step)


def start_reached(name: str) -> None:
    """An instant: ``ready`` of the serve, ``chats ready`` of the chats."""
    now = time.monotonic()
    start_was(name, now, now)


def first_reached(name: str) -> int:
    """An instant that only its first time counts for: ``can send``, a chat's first opening. When it was, in ns."""
    if (at := when_reached(name)) is None:
        start_reached(name)
        _start.reached(name)
        at = when_reached(name)
    return at


def when_reached(name: str) -> int | None:
    with _start.lock:
        return next((began for each, began, *_ in _start.steps if each == name), None)


def command_began(at: float) -> None:
    """The command of this process had its turn; until then the command line worked."""
    _start.command = at


def import_marks_from(marks: Callable[[], Mapping[str, float | None]], looks: Callable[[], Mapping[str, Look]] = dict,
                      look: Callable[[], Look | None] = lambda: None, step_us: int = 1) -> None:
    """Where the command line keeps its own (``hermes_cli.fork_install.boot_clock``), and who tells what was spent
    (``spent``), the system's clock of that in steps of *step_us*."""
    _start.marks, _start.marks_looks, _start.look, _start.step_us = marks, looks, look, step_us


def waits_from(told: Callable[[], dict[str, Any] | None], columns: tuple[str, ...], reached: Callable[[str], None]) -> None:
    """Who counts what the start waits for, where Eternia asked for that (``hermes_cli.fork_install.wait_watch``): its looks
    have these *columns* more."""
    _start.waits, _start.reached, _start.columns = told, reached, (*_start.columns[:2], *columns)


def loads_from(told: Callable[[], dict[str, Any] | None]) -> None:
    """Who recorded what loading cost, where Eternia asked for that (``hermes_cli.fork_install.load_watch``)."""
    _start.loads = told


def what_loading_cost() -> dict[str, Any] | None:
    """Once, for it ends that recording; None where nobody asked for one."""
    return _start.loads()


def what_it_waited_for() -> dict[str, Any] | None:
    """It ends that watch; None where nobody asked for one."""
    return _start.waits()


def what_it_did_at_the_start(created: float | None) -> dict[str, Any]:
    """``{created, steps: [[name, began, ran]], columns, spent: [[process, thread]], until: [[name, process]], step_us}`` in
    whole microseconds, ran null while it goes on. *created*: this process's creation on ``time.monotonic()``, None where
    the computer does not say. ``spent`` has a row for each step: what *columns* name, of the process and of the step's
    thread; null where nobody looked or it ended on another thread. ``until``: of the process since it was created."""
    marks, looks = _start.marks(), _start.marks_looks()
    imports, entered = marks.get("MAIN_IMPORT_STARTED"), marks.get("MAIN_ENTERED")
    first = looks.get("MAIN_IMPORT_STARTED")
    stretches = (("python", created, imports, first and (first[0], [], []), first),
                 ("imports", imports, marks.get("MAIN_IMPORT_COMPLETED"), first, looks.get("MAIN_IMPORT_COMPLETED")),
                 ("command line", entered, _start.command, looks.get("MAIN_ENTERED"), _start.looks.get(_start.command)))
    # MUTATION: give one without a beginning as well and a start nobody measured is a step of many days.
    told = [([name, _us(began * 1e9), _us(max(0, ended - began) * 1e9)], _between(before, after))
            for name, began, ended, before, after in stretches if began is not None and ended is not None]
    with _start.lock:
        steps = list(_start.steps)
    told += [([name, _us(began), None if ran is None else _us(ran)], _between(before, after)) for name, began, ran, before, after in steps]
    told.sort(key=lambda step: step[0][1])
    until = {name: [name, after[1]] for name, _began, ran, _before, after in reversed(steps) if ran == 0 and after is not None}
    return {"created": None if created is None else _us(created * 1e9), "steps": [step for step, _spent in told],
            "columns": list(_start.columns), "spent": [spent for _step, spent in told], "until": list(until.values()),
            "step_us": _start.step_us}


def _between(before: Look | None, after: Look | None) -> list[list[int] | None] | None:
    if before is None or after is None:
        return None

    def part(began: list[int], ended: list[int]) -> list[int]:
        return [end - begin for begin, end in zip_longest(began, ended, fillvalue=0)]

    # MUTATION: take them whatever the thread and test_a_step_says_what_its_own_thread_did mixes two threads' time.
    alone = before[0] == after[0] and before[2] is not None and after[2] is not None
    return [part(before[1], after[1]), part(before[2], after[2]) if alone else None]


def _us(ns: float) -> int:
    return int(ns // 1000)

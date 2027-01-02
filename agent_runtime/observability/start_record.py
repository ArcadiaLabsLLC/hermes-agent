"""What this process did while it started, kept for Eternia's Insights from the first statement on, asked for or not.

One short list: a name written in our code, when the step began and how long it ran, on ``time.monotonic_ns``. Steps may
overlap and repeat; of one name the first :data:`KEPT_OF_A_NAME` are kept. ``BootTimeline`` tells its own marks here;
``hermes_cli.fork_install.start_watch`` times upstream's functions in which a chat owner's start takes its time and says
where the import marks are. Stdlib only: it is in place before the program's own modules are imported.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

__layer__ = "models"
__all__ = ["LIFE", "command_began", "first_reached", "import_marks_from", "loads_from", "start_reached", "start_step", "start_was", "step_ended",
           "what_it_did_at_the_start", "what_loading_cost", "when_reached"]

KEPT_OF_A_NAME = 8

#: Another start of the same program has another one.
LIFE = secrets.token_hex(6)


class _Start:
    def __init__(self) -> None:
        self.steps: list[list[Any]] = []  # [name, began_ns, ran_ns | None]
        self.lock = threading.Lock()
        self.marks: Callable[[], Mapping[str, float | None]] = dict
        self.command: float | None = None
        self.loads: Callable[[], dict[str, Any] | None] = lambda: None


_start = _Start()


def start_was(name: str, began: float, ended: float | None) -> list[Any]:
    """A step between two looks at ``time.monotonic()``; *ended* None while it goes on."""
    step = [name, int(began * 1e9), None if ended is None else max(0, int((ended - began) * 1e9))]
    with _start.lock:
        # MUTATION: keep them all and test_a_step_that_keeps_coming_back_is_kept_a_few_times counts twenty.
        if sum(each[0] == name for each in _start.steps) < KEPT_OF_A_NAME:
            _start.steps.append(step)
    return step


def step_ended(step: list[Any]) -> None:
    step[2] = time.monotonic_ns() - step[1]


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
        at = when_reached(name)
    return at


def when_reached(name: str) -> int | None:
    with _start.lock:
        return next((began for each, began, _ran in _start.steps if each == name), None)


def command_began(at: float) -> None:
    """The command of this process had its turn; until then the command line worked."""
    _start.command = at


def import_marks_from(marks: Callable[[], Mapping[str, float | None]]) -> None:
    """Where the command line keeps its own (``hermes_cli.fork_install.boot_clock.boot_marks``)."""
    _start.marks = marks


def loads_from(told: Callable[[], dict[str, Any] | None]) -> None:
    """Who recorded what loading cost, where Eternia asked for that (``hermes_cli.fork_install.load_watch``)."""
    _start.loads = told


def what_loading_cost() -> dict[str, Any] | None:
    """Once, for it ends that recording; None where nobody asked for one."""
    return _start.loads()


def what_it_did_at_the_start(created: float | None) -> dict[str, Any]:
    """``{created, steps: [[name, began, ran]]}`` in whole microseconds, ran null while it goes on. *created*: this
    process's creation on ``time.monotonic()``, None where the computer does not say."""
    marks = _start.marks()
    imports, entered = marks.get("MAIN_IMPORT_STARTED"), marks.get("MAIN_ENTERED")
    stretches = (("python", created, imports), ("imports", imports, marks.get("MAIN_IMPORT_COMPLETED")),
                 ("command line", entered, _start.command))
    # MUTATION: give one without a beginning as well and a start nobody measured is a step of many days.
    steps = [[name, _us(began * 1e9), _us(max(0, ended - began) * 1e9)] for name, began, ended in stretches
             if began is not None and ended is not None]
    with _start.lock:
        steps += [[name, _us(began), None if ran is None else _us(ran)] for name, began, ran in _start.steps]
    return {"created": None if created is None else _us(created * 1e9), "steps": sorted(steps, key=lambda step: step[1])}


def _us(ns: float) -> int:
    return int(ns // 1000)

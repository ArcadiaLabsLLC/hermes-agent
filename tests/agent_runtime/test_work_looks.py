"""What a recording says beside its steps: what they waited for, who computed unnamed, held loops and memory sweeps."""

from __future__ import annotations

import asyncio
import gc
import json
import os
import select
import selectors
import sys
import threading
import time

import pytest

from agent_runtime.observability import loaded_code, processor_time, work_looks as looks, work_record
from agent_runtime.observability.work_record import record_work, work_step
from tests.waiting import wait_until


@pytest.fixture(autouse=True)
def nothing_recorded():
    yield
    record_work("stop")


def _recorded(*threads):
    record_work("start")
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    # MUTATION: leave a step standing when it ends and every look goes on to count for it.
    assert not work_record._recording.looks.standing
    return record_work("stop")


def _lines(said, name):
    return [job for job in said["jobs"] if said["names"][job[0]] == name]


def _compute(seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        sum(range(200))


def test_a_look_says_what_a_step_waits_for():
    def computes(name):
        with work_step(name):
            _compute(0.8)

    def waits():
        with work_step("outer"), work_step("waits"):
            threading.Event().wait(0.6)
            # The first look may come later than that where many threads are at work: a step nobody looked at says nothing.
            step = work_record._recording.looks.standing[threading.get_native_id()]
            wait_until(lambda: any(step.stood), timeout=8, what="a look at the step that waits")

    said = _recorded(*(threading.Thread(target=computes, args=(f"computes{n}",)) for n in range(3)), threading.Thread(target=waits))
    (outer,), (inner,) = _lines(said, "outer"), _lines(said, "waits")
    assert outer[10][1] > 0 and max(outer[10]) == outer[10][1] and abs(outer[10][1] - inner[10][1]) < 20_000
    assert sum(outer[10]) <= outer[4] and sum(inner[10]) <= inner[4]
    if sys.platform == "linux":
        assert inner[10][2] == 0  # for the lock it may wait a moment as it begins and ends
        # Three that want to compute and one that may: two of them wait for the lock at each look.
        # MUTATION: look for the lock at address 0 and all of it is "outside".
        computed = [_lines(said, f"computes{n}")[0] for n in range(3)]
        assert sum(job[10][0] for job in computed) > 300_000 and not any(job[10][1] for job in computed)
    assert said["look_ms"] == 40 and 0 < said["look_cpu_us"] < 200_000


def test_a_late_look_stands_for_the_time_nobody_looked(monkeypatch):
    record_work("start")
    record = looks.Looks(lambda: False)
    monkeypatch.setattr(record, "_why", lambda _native, frame: looks._why_by_its_frame(frame))
    monkeypatch.setattr(looks, "computed_by", lambda _native: None)
    done = threading.Event()

    def waits():
        with work_step("late"):
            done.wait(5)

    thread = threading.Thread(target=waits)
    thread.start()
    time.sleep(0.05)
    (step,) = work_record._recording.looks.standing.values()
    work_record._recording.looks.end()
    record.standing, began = {thread.native_id: step}, step.began_us
    step.stood[:] = [0, 0, 0, 0]
    # No round was gone yet, so nobody but the step itself says which thread it is on.
    # MUTATION: take the thread from the last round and it is "not known".
    for at_us, passed_us in ((30_000, 200_000), (430_000, 400_000)):
        record._look(sys._current_frames(), (began + at_us) * 1000, passed_us * 1000)
    done.set()
    thread.join(5)
    record.end()
    assert step.stood == [0, 430_000, 0, 0]


def test_a_short_step_has_its_own_computing_time():
    def steps():
        for _ in range(20):
            with work_step("short"):
                sum(range(100_000))

    computed = [job[6] for job in _lines(_recorded(threading.Thread(target=steps)), "short")]
    # One to three milliseconds each. A clock that moves by 15.6 ms says 0 for most.
    assert len(computed) == 20 and all(0 < each < 15_000 for each in computed)


def test_the_rate_of_cycles_is_right_from_the_first_call(monkeypatch):
    class Kernel:
        def QueryThreadCycleTime(self, _thread, into):
            into._obj.value = time.thread_time_ns() * 3
            return 1

    if sys.platform != "win32":
        monkeypatch.setattr(processor_time, "_windows", Kernel)
        # MUTATION: take the first of the nine and it is off whenever that one was interrupted.
        assert processor_time._ns_a_cycle() == pytest.approx(1 / 3, rel=0.05)
    else:
        assert processor_time._ns_a_cycle() == pytest.approx(processor_time._NS_A_CYCLE, rel=0.03)


def test_a_memory_sweep_is_a_line_and_takes_no_lock():
    record_work("start")
    gc.collect()
    said = record_work("stop")
    full = _lines(said, "memory.sweep.full")[-1]
    assert full[4] == full[6] > 0 and full[5] is None and full[9] is not None
    # MUTATION: leave the callback in at the stop and every later sweep is noted for nobody.
    assert not [each for each in gc.callbacks if isinstance(getattr(each, "__self__", None), looks.Looks)]


def test_a_loop_that_answers_nobody_is_held_by_the_step_on_it():
    async def serves():
        await asyncio.sleep(0.15)
        with work_step("holds it"):
            time.sleep(0.25)
        await asyncio.sleep(0.05)

    said = _recorded(threading.Thread(target=lambda: asyncio.run(serves())))
    (held,) = _lines(said, "loop.held")
    (by,) = [job for job in _lines(said, "holds it") if job[5] is not None]
    assert 150_000 < held[4] < 400_000 and said["jobs"][by[5]] is held


def test_a_loop_that_sleeps_as_on_windows_is_not_woken():
    class Sleeps(selectors.SelectSelector):
        def select(self, timeout=None):  # as ``IocpProactor``: the call that waits is in ``_poll``
            self._poll(timeout)
            return super().select(0)

        def _poll(self, timeout):
            select.select(list(self.get_map()), [], [], timeout)

    class Loop(asyncio.SelectorEventLoop):
        woken = 0

        def call_soon_threadsafe(self, *args, **kwargs):
            Loop.woken += 1
            return super().call_soon_threadsafe(*args, **kwargs)

    def serves():
        with asyncio.Runner(loop_factory=lambda: Loop(Sleeps())) as runner:
            runner.run(sleeps())

    async def sleeps():
        threading.Timer(0.4, lambda: why.append(looks._why_by_its_frame(sys._current_frames()[thread.ident]))).start()
        await asyncio.sleep(0.8)

    why = []
    thread = threading.Thread(target=serves)
    said = _recorded(thread)
    # Some twenty looks; one or two may find it at work, as it begins and ends.
    assert Loop.woken <= 2 and not _lines(said, "loop.held")
    assert why == [looks.OUTSIDE]


def test_what_computes_without_a_step_is_named_by_our_function_and_nothing_else(monkeypatch):
    monkeypatch.setitem(loaded_code._named, __file__, __name__)  # this file counts as one of the program's own

    def works():
        json.loads("[" + "1," * 300_000 + "1]")  # the library's time is that of who asked for it
        _compute(0.5)

    said = _recorded(threading.Thread(target=works, name="a name somebody else chose"))
    (line,) = _lines(said, f"unnamed.{__name__}:works")
    assert line[6] > 200_000 and line[5] is None
    assert said["parts"][0][0] == f"{__name__}:_compute" and said["parts"][0][1] > 200_000
    assert "somebody" not in json.dumps(said) and "/" not in json.dumps(said)


def test_only_the_longest_are_handed_over_and_the_rest_counted():
    record = looks.Looks(lambda: False)
    for number in range(5 * looks.KEPT_LINES):
        record._keep("loop.held", number, number, None, 1, None)
    lines = [line for line in record.lines() if line[0] == "loop.held"]
    record.end()
    assert len(lines) == looks.KEPT_LINES
    assert lines[-1][2] == 5 * looks.KEPT_LINES - 1 and record.left_out == 4 * looks.KEPT_LINES


def test_nobody_looks_when_nobody_records(monkeypatch):
    def looking():
        return [thread for thread in threading.enumerate() if thread.name == "insights-looks"]

    record_work("start")
    assert looking()
    now = time.monotonic()
    monkeypatch.setattr("agent_runtime.observability.work_record.time.monotonic", lambda: now + 601)
    for thread in looking():
        thread.join(2)
    # MUTATION: look on without asking whether it is kept and a recorder that went leaves a thread for ever.
    assert not looking()


def test_where_the_kernel_does_not_say_it_pythons_frames_do():
    said: dict = {}
    event, started = threading.Event(), threading.Barrier(3)
    threads = {"waits": threading.Thread(target=lambda: (started.wait(), event.wait(5))),
               "computes": threading.Thread(target=lambda: (started.wait(), _compute(0.4)))}
    for thread in threads.values():
        thread.start()
    started.wait()
    time.sleep(0.02)
    for _ in range(20):
        time.sleep(0.01)
        frames = sys._current_frames()
        for name, thread in threads.items():
            said.setdefault(name, []).append(looks._why_by_its_frame(frames.get(thread.ident)))
    event.set()
    for thread in threads.values():
        thread.join(5)
    assert set(said["waits"]) == {looks.OUTSIDE} and looks.OUTSIDE not in said["computes"]


def test_a_plugin_is_named_only_where_it_is_our_own():
    def called(name, lies):
        loaded_code._named.clear()
        return loaded_code.named_module(lies if lies.startswith("/") else loaded_code._ROOT + lies.replace("/", os.sep), {"__name__": name})

    for name in ("hermes_plugins.eternia_harness__home_0a1b2c3d4e5f", "hermes_plugins.eternia_harness"):
        assert called(name, "plugins/eternia-harness/__init__.py") == "hermes_plugins.eternia_harness"
        assert called(f"{name}.doors", "plugins/eternia-harness/doors.py") == "hermes_plugins.eternia_harness.doors"
    assert called("agent.redact", "agent/redact.py") == "agent.redact" and called("agent", "agent/__init__.py") == "agent"
    # MUTATION: take whatever lies under the program's folder for ours and a person's own words are in the recording.
    for name, lies in (("hermes_plugins.my_private_notes", "plugins/my-private-notes/__init__.py"),
                       ("plugins.memory.my_notes", "plugins/memory/my_notes.py"),
                       ("hermes_plugins.eternia_harness", "home/plugins/eternia-harness/__init__.py"),
                       ("a_hook", "home/hooks/a_hook.py"), ("somebody", "/home/somebody/somebody.py")):
        assert called(name, lies) is None, name
    loaded_code._named.clear()


def test_what_runs_many_times_a_second_is_one_line_a_second():
    def words():
        for _ in range(300):
            with work_record.work_summed("words"):
                _compute(0.0002)

    (line,) = _lines(_recorded(*(threading.Thread(target=words) for _ in range(2))), "words")
    asked, waited, ran, cpu = line[2], line[3], line[4], line[6]
    assert asked > 0 and waited == 0 and 30_000 <= cpu <= 2 * ran


def test_a_quiet_time_is_no_part_of_what_runs_for_moments(monkeypatch):
    monkeypatch.setattr(work_record, "SUMMED_US", 100_000)

    def moments():
        for quiet in (0.3, 0):
            with work_record.work_summed("folders"):
                _compute(0.005)
            time.sleep(quiet)

    lines = _lines(_recorded(threading.Thread(target=moments)), "folders")
    assert len(lines) == 2 and all(5_000 <= ran < 200_000 for _name, _rank, _asked, _waited, ran, *_rest in lines), lines

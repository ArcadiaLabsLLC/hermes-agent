"""What a process says of its own start to Eternia's Insights."""

from __future__ import annotations

import subprocess
import sys

import pytest

from agent_runtime.observability import start_record as record


@pytest.fixture(autouse=True)
def no_steps(monkeypatch):
    monkeypatch.setattr(record, "_start", record._Start())


def test_steps_are_told_by_when_they_began_beside_the_import_marks():
    record.import_marks_from(lambda: {"MAIN_IMPORT_STARTED": 10.5, "MAIN_IMPORT_COMPLETED": 11.0, "MAIN_ENTERED": 11.0})
    record.start_was("stores", 12.0, 12.25)
    record.start_was("plugins", 11.5, None)
    # MUTATION: call all of it python and the imports are hidden in it.
    told = record.what_it_did_at_the_start(10.0)
    assert {name: told[name] for name in ("created", "steps")} == {"created": 10_000_000, "steps": [
        ["python", 10_000_000, 500_000], ["imports", 10_500_000, 500_000],
        ["plugins", 11_500_000, None], ["stores", 12_000_000, 250_000]]}
    record.command_began(11.25)
    assert [step[0] for step in record.what_it_did_at_the_start(None)["steps"]] == [
        "imports", "command line", "plugins", "stores"]


def test_a_step_that_keeps_coming_back_is_kept_a_few_times():
    for _ in range(20):
        with record.start_step("plugins"):
            pass
    record.start_reached("ready")
    assert [step[0] for step in record.what_it_did_at_the_start(None)["steps"]] == (
        ["plugins"] * record.KEPT_OF_A_NAME + ["ready"])


def test_upstream_still_has_what_is_timed_and_its_import_is_a_step():
    """In a process of its own: the modules must not be imported yet. MUTATION: misspell one and it is named here."""
    told = subprocess.run([sys.executable, "-c", """
import importlib, sys
from agent_runtime.observability import what_it_did_at_the_start
from hermes_cli.fork_install.start_watch import IMPORTS, WATCHED, watch_the_start
from agent_runtime.vocabulary import function_in
watch_the_start()
for module, name, _around in WATCHED:
    assert hasattr(function_in(importlib.import_module(module), name)[2], "__wrapped__"), name
steps = {name: ran for name, _began, ran in what_it_did_at_the_start(None)["steps"]}
assert steps["chat code"] > 0, steps
"""], capture_output=True, text=True, timeout=60, check=False)
    assert told.returncode == 0 and "lacks a step" not in told.stderr, told.stderr[-2000:]


def test_only_the_first_time_of_such_an_instant_counts():
    """``can send`` comes with every chat that is opened. MUTATION: call start_reached there and there are three."""
    assert record.when_reached("can send") is None
    first = record.first_reached("can send")
    assert [record.first_reached("can send") for _ in range(2)] == [first, first] and len(record._start.steps) == 1


def test_the_first_word_is_heard_once_and_then_nobody_listens():
    """In every start, recorded or not: an answer of many thousand words passes there."""
    told = subprocess.run([sys.executable, "-c", """
from agent_runtime.observability import when_reached
from hermes_cli.fork_install.start_watch import watch_the_start
watch_the_start()
from agent.stream_delivery import StreamDeliveryMixin as Delivery
class Agent(Delivery):
    def _stream_writer_superseded(self): return True
    def _note_dropped_stream_writer(self, name): pass
around, agent = Delivery._fire_stream_delta, Agent()
agent._fire_stream_delta("")
assert when_reached("first word") is None and Delivery._fire_stream_delta is around
agent._fire_stream_delta("word")
first = when_reached("first word")
assert first and Delivery._fire_stream_delta is around.__wrapped__
agent._fire_stream_delta("more")
assert when_reached("first word") == first
"""], capture_output=True, text=True, timeout=60, check=False)
    assert told.returncode == 0, told.stderr[-2000:]

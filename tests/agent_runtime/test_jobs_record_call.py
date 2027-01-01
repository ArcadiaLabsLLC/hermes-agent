"""``runtime.jobs.record``: Hermes' work on Eternia's Insights timeline, and that nobody else is answered."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.observability import work_record as record
from agent_runtime.observability.work_looks import KEPT_LINES, KEPT_SWEEPS, Looks
from agent_runtime.serve.lifecycle import loaded_report
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_process.frames import _emit_deferred_reply
from agent_runtime.serve_process.request_pool import RequestPool
from agent_runtime.vocabulary import (
    CALLER_COMPUTER, CALLER_DEVICE, CALLER_PEER, CALLER_UNKNOWN, COMPUTER_GRANT_ACCOUNT, DEVICE_KIND_CHANNEL, LOCAL_CONSOLE,
    TIER_CONSOLE, UNKNOWN_CALLER, RpcCaller)

METHOD = "runtime.jobs.record"


def _ask(caller, word="start"):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "j", "method": METHOD, "params": {"record": word}},
                                    serve_rpc.RpcContext(caller=caller))


@pytest.fixture(autouse=True)
def nothing_recorded(monkeypatch):
    monkeypatch.setattr(Looks, "lines", lambda self: [])  # what is seen beside the steps: test_work_looks
    yield
    record.record_work("stop")


@pytest.mark.parametrize("caller", [
    RpcCaller(kind=CALLER_DEVICE, device_id="d", device_tier=TIER_CONSOLE, namespace="another account"),
    RpcCaller(kind=CALLER_DEVICE, device_id="d", device_tier=TIER_CONSOLE),
    RpcCaller(kind=CALLER_DEVICE, device_id="bot", device_tier=TIER_CONSOLE, device_kind=DEVICE_KIND_CHANNEL),
    RpcCaller(kind=CALLER_COMPUTER, computer_id="c", computer_grant=COMPUTER_GRANT_ACCOUNT),
    RpcCaller(kind=CALLER_PEER, peer_install_id="inst_aaaaaaaaaaaa"),
    RpcCaller(kind=CALLER_UNKNOWN), UNKNOWN_CALLER,
], ids=["another account's device", "own device", "bot", "computer", "peer", "unplaced", "unknown"])
@pytest.mark.parametrize("word", ["start", "clock", "stop"])
def test_nobody_but_this_computers_owner_records(caller, word, monkeypatch):
    # MUTATION: take the method out of LOCAL_CONSOLE_METHODS and a paired device starts a recording.
    monkeypatch.setattr(loaded_report, "jobs_record", lambda home, word: pytest.fail("a stranger recorded"))
    assert "result" not in _ask(caller, word) and _ask(caller, word)["error"]["data"]["reason"]


def test_no_chat_connection_and_no_tool_of_an_agent_has_the_call():
    from agent_runtime.chat_binding.acting_account import _SENDS
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS
    from tools.registry import discover_builtin_tools, registry

    discover_builtin_tools()
    names = [*_SENDS, *DEVICE_VERBS, *registry.get_all_tool_names()]
    assert len(names) > 60 and not [name for name in names if "jobs.record" in name or "jobs_record" in name]


def test_a_recording_holds_requests_and_turns_with_their_steps_and_no_word_of_anybody(monkeypatch):
    from agent_runtime.chats.sessions import owner_events

    monkeypatch.setattr("gateway.control_socket.query_gateway_control", lambda *a, **k: None)
    sink, pool = SimpleNamespace(emit=lambda frame: time.sleep(0.01)), RequestPool(1)

    async def told(execution, _authority, _session, _admission, running):
        execution.state = "projected"
        return await running

    async def turn(_authority, _ref, _row):
        def heavy():
            with record.work_step("heavy"):
                time.sleep(0.01)
        await asyncio.to_thread(heavy)
        record.work_passed("tool", 5.0)
        return "the reply"

    monkeypatch.setattr(owner_events, "_told", told)
    try:
        started = _ask(LOCAL_CONSOLE, "start")
        assert "result" in started, started
        assert set(started["result"]["programs"][0]) == {"program", "life", "now_ns", "since_ns"}
        began = time.monotonic_ns() // 1000
        pool.submit_read(_emit_deferred_reply, lambda: {"result": "secret words"}, sink, label="runtime.agent.directory").result(5)
        pool.submit(_emit_deferred_reply, lambda: {"error": {}}, sink, label="argv:workspace.open./home/somebody").result(5)
        asyncio.run(owner_events.told_when_it_ends(turn)(None, SimpleNamespace(session_id="private"), {"admission_id": "a"}))
        (said,) = _ask(LOCAL_CONSOLE, "stop")["result"]["programs"]
    finally:
        pool.shutdown()
    jobs, names = said["jobs"], said["names"]
    told = [(names[job[0]], job[1], None if job[5] is None else names[jobs[job[5]][0]], job[7], job[8]) for job in jobs]
    # MUTATION: record the label of a command as it is and a folder of this person is in the list.
    assert told == [
        ("runtime.agent.directory", 0, None, 0, 0), ("answer.write", 0, "runtime.agent.directory", 0, 0),
        ("command", 0, None, 2, 0), ("answer.write", 0, "command", 0, 0),
        ("turn", 1, None, 0, 1), ("heavy", 1, "turn", 0, 1), ("tool", 1, "turn", 0, 1)]
    assert said["lost"] == 0 and all(began <= job[2] <= said["now_ns"] // 1000 for job in jobs)
    request, write, turned, heavy = jobs[0], jobs[1], jobs[4], jobs[5]
    assert write[4] >= 9_000 > request[4] >= request[6] - 1 >= -1  # writing is no work; each is rounded
    assert turned[6] is None and turned[4] >= heavy[4] >= 9_000 > heavy[6] and heavy[9] != turned[9]


@pytest.mark.parametrize("status, end", [("ok", record.FINISHED), ("cancelled", record.CANCELLED), ("error", record.FAILED),
                                         ("timeout", record.FAILED), ("blocked", record.FAILED)])
def test_a_tool_ends_as_who_ran_it_says(status, end):
    record.record_work("start")
    with record.work_step("tool", call="told after"):
        pass
    record.call_ended("told after", status)
    with record.work_step("tool", call="told before"):  # given up on: its thread still runs and ends later
        record.call_ended("told before", status)
    # MUTATION: let the step's own end win and a tool a person stopped, whose thread came back later, is FINISHED.
    assert [job[7] for job in record.record_work("stop")["jobs"]] == [end, end]


@pytest.mark.parametrize("handed_back, end", [
    (({"final_response": "looked"}, None, False), record.FINISHED), (({"interrupted": True}, None, False), record.CANCELLED),
    (({"failed": True}, None, False), record.FAILED), ((None, {"error": "x"}, False), record.FAILED)])
def test_a_helpers_turn_ends_as_its_result_says(handed_back, end):
    child_run = SimpleNamespace(_ChildRun=type("Run", (), {"await_child": lambda self: handed_back}))
    record._step_around_a_helper(child_run)
    record.record_work("start")
    assert child_run._ChildRun().await_child() == handed_back
    assert [job[7] for job in record.record_work("stop")["jobs"]] == [end]


def test_a_recording_goes_on_when_it_is_started_again():
    def work(name):
        with record.work_step(name):
            pass

    began = record.record_work("start", "aaaaaaaa")["since_ns"]
    work("first")
    assert record.record_work("start", "aaaaaaaa")["since_ns"] == record.record_work("clock", "aaaaaaaa")["since_ns"] == began
    # Another recording's word neither ends this one nor is told that it is kept.
    assert record.record_work("clock", "bbbbbbbb")["since_ns"] is record.record_work("stop", "bbbbbbbb")["since_ns"] is None
    work("second")
    assert record.record_work("stop", "aaaaaaaa")["names"] == ["first", "second"]
    # A program that came later has missed the start: the next word is one.
    assert record.record_work("clock", "aaaaaaaa")["since_ns"] > began
    work("third")
    assert record.record_work("start", "bbbbbbbb")["since_ns"] and record.record_work("stop", "bbbbbbbb")["names"] == []


def test_a_chat_process_that_comes_later_joins_and_one_that_ended_is_said_to_be_gone(monkeypatch):
    chats: dict = {}

    def asked(_home, _verb, params=None, **_):
        return {"now_ns": 1, "since_ns": 1, **chats, "told": params} if chats else None

    monkeypatch.setattr("gateway.control_socket.query_gateway_control", asked)

    def programs(word):
        answer = loaded_report.jobs_record(Path("."), word, "aaaaaaaa")["programs"]
        return [(each["program"], each.get("gone", False)) for each in answer]

    loaded_report.join_the_recording(Path("."))  # nobody records: nobody is told
    assert programs("start") == [("serve", False)]
    chats["life"] = "one"
    loaded_report.join_the_recording(Path("."))
    chats["life"] = "two"
    loaded_report.join_the_recording(Path("."))
    assert programs("stop") == [("serve", False), ("chats", False), ("chats", True)]
    assert programs("stop") == [("serve", False), ("chats", False)]


def test_it_keeps_nothing_unasked_loses_the_oldest_and_ends_by_itself_when_its_recorder_is_gone(monkeypatch):
    record.work_passed("tool", 1.0)
    assert record.work_opened("turn", 1, 1) is None
    record.record_work("start")
    parent = record.work_opened("turn", 1, 1)
    with record.work_inside(parent):
        for _ in range(record.KEPT + 4):
            record.work_passed("tool", 1.0)
    said = record.record_work("stop")
    assert (said["lost"], len(said["jobs"])) == (5, record.KEPT) and said["jobs"][0][5] is None
    # A full list fits in one answer of the chats' process, which carries 512 KB.
    at_most = [999, 2, 10**12, 10**8, 10**8, 5999, 10**8, 2, 2, 999]
    assert len(json.dumps([[*at_most, [99, 99, 99]]] * record.KEPT + [at_most] * (2 * KEPT_LINES + KEPT_SWEEPS))) < 500 * 1024
    record.record_work("start")
    now = time.monotonic()
    monkeypatch.setattr(record.time, "monotonic", lambda: now + record.SILENT_S + 1)
    # MUTATION: drop the silence and it keeps lines for ever.
    assert record.work_opened("turn", 1, 1) is None and record._recording is None

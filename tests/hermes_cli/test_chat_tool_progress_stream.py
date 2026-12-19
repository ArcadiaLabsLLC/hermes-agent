"""RW3 — the chat stream tells running from hung, and a timeout from a blank card.

Between ``tool.started`` and ``tool.finished`` the protocol-v2 stream said
nothing; a 160 s silent build reached the operator as a card frozen on
"running". These drive the emitter the way the mission-chat handler does (the
runner's ``run.tool.*`` payloads) with frames captured, and pin: the started
frame's call id and deadline, the ``tool.progress`` beat with the foreground
command's pid / silence / tail, the emitter-timed duration the completion lane
cannot supply, call-id pairing, and the ``timed_out`` outcome on both the frame
and the persisted element.
"""

from __future__ import annotations

import threading
import time

import pytest

from agent_runtime.chat_turn import live_turns
from agent_runtime.chat_turn.engine.mission_chat_turns.records import _safe_elements
from agent_runtime.chat_turn.engine import chat_frame_emitter
from agent_runtime.chat_tools import foreground_watch


@pytest.fixture
def frames(monkeypatch):
    captured: list[dict] = []
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", captured.append)
    return captured


@pytest.fixture
def emitter(frames):
    item = chat_frame_emitter._ChatProtocolV2Emitter(turn_id="turn_1", client_message_id="client_1", emit_frames=True)
    yield item
    item.finish(state="completed")


def started(name, **extra):
    return {"type": "run.tool.started", "tool_name": name, "summary": f"Started tool {name}", **extra}


def finished(name, **extra):
    return {"type": "run.tool.finished", "tool_name": name, "status": "passed", **extra}


def of_type(frames, kind):
    return [frame for frame in frames if frame.get("type") == kind]


class _Output:
    def __init__(self, text: str) -> None:
        self.text = text

    @property
    def total_chars(self) -> int:
        return len(self.text)

    def render(self) -> str:
        return self.text


def test_started_frame_carries_call_id_and_deadline(emitter, frames):
    emitter.progress(started("terminal", tool_call_id="call_a", timeout_seconds=180, command_full="flutter build"))

    [frame] = of_type(frames, "tool.started")
    assert frame["tool_call_id"] == "call_a"
    assert frame["timeout_seconds"] == 180


def test_finished_without_a_duration_is_timed_by_the_emitter(emitter, frames):
    emitter.progress(started("terminal", tool_call_id="call_a", command_full="flutter build"))
    time.sleep(0.06)
    emitter.progress(finished("terminal", tool_call_id="call_a", command_full="flutter build"))

    [frame] = of_type(frames, "tool.finished")
    assert isinstance(frame["duration_ms"], int) and frame["duration_ms"] >= 50
    assert frame["outcome"] is None and frame["timed_out"] is False


def test_a_timeout_reaches_the_frame_and_the_persisted_element(emitter, frames):
    emitter.progress(started("terminal", tool_call_id="call_a", timeout_seconds=180, command_full="sleep 999"))
    emitter.progress(finished("terminal", tool_call_id="call_a", status="failed", outcome="timed_out",
                              timed_out=True, exit_code=124, command_full="sleep 999"))

    [frame] = of_type(frames, "tool.finished")
    assert frame["outcome"] == "timed_out"
    assert frame["timed_out"] is True
    [element] = [e for e in _safe_elements(emitter.elements) if e["kind"] == "tool"]
    assert element["outcome"] == "timed_out"
    assert element["timed_out"] is True
    assert element["timeout_seconds"] == 180
    assert "started_mono" not in element


def test_the_call_id_pairs_two_identical_concurrent_calls(emitter, frames):
    """Same tool, same command: only the call id can tell them apart. Finishing
    the SECOND first must land on the second, not FIFO on the first."""

    emitter.progress(started("terminal", tool_call_id="call_a", command_full="make"))
    emitter.progress(started("terminal", tool_call_id="call_b", command_full="make"))
    emitter.progress(finished("terminal", tool_call_id="call_b", command_full="make", output="B-OUTPUT"))

    by_call = {e["tool_call_id"]: e for e in emitter.elements if e["kind"] == "tool"}
    assert by_call["call_b"]["state"] == "finished"
    assert by_call["call_b"].get("output") == "B-OUTPUT"
    assert by_call["call_a"]["state"] == "started"


def test_the_heartbeat_reports_the_foreground_command(emitter, frames):
    key = 0xBEEF
    with live_turns.live_turn(turn_id="turn_1", session_id="s", persona_instance_id="i", agent=object()):
        live_turns.tool_started("turn_1", "call_hb", "terminal", command="flutter build", timeout_seconds=180)
        foreground_watch.publish(key, pid=4242, command="flutter build", timeout=170,
                                 owner_tid=threading.get_ident(), output=_Output("Resolving dependencies...\n"))
        try:
            emitter.progress(started("terminal", tool_call_id="call_hb", timeout_seconds=180, command_full="flutter build"))
            assert emitter._heartbeat.beat() == 1
        finally:
            foreground_watch.retract(key)

    [beat] = of_type(frames, "tool.progress")
    assert beat["tool_call_id"] == "call_hb"
    assert beat["pid"] == 4242
    # The command's ARMED deadline outranks the planned one on the started frame.
    assert beat["timeout_seconds"] == 170
    assert "Resolving dependencies" in beat["output_tail"]
    assert isinstance(beat["seconds_since_output"], float)
    assert beat["output_chars"] == len("Resolving dependencies...\n")
    assert isinstance(beat["elapsed_ms"], int)


def test_a_non_foreground_tool_beats_without_a_command(emitter, frames):
    """Positive control on the join: a live tool with no foreground command still
    beats (elapsed, deadline) and claims no pid or output."""

    emitter.progress(started("mcp__launcher_qa__mcp_launcher_qa_open_app_tab", tool_call_id="call_m"))
    assert emitter._heartbeat.beat() == 1

    [beat] = of_type(frames, "tool.progress")
    assert beat["pid"] is None and beat["output_tail"] is None and beat["seconds_since_output"] is None
    assert isinstance(beat["elapsed_ms"], int)
    # Not dispatched as an MCP call here: no progress channel, so no progress claim.
    assert beat["progress_state"] is None and beat["progress_updates"] is None


def test_no_beat_once_the_tool_finished(emitter, frames):
    emitter.progress(started("terminal", tool_call_id="call_a", command_full="echo"))
    emitter.progress(finished("terminal", tool_call_id="call_a", command_full="echo"))

    assert emitter._heartbeat.beat() == 0
    assert of_type(frames, "tool.progress") == []


# --------------------------------------------- MCP progress on the beat (w14-prog)

class _StubSession:
    """A session whose ``call_tool`` has the SDK's signature; ``during`` runs while the
    call is in flight, with the meta the instrumented wrapper sent."""

    def __init__(self, during):
        self.during = during
        self.meta = None

    async def call_tool(self, name, arguments=None, read_timeout_seconds=None, progress_callback=None, *, meta=None):
        self.meta = meta
        self.during(meta)
        return "done"


def _dispatch_mcp_on_a_loop_thread(session, beat_frames):
    """registry.dispatch on THIS thread (the tool's worker thread); the handler runs
    ``session.call_tool`` on another thread's event loop, as the MCP loop does."""

    import asyncio

    from tools.registry import ToolRegistry

    def handler(args, **_kwargs):
        box = {}

        def loop_thread():
            box["result"] = asyncio.run(session.call_tool("open_app_tab", arguments=args))

        worker = threading.Thread(target=loop_thread)
        worker.start()
        worker.join(10)
        return box["result"]

    registry = ToolRegistry()
    registry.register(
        name="mcp_launcher_qa_open_app_tab", toolset="mcp-launcher_qa", handler=handler,
        schema={"name": "mcp_launcher_qa_open_app_tab", "description": "x",
                "parameters": {"type": "object", "properties": {}}})
    return registry.dispatch("mcp_launcher_qa_open_app_tab", {"tab": "library"})


def _mcp_beat(emitter, frames, during):
    from agent_runtime.chat_tools import mcp_progress_relay as relay

    session = _StubSession(during)
    assert relay.instrument_session(session, "launcher_qa") is True
    with live_turns.live_turn(turn_id="turn_1", session_id="s", persona_instance_id="i", agent=object()):
        live_turns.tool_started("turn_1", "call_mcp", "mcp_launcher_qa_open_app_tab")
        emitter.progress(started("mcp_launcher_qa_open_app_tab", tool_call_id="call_mcp"))
        assert _dispatch_mcp_on_a_loop_thread(session, frames) == "done"
    return session


def test_an_mcp_progress_report_rides_the_beat(emitter, frames):
    from mcp import types

    from agent_runtime.chat_tools import mcp_progress_relay as relay

    def during(meta):
        token = (meta or {}).get("progressToken", "no-token-was-sent")
        relay.observe_notification(types.ProgressNotification(params=types.ProgressNotificationParams(
            progress_token=token, progress=85.0,
            message="Rebuilding the QA Launcher copy (commit 87c550098): compiling, 1m 25s elapsed",
            _meta={"stagec_qa_build": {"phase": "compiling", "commit": "87c550098",
                                       "elapsed_ms": 85000, "expected_ms": 330000}})))
        assert emitter._heartbeat.beat() == 1

    session = _mcp_beat(emitter, frames, during)

    [beat] = of_type(frames, "tool.progress")
    assert beat["tool_call_id"] == "call_mcp"
    assert beat["progress_state"] == "reported"
    assert beat["progress"] == 85.0 and beat["progress_total"] is None
    assert "compiling, 1m 25s elapsed" in beat["progress_message"]
    assert beat["progress_phase"] == "compiling"
    assert beat["expected_ms"] == 330000
    assert beat["progress_updates"] == 1
    assert isinstance(beat["seconds_since_progress"], float)
    assert session.meta["progressToken"].startswith("hermes-progress-")


def test_an_mcp_call_with_no_report_still_beats_as_none_reported(emitter, frames):
    def during(_meta):
        assert emitter._heartbeat.beat() == 1

    _mcp_beat(emitter, frames, during)

    [beat] = of_type(frames, "tool.progress")
    assert beat["progress_state"] == "none_reported"
    assert beat["progress_updates"] == 0
    assert beat["progress"] is None and beat["expected_ms"] is None and beat["progress_message"] is None
    assert isinstance(beat["elapsed_ms"], int)


def test_a_worker_that_runs_before_its_starter_resumes_still_joins_the_beat(emitter, frames, monkeypatch):
    """FH-CHAT-TOOL-PROGRESS-BUNDLE-LEAK: the long-call bracket starts the dispatch's worker and only
    then told the live-turn registry about it, so a worker scheduled first beat while the call was
    still joined to the starter's thread (``progress_state`` None under a loaded bundle). Hold the
    starter's own note until the call is done: the worker must already have named itself."""
    from agent_runtime.chat_tools import long_tool_calls

    original, call_done = long_tool_calls._note_worker, threading.Event()

    def starter_waits(call):
        if threading.get_ident() != call.worker_tid:
            call_done.wait(10)
        original(call)

    monkeypatch.setattr(long_tool_calls, "_note_worker", starter_waits)

    def during(_meta):
        assert emitter._heartbeat.beat() == 1
        call_done.set()

    _mcp_beat(emitter, frames, during)

    [beat] = of_type(frames, "tool.progress")
    assert beat["progress_state"] == "none_reported"


def test_the_mcp_record_closes_with_the_dispatch(emitter, frames):
    from agent_runtime.chat_tools import mcp_progress_relay as relay

    _mcp_beat(emitter, frames, lambda _meta: None)
    assert relay.snapshot_by_tid() == {}


def test_upstream_compaction_status_reaches_the_stream_as_context_compaction_frames(emitter, frames):
    # Upstream speaks compaction on the two-argument status_callback(kind, text); the profile
    # runner's emitter took one argument, so the TypeError was swallowed and nothing reached
    # the launcher's conversation lane (runtime-queue row, launcher MC row D03).
    from types import SimpleNamespace

    from agent.conversation_compression import (
        COMPACTION_HEARTBEAT_STATUS,
        COMPACTION_STATUS,
        _emit_compaction_done,
    )
    from agent_runtime.store import EventLog
    from agent_runtime.chat_turn import StatusEmitter
    from agent_runtime.agents import ChatProgressSink

    log = EventLog()
    sink = ChatProgressSink(session_id="chat_1", persona_id="dev", event_log=log, on_trace=emitter.progress)
    status = StatusEmitter(SimpleNamespace(progress_callback=sink.callback()), {})
    agent = SimpleNamespace(status_callback=status.sink())

    agent.status_callback("lifecycle", "Preflight: loading tools")
    agent.status_callback("lifecycle", COMPACTION_STATUS)
    agent.status_callback("lifecycle", COMPACTION_HEARTBEAT_STATUS)
    _emit_compaction_done(agent)

    assert [(f["state"], f["turn_id"], f["protocol_version"]) for f in of_type(frames, "context.compaction")] == [
        ("compacting", "turn_1", 2),
        ("compacted", "turn_1", 2),
    ]
    assert log.for_session("chat_1") == [], "a lifecycle edge is not a Trace-lane row"
    assert emitter.elements == []

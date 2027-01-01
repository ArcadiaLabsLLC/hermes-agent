"""An owner Eternia started looks for nothing Eternia has not, and loses nothing by it."""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import types

import pytest

from agent_runtime.serve.lifecycle import owner_loops
from gateway import run_delivery_queue_watch, session_approval_mode
from hermes_cli.config import read_user_config_raw
from tui_gateway import server
from tests.agent_runtime.session_owner import _Authority, _install, _Model, _neko, in_memory


def _loops(runner) -> set[str]:
    return {task.get_coro().__name__ for task in runner._background_tasks if not task.done()}


def _until(true, seconds=10):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.02)
    return true()


_WAITS = {"_hosted_room_worker_watcher", "_kanban_notifier_watcher", "_handoff_watcher", "_loop_wakeup_watcher",
          "_session_stall_watcher", "_platform_reconnect_watcher", "_poll_loop"}


def _approvals(authority, mode):
    path = authority.home / "config.yaml"
    path.write_text(json.dumps({**read_user_config_raw(path), "approvals": {"mode": mode}}))


def _shown(window):
    frames = [frame.get("params") or {} for frame in window.events]
    return [(frame.get("payload") or {}).get("approval_mode") for frame in frames if frame.get("type") == "session.info"]


#: The gate on what never ends in the chat process (the serve's: ``tests/tooling/test_loaded_code.py``). A new loop or
#: thread fails until its line says why it cannot wait for what it looks for, or end.
_STANDS = {
    "_async_delegation_watcher": "a finished helper's result; its queue wakes nobody yet",
    "_delegation_auto_resume_watcher": "the report a stopped helper owes",
    "orphan-sweep": "a result nobody has in memory any more; no one can tell of it",
    "_drain_control_watcher": "a pause asked for from outside, by a file",
    "planned-stop-watcher": "a stop asked for from outside, by a file; the only way on Windows",
    "runtime_downgrade_watcher": "older code put under it, by a person's hand too",
    "_profile_reconcile_watcher": "a new agent or changed settings; the serve could say so",
    "_session_housekeeping_watcher": "frees what idle chats hold",
    "_cache_edge_watcher": "shortens an idle chat before the provider forgets it",
    "gateway-housekeeping": "a minute's chores", "hermes-gateway-hk": "a minute's chores",
    "gateway-loop-liveness-watchdog": "ends a process that hangs; it cannot say so itself",
    "loop_heartbeat_forever": "proof of life, for that watchdog and other programs",
    "nous-auth-keepalive": "a sign-in that runs out", "nous-guest-handoff": "a guest's move to an account",
    "hermes-periodic-scheduler": "the shared clock: asleep until something is due",
    "runtime-control-pipe": "Windows: asleep until somebody comes to the pipe or the owner stops",
    **dict.fromkeys((
        "gateway-runtime-status-writer", "_monitor", "session-db-token-writer", "hermes-sqlite-store", "active-lease-io",
        "hermes-gateway-metrics", "relay-scope-op", "plugin-stream-hook:on_stream_delta", "asyncio", "hermes-gateway",
        "hermes-gateway_starter"), "waits for work"),
}


def _names(others=()) -> set[str]:
    """``Thread-3 (_monitor)`` is ``_monitor``, ``asyncio_2`` is ``asyncio``. ``others``: the threads that were there before,
    an owner's of an earlier test among them, which bear the same names."""
    return {re.sub(r"^Thread-\d+ \((.+)\)$|[-_]\d+$", r"\1", thread.name) for thread in threading.enumerate()
            if thread not in others}


@pytest.fixture
def eternias_owner(monkeypatch):
    """A real one. Only its start is Eternia's: the turns here are of a chat no agent holds."""
    _install(in_memory(), monkeypatch)
    monkeypatch.setattr(owner_loops, "launcher_spawned", lambda _env: True)
    model = _Model()
    others = set(threading.enumerate())
    authority = _Authority(_neko(model)[0])
    authority.model = model
    yield authority, others
    authority.close()
    model.close()


@pytest.mark.timeout(90)  # a real owner's start, as in its sister files
def test_what_guards_a_person_is_never_held_and_a_window_of_hermes_own_gets_the_loops_it_lives_by(
        eternias_owner, monkeypatch):
    """A real owner (its start takes the seconds)."""
    authority, others = eternias_owner
    runner = authority.held["runner"]
    server._ensure_skin_watcher()  # as the first connection does: the test owner listens on no port
    assert authority.turn("hello").outcome == "completed"
    running = _loops(runner)
    assert not running & _WAITS
    assert running >= {"_async_delegation_watcher", "_delegation_auto_resume_watcher", "_profile_reconcile_watcher",
                       "_session_housekeeping_watcher", "_cache_edge_watcher", "_drain_control_watcher"}
    names = _names(others) - {"run_until_complete"}  # the thread the test's owner runs in
    assert names >= {"planned-stop-watcher", "gateway-loop-liveness-watchdog", "gateway-housekeeping",
                     "nous-guest-handoff", "nous-auth-keepalive"}
    # MUTATION: start one more thread or supervised loop with the owner and it is named here.
    unexplained = (running | names) - set(_STANDS)
    assert not unexplained, f"say in _STANDS why each of these cannot wait or end: {sorted(unexplained)}"
    assert "hosted-room-driver-supervisor" not in names

    # A model that never answers: the turn's own watchdog ends it and tells the chat. ``session_stall_watcher``, which
    # waits, ends nothing; it tells a messenger's chat.
    answers = threading.Event()
    authority.model.script = [{"until": answers}]
    with monkeypatch.context() as short:
        short.setenv("HERMES_AGENT_TIMEOUT", "1")
        hung = authority.turn("are you there?")
    answers.set()
    assert hung.outcome == "failed" and "Agent inactive" in str(hung.events)

    # Nobody watches the disk, and still the next approval and the next list of commands go by what is on it now.
    assert "hermes-change-watcher" not in names
    _approvals(authority, "off")
    assert session_approval_mode.profile_approval_mode(authority.held["authority"]) == "off"
    skill = authority.home / "skills" / "just-added"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: just-added\ndescription: new\n---\nDo it.\n")

    async def a_window_opens_a_chat():
        rpc, transport = await authority.client()
        listed = await rpc("commands.catalog")
        await rpc("client.hello", capabilities={"client": {"name": "hermes-tui", "kind": "tui"}})
        await rpc("session.create", request_id="w", cwd=str(authority.home), source="tui", follow_profile_config=True)
        return listed, transport

    listed, window = authority.run(a_window_opens_a_chat())
    assert "/just-added" in str(listed)
    assert _until(lambda: _loops(runner) >= _WAITS), _WAITS - _loops(runner)
    assert _until(lambda: "hosted-room-driver-supervisor" in {thread.name for thread in threading.enumerate()})
    assert _until(lambda: session_approval_mode._seen)
    _approvals(authority, "manual")
    assert _until(lambda: "manual" in _shown(window)), window.events
    assert authority.turn("and again").outcome == "completed"


@pytest.fixture
def gateway(monkeypatch, tmp_path):
    """``start(sessions_only, eternias)`` starts two loops of a gateway whose loop runs; answers what ran."""
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(owner_loops, "_waiting", None)
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()

    class Runner:
        def _spawn_supervised(self, _coro_factory, name, **_how):
            self.ran.add(name)

        def _start_heartbeat_poller(self):
            self.ran.add("heartbeat")

        def _retain_background_task(self, task):
            self.look = task

    async def homes(_runner):
        return [(None, None)]

    owner_loops.hold_what_eternia_has_not(types.SimpleNamespace(GatewayRunner=Runner, _resolve_handoff_watch_scopes=homes))

    def start(sessions_only=True, eternias=True):
        monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1" if eternias else "")
        runner = Runner()
        runner.ran, runner._sessions_only, runner.look = set(), sessions_only, None

        async def starts():
            runner._spawn_supervised(None, "loop_wakeup_watcher")
            runner._spawn_supervised(None, "async_delegation_watcher")
            runner._start_heartbeat_poller()
            if runner.look:
                await runner.look
            await asyncio.sleep(0)

        asyncio.run_coroutine_threadsafe(starts(), loop).result(20)
        return runner.ran

    yield start
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


_ALL = {"loop_wakeup_watcher", "async_delegation_watcher", "heartbeat"}


@pytest.mark.parametrize("sessions_only, eternias", [(False, True), (True, False)])
def test_every_other_gateway_starts_its_loops_as_before(gateway, sessions_only, eternias):
    assert gateway(sessions_only, eternias) == _ALL


def test_only_a_window_of_hermes_own_starts_the_loops(gateway):
    from agent_runtime.devices import left_waiting
    from agent_runtime.turn_requests import submit_alone
    from tui_gateway.connection_capabilities import apply_client_capabilities

    ran, names = gateway(), []

    async def rpc(method, **params):
        if method == "client.capabilities":
            names.append(params["client"])

    asyncio.run(submit_alone(rpc, submission_id="sched:1", session_id="c", text="look"))
    # A phone, a computer that uses this one's agents, a schedule or another agent's message.
    for client in (left_waiting.device_label("phone"), left_waiting.computer_label("desk"), *names):
        apply_client_capabilities(types.SimpleNamespace(client_identity=None), {"client": client})
    time.sleep(0.1)
    assert len(names) == 1 and ran == {"async_delegation_watcher"}

    apply_client_capabilities(types.SimpleNamespace(client_identity=None), {"client": {"name": "hermes-tui"}})
    assert _until(lambda: ran == _ALL), ran


def _a_loop():
    from hermes_cli.loops import LoopManager

    LoopManager(session_id="a-terminals-chat").set("look at the build", interval_seconds=300)


def _a_heartbeat():
    from hermes_cli.heartbeat import HeartbeatManager

    HeartbeatManager(session_id="a-terminals-chat").set("look at the build", 300)


@pytest.mark.parametrize("save", [_a_loop, _a_heartbeat])
def test_a_loop_a_terminal_saves_is_not_forgotten(gateway, save):
    ran = gateway()
    assert ran == {"async_delegation_watcher"}
    save()
    assert _until(lambda: ran == _ALL), ran


@pytest.mark.parametrize("save", [_a_loop, _a_heartbeat])
def test_a_loop_saved_before_the_start_is_found(gateway, save):
    save()
    ran = gateway()
    assert _until(lambda: ran == _ALL), ran


def test_a_loop_another_program_saves_is_found_within_a_minute(gateway, monkeypatch):
    ran = gateway()
    with monkeypatch.context() as elsewhere:
        elsewhere.setattr(owner_loops, "_start_all", lambda _why: None)
        _a_loop()
    assert ran == {"async_delegation_watcher"}
    ended = threading.Event()
    ended.set()
    run_delivery_queue_watch.wait_for_next_tick(ended, 60, None, None)  # the housekeeping's minute
    assert _until(lambda: ran == _ALL), ran

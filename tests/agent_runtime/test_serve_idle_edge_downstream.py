"""The idle edge and the recovery verb's modes, through their consumer-facing answers."""
import socket
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.serve.lifecycle import serve_idle
from agent_runtime.serve.lifecycle.serve_busy import busy_frame, pump_sends
from agent_runtime.serve.lifecycle.serve_lifecycle import recovery


_CONNECTS = recovery._connect_recovery_owner


def _frame(work=0, held_by=None):
    return {"event": "busy", "work": work, "held_by": held_by}


def test_the_idle_edge_is_one_work_zero_frame():
    """Killing mutation: pump_sends answers (busy, busy), so no idle-edge frame is ever sent."""
    announced, sent = False, []
    for frame in (_frame(1), _frame(1), _frame(), _frame()):
        send, announced = pump_sends(frame, announced)
        sent.append(send)
    assert sent == [True, True, True, False]
    assert announced is False


def _session(pending):
    owner = SimpleNamespace(pending_count=lambda: pending)
    return SimpleNamespace(inflight={}, inflight_lock=threading.RLock(), discussion_owner=owner)


def test_the_idle_edge_waits_for_every_hold(monkeypatch):
    """Killing mutation: drop the discussion check from idle_hold (a discussion round reads idle)."""
    running = set()
    monkeypatch.setitem(sys.modules, "cron.scheduler", SimpleNamespace(get_running_job_ids=lambda: running))

    session = _session(1)
    assert serve_idle.idle_hold(session) is serve_idle.IdleDrainHold.DISCUSSION
    frame = busy_frame(session.inflight, session.inflight_lock, session.discussion_owner, serve_idle.idle_hold(session))
    assert frame["held_by"] == "discussion"
    assert pump_sends(frame, False) == (True, True)

    running.add("x")
    assert serve_idle.idle_hold(session) is serve_idle.IdleDrainHold.CRON_JOB

    running.clear()
    session = _session(0)
    assert serve_idle.idle_hold(session) is None
    assert busy_frame(session.inflight, session.inflight_lock, session.discussion_owner, None)["held_by"] is None


class _Connection:
    def __init__(self, answers):
        self.answers, self.ops, self._last = answers, [], None

    def send(self, message):
        self.ops.append(message["op"])
        self._last = message["op"]

    def read_frame(self):
        answer = self.answers[self._last]
        return answer.pop(0) if isinstance(answer, list) else answer

    def wait_up_to(self, seconds):
        pass

    def close(self):
        pass


@pytest.fixture
def serve(monkeypatch):
    state = SimpleNamespace(alive=False, spawned=[], connection=None)
    target = SimpleNamespace(
        classification="live", source="socket", pid=4242, live=True, boot_id="boot-1",
        payload=lambda: {"pid": 4242, "boot_id": "boot-1"},
    )
    monkeypatch.setattr(recovery, "resolve_socket_target", lambda *a, **k: target)
    monkeypatch.setattr(recovery, "_connect_recovery_owner", lambda *a, **k: state.connection)
    monkeypatch.setattr(recovery, "_verify_recovery_boot", lambda *a, **k: {"service": True, "owner_bound": False})
    monkeypatch.setattr(recovery, "pid_alive", lambda pid: state.alive)
    monkeypatch.setattr(recovery, "prune_stale_serve_instances", lambda root: {"deleted_count": 0})
    monkeypatch.setattr(recovery, "hold_file_lock", lambda *a, **k: nullcontext())
    monkeypatch.setattr(recovery, "_spawn_replacement_serve", lambda *a, **k: state.spawned.append((a, k)))

    def run(mode, answers, *, if_idle=False, timeout=5.0):
        state.connection = _Connection(answers)
        result = recovery.recover_serve(
            Path("/unused"), mode=mode, if_idle=if_idle, expected_boot_id="boot-1", parent_pid=None,
            timeout=timeout, replacement_prefix=(),
        )
        return result, state

    return run


def test_a_busy_serve_refuses_if_idle_naming_its_hold(serve):
    """Killing mutation: _request_drain always sends drain_for_restart, which this serve would accept."""
    result, state = serve("restart", {
        "drain_if_idle": {"event": "drain_deferred", "reason": "busy", "held_by": "cron_job"},
        "drain_for_restart": {"event": "drain_complete"},
    }, if_idle=True)
    assert (result["status"], result["held_by"], result["ok"]) == ("refused", "cron_job", False)
    assert state.spawned == [] and state.connection.ops == ["drain_if_idle"]


def test_an_idle_serve_stops_and_nothing_replaces_it(serve):
    """Killing mutation: mode stop falls through to the replacement spawn."""
    result, state = serve("stop", {"drain_for_restart": {"event": "drain_complete"}})
    assert (result["status"], result["ok"]) == ("stopped", True)
    assert state.spawned == []


def test_a_stop_whose_serve_will_not_exit_says_exit_unconfirmed(serve, monkeypatch):
    """Killing mutation: the unconfirmed exit answers "stopped"."""
    monkeypatch.setattr(recovery, "pid_alive", lambda pid: True)
    result, state = serve("stop", {"drain_for_restart": {"event": "drain_complete"}}, timeout=0.3)
    assert (result["status"], result["ok"]) == ("exit_unconfirmed", False)
    assert state.spawned == []


def test_a_serve_that_does_not_even_greet_is_known_in_seconds(serve, monkeypatch, tmp_path):
    """Halted, its door still takes a connection: the system answers for it. MUTATION: wait for the greeting as long as
    for a running answer's end, and the person waits a minute and a half to hear that it hangs."""
    with socket.create_server(("127.0.0.1", 0)) as halted:
        host, port = halted.getsockname()
        target = SimpleNamespace(classification="live", source="socket", pid=4242, live=True, boot_id="boot-1",
                                 host=host, port=port)
        monkeypatch.setattr(recovery, "resolve_socket_target", lambda *a, **k: target)
        monkeypatch.setattr(recovery, "_connect_recovery_owner", _CONNECTS)
        monkeypatch.setattr(recovery, "read_token", lambda root: "token")
        monkeypatch.setattr(recovery, "GREETS_WITHIN_S", 0.3, raising=False)
        begun = time.monotonic()
        result, state = serve("restart", {}, timeout=4.0)
    assert time.monotonic() - begun < 2
    assert (result["status"], result["reason"]) == ("unavailable", "serve_transport_unavailable")
    assert state.spawned == []


def test_an_answer_that_is_still_finished_keeps_its_time(monkeypatch, tmp_path):
    """It greets at once, and says that it has ended much later than a greeting may take."""
    from agent_runtime.serve.socket.serve_socket import ServeSocketClient

    monkeypatch.setattr(recovery, "GREETS_WITHIN_S", 0.3, raising=False)
    monkeypatch.setattr(recovery, "read_token", lambda root: "token")
    monkeypatch.setattr(ServeSocketClient, "hello",
                        lambda self, **_how: {"event": "hello_ok", "pid": 4242, "boot_id": "boot-1"})
    with socket.create_server(("127.0.0.1", 0)) as door:
        target = SimpleNamespace(host="127.0.0.1", port=door.getsockname()[1], pid=4242, boot_id="boot-1")

        def serves():
            taken, _ = door.accept()
            with taken:
                taken.recv(4096)
                time.sleep(0.8)
                taken.sendall(b'{"event": "drain_complete"}\n')

        threading.Thread(target=serves, daemon=True).start()
        deadline = time.monotonic() + 5
        connection = _CONNECTS(tmp_path, target, deadline)
        try:
            # MUTATION: leave the greeting's short wait on the connection, and this is given up.
            assert recovery._request_drain(connection, "boot-1", deadline, if_idle=False) is None
        finally:
            connection.close()


def test_a_replacement_serve_is_no_chats(monkeypatch):
    started = []
    for name in ("HERMES_SESSION_ID", "HERMES_SESSION_KEY", "HERMES_SESSION_TURN_AUTHORITY", "HERMES_TURN_LINEAGE"):
        monkeypatch.setenv(name, "a-chats")
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr(recovery.subprocess, "Popen", lambda argv, **how: started.append(how["env"]))
    recovery._spawn_replacement_serve(("hermes",), parent_pid=None)
    # MUTATION: start it with ``os.environ`` and this reddens; drop names by their prefix and its setting goes too.
    assert "a-chats" not in started[0].values() and started[0]["HERMES_SESSION_OWNER_CHATS"] == "1"

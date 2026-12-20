"""Fork versions of tests from test_serve_exit_flush.py, rewritten so they neither kill pytest nor need a ``sleep`` binary on Windows."""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from tests.process_scan import children_matching

from tui_gateway import server


@pytest.mark.timeout(60)
def test_ignored_sigint_leaves_terminal_commands_runnable():
    """SIGINT inherited as SIG_IGN (a server started as ``cmd &`` from a non-interactive shell) ends
    nothing, so it must not raise the one-way exit fence: the process lives on and every later
    terminal command would return 'host is exiting' rc 130."""
    # A regression in signal chaining must fail this test, not kill pytest.
    # os.kill(pid, SIGINT) invokes TerminateProcess on Windows; raise_signal
    # delivers SIGINT to the installed Python handler on every supported host.
    probe = textwrap.dedent("""\
        import os
        import signal
        from terminal_backends.local import LocalEnvironment
        from tui_gateway import server

        signal.signal(signal.SIGINT, signal.SIG_IGN)
        assert server.install_exit_flush_signal_handlers() is True
        signal.raise_signal(signal.SIGINT)
        env = LocalEnvironment(cwd=os.getcwd())
        try:
            result = env.execute("echo still-alive", timeout=10)
            assert result["returncode"] == 0, result
            assert "still-alive" in result["output"], result
        finally:
            env.cleanup()
    """)
    repo = Path(server.__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", probe], cwd=repo,
        env={**os.environ, "PYTHONPATH": str(repo)},
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_shutdown_mid_tool_kills_the_command_and_keeps_its_result(monkeypatch, tmp_path):
    """SIGTERM/EOF while a turn's foreground terminal command runs: the shutdown chokepoint must
    end the command's process group (it would outlive the gateway, reparented to init) and the
    turn's tool result must be in the transcript before per-session teardown persists it."""
    import threading

    import psutil

    from terminal_backends.environment_foreground import kill_live_foreground_processes
    from terminal_backends.local import LocalEnvironment
    from tools.context import set_interrupt

    env = LocalEnvironment(cwd=os.getcwd())
    messages = [{"role": "assistant", "tool_calls": [{"id": "call-1"}]}]
    # Identify the actual command by its ready receipt, not a platform-specific
    # process name. Publish atomically so the reader cannot see an empty PID.
    ready = tmp_path / "sleeper.pid"
    child = (
        "import os, time; from pathlib import Path; "
        f"p = Path({ready.as_posix()!r}); "
        "p.with_suffix('.tmp').write_text(str(os.getpid())); "
        "p.with_suffix('.tmp').replace(p); time.sleep(600)"
    )
    command = f"{shlex.quote(sys.executable)} -c {shlex.quote(child)}"

    def turn():
        out = env.execute(command, timeout=600)
        time.sleep(0.2)  # the agent's post-tool bookkeeping before the result lands in history
        messages.append({"role": "tool", "tool_call_id": "call-1", "content": out["output"]})

    run_thread = threading.Thread(target=turn, daemon=True)

    class _Agent:
        _session_messages = messages

        def interrupt(self, message=None):  # the real agent fans this out to its tool threads
            set_interrupt(True, thread_id=run_thread.ident)

    sleeper = None
    at_teardown: list = []
    monkeypatch.setattr(server, "_release_gateway_wake_owner", lambda: None, raising=False)
    monkeypatch.setattr(server, "_flush_sessions_before_exit", lambda budget_s=None: 0)
    monkeypatch.setattr(server, "_close_session_by_id", lambda sid, **kw: at_teardown.append(list(messages)))
    # The join returns as soon as the turn ends; 0.5s is too tight for the kill + bookkeeping under -n 40.
    monkeypatch.setattr(server, "_EXIT_TURN_SETTLE_S", 10.0)
    session = {"agent": _Agent(), "session_key": "sess-mid-tool", "running": True,
               "_run_thread": run_thread, "history_lock": threading.RLock()}
    run_thread.start()
    try:
        deadline = time.monotonic() + 20.0
        while not ready.exists() and run_thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists(), f"test setup: foreground command never became ready: {messages}"
        sleeper = psutil.Process(int(ready.read_text()))
        with server._sessions_lock:
            server._sessions["sess-mid-tool"] = session
        server._shutdown_sessions()
        _gone, alive = psutil.wait_procs([sleeper], timeout=15.0)
        assert not alive, "foreground command survived gateway shutdown"
        assert at_teardown and at_teardown[0][-1].get("tool_call_id") == "call-1", (
            f"teardown persisted a tool_call with no result: {at_teardown}")
    finally:
        with server._sessions_lock:
            server._sessions.pop("sess-mid-tool", None)
        # Includes setup failures, before a sleeper or session was registered.
        kill_live_foreground_processes(now=True)
        if sleeper is not None and sleeper.is_running():
            sleeper.kill()
            sleeper.wait(5.0)
        run_thread.join(5.0)
        set_interrupt(False, thread_id=run_thread.ident)
        env.cleanup()


@pytest.mark.platforms("posix")
def test_sigterm_grace_hard_exit_kills_a_sigterm_ignoring_command(monkeypatch):
    """The SIGTERM path os._exit()s after a ~1s grace, while the graceful foreground kill runs after a
    flush of up to 5s and then waits 1s between TERM and KILL. The grace timer's exit must SIGKILL the
    tree itself, at once, or a command that ignores SIGTERM survives, reparented to init."""
    import threading

    import psutil

    from terminal_backends.environment_foreground import kill_live_foreground_processes
    from terminal_backends.local import LocalEnvironment
    from tui_gateway import entry

    env = LocalEnvironment(cwd=os.getcwd())
    run_thread = threading.Thread(
        target=lambda: env.execute("trap '' TERM; sleep 3522", timeout=600), daemon=True)
    sleeper = None
    exits: list = []
    monkeypatch.setattr(entry.os, "_exit", exits.append)
    run_thread.start()
    try:
        deadline = time.monotonic() + 20.0
        while sleeper is None and time.monotonic() < deadline:
            sleeper = next(iter(children_matching(
                os.getpid(), lambda p: p.name() == "sleep" and "3522" in p.cmdline(), recursive=True)), None)
            time.sleep(0.05)
        assert sleeper is not None, "test setup: foreground sleep never started"
        t0 = time.monotonic()
        entry._hard_exit()
        elapsed = time.monotonic() - t0
        _gone, alive = psutil.wait_procs([sleeper], timeout=5.0)
        assert not alive, "SIGTERM-ignoring foreground command survived the hard exit"
        assert exits == [0] and elapsed < 0.9, f"hard exit waited {elapsed:.2f}s (a TERM grace) first"
    finally:
        kill_live_foreground_processes(now=True)
        run_thread.join(5.0)
        env.cleanup()

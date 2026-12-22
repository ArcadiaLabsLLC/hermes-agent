"""Real CLI serve recovery. Kill the owner process alone, with no cleanup hook."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from agent_runtime.serve import OwnerHold
from agent_runtime.serve import read_serve_ended
from agent_runtime.install_roots import ProcessProbe, list_serve_instances
from agent_runtime.serve import prune_stale_serve_instances, register_serve_instance
from agent_runtime.serve.registry import prune as prune_module
from agent_runtime.serve_process.handle_message import MessageHandling
from hermes_cli.harness_parts.serve_recover_command import _replacement_prefix
from tests.waiting import wait_until


CLI = [sys.executable, "-m", "hermes_cli.main", "harness", "serve"]


def test_source_replacement_launches_the_running_checkout_from_another_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    command = [*_replacement_prefix(), "--version"]
    check = subprocess.run(command, capture_output=True, text=True, timeout=45)
    assert check.returncode == 0, check.stderr
    assert command[1:3] == ["-I", "-c"]
    assert "import hermes_bootstrap" in command[3]


def test_recovery_prune_spares_a_replacement_registration(tmp_path, monkeypatch):
    pid = 12345
    probe = ProcessProbe(alive=lambda _: False, start_time=lambda _: 11,
                         cmdline=lambda _: "hermes harness serve")
    old = register_serve_instance(tmp_path, pid=pid, boot_id="old", probe=probe)
    scan = prune_module.list_serve_instances

    def replace_after_scan(*args, **kwargs):
        rows = scan(*args, **kwargs)
        register_serve_instance(tmp_path, pid=pid, boot_id="replacement", probe=probe)
        return rows

    monkeypatch.setattr(prune_module, "list_serve_instances", replace_after_scan)
    result = prune_stale_serve_instances(tmp_path, probe=probe)
    assert result["deleted_count"] == 0
    assert json.loads(Path(old.path).read_text(encoding="utf-8"))["boot_id"] == "replacement"


def test_restart_refuses_an_admitted_chat_turn_before_claiming_drain():
    session = SimpleNamespace(boot_id="boot", inflight_lock=threading.Lock(),
                              drain_state=None, owner_hold=OwnerHold(), inflight={"turn": SimpleNamespace(is_chat_turn=True)},
                              drain_deadline_seconds=30, drain_socket_minimum_deadline_seconds=30)
    session._request_drain = MessageHandling._request_drain.__get__(session)
    session._defer = MessageHandling._defer.__get__(session)
    frames = []
    MessageHandling._op_drain_for_restart(session, {"boot_id": "boot", "id": "restart"},
                                          SimpleNamespace(emit=frames.append), None)
    assert frames == [{"event": "drain_deferred", "id": "restart", "reason": "busy", "held_by": "chat_turn"}]
    assert session.drain_state is None


@pytest.fixture
def local_serve(tmp_path):
    root = tmp_path / "runtime"
    home = str(tmp_path / "home")
    env = {**os.environ, "HERMES_AGENT_RUNTIME_ROOT": str(root),
           "HERMES_HOME": home, "HERMES_HEAD_HOME": home, "HOME": home, "USERPROFILE": home,
           "APPDATA": home, "LOCALAPPDATA": home, "XDG_CONFIG_HOME": home}
    for key in ("HERMES_NAMESPACE", "HERMES_PROFILE", "HERMES_ROOT", "HERMES_BOOTSTRAP_HINT"):
        env.pop(key, None)
    processes = []
    with (tmp_path / "serve.log").open("wb") as log:
        def start(*args, argv=CLI):
            detach = ({"creationflags": subprocess.DETACHED_PROCESS} if os.name == "nt"
                      else {"start_new_session": True})
            child = subprocess.Popen([*argv, *args], env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, **detach)
            processes.append(child)
            return child

        def recover(*args):
            result = subprocess.run(
                [*CLI, "recover", "--json", "--timeout", "35", *args], env=env,
                capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
            assert result.stdout, result.stderr
            return json.loads(result.stdout)

        try:
            yield root, start, recover
        finally:
            for row in list_serve_instances(root):
                if row["classification"] == "live":
                    process = psutil.Process(row["pid"])
                    process.kill()
                    process.wait(timeout=15)
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=15)


def _visible(root: Path):
    rows = list_serve_instances(root)
    return next((row for row in rows if row["classification"] == "live" and row.get("port")), None)


# Real detached CLI processes are necessary to exercise TerminateProcess.
# The fixture isolates their root, profile, and platform-default config.
@pytest.mark.live_system_guard_bypass
def test_hard_owner_death_ends_bound_detached_serve(local_serve, tmp_path):
    root, start, recover = local_serve
    owner = start("-c", "import time; time.sleep(180)", argv=[sys.executable])
    mcp_pid = tmp_path / "mcp.pid"
    mcp_server = tmp_path / "fixture_mcp.py"
    mcp_server.write_text(
        "import json, os, sys, time\nfrom pathlib import Path\n"
        "for line in sys.stdin:\n"
        "    request = json.loads(line)\n"
        "    if 'id' not in request:\n"
        "        continue\n"
        "    result = {'tools': []}\n"
        "    if request['method'] == 'initialize':\n"
        "        result = {'protocolVersion': request['params']['protocolVersion'],\n"
        "                  'capabilities': {'tools': {}},\n"
        "                  'serverInfo': {'name': 'lifetime-fixture', 'version': '1'}}\n"
        "    print(json.dumps({'jsonrpc': '2.0', 'id': request['id'], 'result': result}), flush=True)\n"
        "    if request['method'] == 'tools/list':\n"
        f"        Path({str(mcp_pid)!r}).write_text(str(os.getpid()))\n"
        "time.sleep(180)\n",
        encoding="utf-8",
    )
    # Use the actual Hermes MCP transport inside the serve, without needing a
    # model call or a user's profile declaration to trigger a connection.
    script = (
        "import runpy, sys; from agent_runtime.serve_process.session import ServeSession; "
        "from tools.mcp.manager import register_mcp_servers; "
        "original = ServeSession._serve_until_eof\n"
        "def serve(session):\n"
        "    register_mcp_servers({'lifetime-fixture': {'command': sys.executable, "
        f"'args': [{str(mcp_server)!r}]}}}});\n"
        "    return original(session)\n"
        "ServeSession._serve_until_eof = serve; sys.argv = ['hermes', *sys.argv[1:]]; "
        "runpy.run_module('hermes_cli.main', run_name='__main__')"
    )
    start("harness", "serve", "--ndjson", "--service", "--parent-pid", str(owner.pid),
          argv=[sys.executable, "-c", script])
    wait_until(lambda: _visible(root), timeout=60)
    live = recover()
    assert live["status"] == "running", live
    old = psutil.Process(live["target"]["pid"])
    wait_until(mcp_pid.exists, timeout=30)
    child = psutil.Process(int(mcp_pid.read_text()))
    # On Windows Popen.kill calls TerminateProcess; on POSIX it sends SIGKILL.
    try:
        owner.kill()
        owner.wait(timeout=15)
        old.wait(timeout=18)
        child.wait(timeout=15)
        assert read_serve_ended(root, old.pid)["reason"] == "parent_exited"
        assert recover()["status"] == "no_session"
        assert list_serve_instances(root) == []
    finally:
        if child.is_running():
            child.kill()
            child.wait(timeout=15)


# Stall the real CLI serve after it arms ownership but before it can publish.
@pytest.mark.live_system_guard_bypass
def test_hard_owner_death_during_boot_cannot_leave_a_serve(local_serve, tmp_path):
    root, start, recover = local_serve
    owner = start("-c", "import time; time.sleep(180)", argv=[sys.executable])
    waiting = tmp_path / "before-ready"
    script = (
        "from pathlib import Path; import runpy, sys, threading; "
        "from agent_runtime.serve_process.session import ServeSession; "
        f"ServeSession._boot_prelude = lambda self: (Path({str(waiting)!r}).touch(), "
        "threading.Event().wait(180)); "
        "sys.argv = ['hermes', *sys.argv[1:]]; runpy.run_module('hermes_cli.main', run_name='__main__')"
    )
    serve = start("harness", "serve", "--ndjson", "--service", "--parent-pid", str(owner.pid),
                  argv=[sys.executable, "-c", script])
    wait_until(waiting.exists, timeout=45)
    owner.kill()
    owner.wait(timeout=15)
    serve.wait(timeout=10)
    assert recover()["status"] == "no_session"
    assert list_serve_instances(root) == []


# The coordinator may create a new detached CLI process in the fixture root.
@pytest.mark.live_system_guard_bypass
def test_durable_serve_survives_and_restart_waits_for_a_different_boot(local_serve):
    root, start, recover = local_serve
    start("--ndjson", "--service")
    wait_until(lambda: _visible(root), timeout=60)
    first = recover()
    assert first["status"] == "running", first
    boot = first["target"]["boot_id"]
    restarted = recover("--restart", "--expected-boot-id", boot)
    assert restarted["status"] == "restarted", restarted
    assert restarted["previous_boot_id"] == boot
    new_boot = restarted["target"]["boot_id"]
    assert new_boot != boot
    replay = recover("--restart", "--expected-boot-id", boot)
    assert (replay["status"], replay["reason"]) == ("refused", "boot_changed")
    assert recover()["target"]["boot_id"] == new_boot
    # Hard death of Hermes itself leaves unregister to the next reconciliation.
    runtime = psutil.Process(restarted["target"]["pid"])
    runtime.kill()
    runtime.wait(timeout=15)
    report = recover()
    assert report["status"] == "no_session", report
    assert report["pruned"] == 1
    assert list_serve_instances(root) == []

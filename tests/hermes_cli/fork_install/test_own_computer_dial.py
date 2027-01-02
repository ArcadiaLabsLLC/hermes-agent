"""On Windows a program of this computer that is gone is told in a blink, by whatever Hermes dials with."""

from __future__ import annotations

import asyncio
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import hermes_bootstrap
import pytest

from agent_runtime.vocabulary import function_in
from hermes_cli.fork_install import own_computer_dial

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def on_windows(monkeypatch):
    monkeypatch.setattr(own_computer_dial, "_SAYS_NO_LATE", True)


@pytest.fixture
def silent_port():
    """Takes no call and refuses none, as a closed port of Windows for two seconds: its queue is full."""

    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(0)
        held = []
        for _ in range(4):
            sock = socket.socket()
            sock.setblocking(False)
            sock.connect_ex(server.getsockname())
            held.append(sock)
        time.sleep(0.02)
        yield server.getsockname()[1]
        for sock in held:
            sock.close()


def _dial_async(port):
    async def dial():
        await asyncio.open_connection("127.0.0.1", port)

    asyncio.run(dial())


@pytest.mark.parametrize("dial", [
    lambda port: socket.create_connection(("127.0.0.1", port), timeout=1.5),
    lambda port: urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1.5),
    _dial_async,
], ids=["socket", "urllib", "asyncio"])
def test_gone_is_said_soon(silent_port, dial):
    started = time.monotonic()
    with pytest.raises(OSError, match="nobody listens"):
        dial(silent_port)
    assert time.monotonic() - started < 0.6


def test_asyncio_hears_localhost_refuse(monkeypatch):
    """Both its addresses are silent, and asyncio puts unlike errors together into one that is no refusal."""

    async def never(_loop, _sock, _address):
        await asyncio.sleep(60)

    both = [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 9, 0, 0)), (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 9))]
    monkeypatch.setattr(asyncio.selector_events.BaseSelectorEventLoop, "sock_connect", own_computer_dial._connects_soon(never))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: both)

    async def dial():
        await asyncio.open_connection("localhost", 9)

    # MUTATION: name the address in _nobody's text and a plain OSError comes out.
    with pytest.raises(ConnectionRefusedError):
        asyncio.run(dial())


def test_a_program_that_listens_is_reached_and_may_think():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(8)
        port = server.getsockname()[1]
        for host in ("127.0.0.1", "localhost"):
            with socket.create_connection((host, port), timeout=7) as sock:
                # MUTATION: leave the call's own limit on the socket and a slow answer is cut off.
                assert (sock.gettimeout(), sock.getpeername()) == (7, ("127.0.0.1", port))

        async def stalled():
            loop = asyncio.get_running_loop()
            loop.call_soon(time.sleep, 0.3)  # a busy loop is not a closed port
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()

        asyncio.run(stalled())


def test_other_computers_and_other_systems_keep_their_limits(monkeypatch):
    asked = []
    dial = own_computer_dial._dials_soon(lambda *args, **kwargs: asked.append(args))
    for host in ("192.168.1.20", "example.test", "::ffff:8.8.8.8"):
        dial((host, 1), 9)
    monkeypatch.setattr(own_computer_dial, "_SAYS_NO_LATE", False)
    dial(("127.0.0.1", 1), 9)
    assert [args[1] for args in asked] == [9, 9, 9, 9]


def test_a_start_loads_nothing_for_it():
    # MUTATION: import asyncio at the top of own_computer_dial and every Hermes process loads it.
    ask = "import sys, hermes_cli.fork_install.own_computer_dial; print({'asyncio', 'ipaddress'} & set(sys.modules))"
    assert subprocess.run([sys.executable, "-c", ask], cwd=ROOT, capture_output=True, text=True, check=True,
                          timeout=20).stdout == "set()\n"


def test_our_code_dials_through_it():
    """A raw ``connect`` to this computer goes past the limit."""

    # MUTATION: unhold the row, or write sock.connect(("127.0.0.1", ...)) in a file of ours, and this names it.
    assert function_in(hermes_bootstrap, "_happy_eyeballs_create_connection")[2].asks_for_shipped
    found = subprocess.run(
        ["git", "grep", "-lE", r"""\.connect(_ex)?\(\([ ]*["'](127\.|localhost|::1)""", "--", "*.py", ":!tests", ":!evals"],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20).stdout.split()
    # Upstream's two: one look at a fixed port in `hermes status`, and raft's before it listens, a second at most.
    assert sorted(found) == ["hermes_cli/status.py", "plugins/platforms/raft/adapter.py"]

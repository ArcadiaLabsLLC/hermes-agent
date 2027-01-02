"""How long a dial of this computer may take on Windows, for everything Hermes dials with.

Where nobody listens, Windows tries again for two seconds before it says so, and four for ``localhost``, whose newer
address it tries first (measured 2 January 2027). Linux and Mac say it at once. A look whether a local model, a browser
or another Hermes is up met that at each try, and a loop that waits for one saw it that much later.

A program that listens is through within milliseconds, however busy it is, for the system takes the call. So only the
call is limited, never the answer, and only to this computer. ``shipped_plugins`` puts this around the two places every
call goes through: ``hermes_bootstrap``'s own (``socket.create_connection``, urllib, requests, httpx) and asyncio's.
A raw ``socket.connect`` goes through neither: write ``socket.create_connection``.
"""

from __future__ import annotations

import errno
import os
import select
import socket
import sys
from contextlib import suppress

OWN_COMPUTER_DIAL_S = 0.25
_SAYS_NO_LATE = sys.platform == "win32"


def _own_addresses(host: object) -> tuple[str, ...]:
    """The addresses of *host* when it is this computer, and where Windows is slow to say no; else none."""

    if not _SAYS_NO_LATE or not isinstance(host, str):
        return ()
    if host.lower() == "localhost":
        return ("127.0.0.1", "::1")
    if not host.startswith("127.") and ":" not in host:
        return ()
    import ipaddress  # asyncio and this one at their first use: every start loads this file

    try:
        return (host,) if ipaddress.ip_address(host).is_loopback else ()
    except ValueError:
        return ()


def _nobody(port: int) -> ConnectionRefusedError:
    # No address in it: asyncio hands on a refusal by both addresses of ``localhost`` only when both read the same.
    return ConnectionRefusedError(errno.ECONNREFUSED,
                                  f"{os.strerror(errno.ECONNREFUSED)}: nobody listens on port {port} of this computer")


def _dialled(host: str, port: int, limit: float) -> socket.socket | None:
    sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setblocking(False)
        sock.connect_ex((host, port))
        # The system's clock, not ours: a thread kept waiting meanwhile still finds a call that was taken.
        _, taken, refused = select.select([], [sock], [sock], limit)
        if taken and not refused and sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0:
            return sock
    except OSError:  # no such address on this computer
        pass
    except BaseException:
        sock.close()
        raise
    sock.close()
    return None


def _dials_soon(dial):
    def connection(address, timeout, source_address=None, socket_options=()):
        hosts = () if source_address else _own_addresses(address[0])
        if not hosts:
            return dial(address, timeout, source_address=source_address, socket_options=socket_options)
        # MUTATION: give the whole timeout and test_gone_is_said_soon is over its time.
        limit = OWN_COMPUTER_DIAL_S if timeout is None else min(max(timeout, 0.0), OWN_COMPUTER_DIAL_S)
        for host in hosts:
            sock = _dialled(host, int(address[1]), limit)
            if sock is not None:
                sock.settimeout(timeout)
                for option in (*(socket_options or ()), (socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)):
                    sock.setsockopt(*option)
                return sock
        raise _nobody(address[1])

    return connection


def _connects_soon(connect):
    import asyncio  # its own module asks: it is loaded

    async def sock_connect(loop, sock, address):
        if not isinstance(address, tuple) or sock.type != socket.SOCK_STREAM or not _own_addresses(address[0]):
            return await connect(loop, sock, address)
        call = loop.create_task(connect(loop, sock, address))
        try:
            # Not wait_for: after a stall of the loop it drops a call that was taken meanwhile.
            await asyncio.wait({call}, timeout=OWN_COMPUTER_DIAL_S)
            if call.done():
                with suppress(ConnectionRefusedError):
                    return call.result()
        finally:
            if not call.done():  # off the socket before the caller closes it
                call.cancel()
                await asyncio.wait({call})
        raise _nobody(address[1])

    return sock_connect


HELD = (
    ("hermes_bootstrap", "_happy_eyeballs_create_connection", _dials_soon),
    ("asyncio.selector_events", "BaseSelectorEventLoop.sock_connect", _connects_soon),
    ("asyncio.proactor_events", "BaseProactorEventLoop.sock_connect", _connects_soon),
)

"""Upstream's session authority on a thread of the serve that Eternia talks to: one program, on a desktop and a phone.

On a desktop its chats dial the sessions-only gateway over ``/api/ws`` (``runtime.gateway.attach``), as a terminal's
``hermes`` does: :func:`desktop_authority`, with upstream's real listener, lock and control socket.

A phone serves no one over a port, so there the app is its client over the embedded engine's own pipe: one line
``{"gw": <hermes-gateway-v1 frame>}`` each way (Eternia's ``GatewayPipeTransport``), beside the serve's own lines.
Upstream's own socket handler (``tui_gateway.ws.handle_ws``) serves the pipe, so its lanes, replay, plugin RPCs and
events are the desktop's; the app is the host owner, as Eternia's desktop ticket is, and one connection runs every
agent of the store.

A computer the phone granted chats through the same gateway: its connection's relay (``gateway_relay``) holds an
:class:`OwnerLink` here where a computer's relay holds a socket to its owner, and the serve's own senders call it
in-process (``turn_requests.AuthorityClient``). They find it by ``store.owner_in_this_process``.

A phone's first chat line starts it (owner 2026-12-21: when the AI page opens), so an app nobody chats in pays nothing.
While it starts, lines wait in order. If it cannot start or ends, every unanswered line is refused with its reason and
the next one starts it again. A connection the handler closes is reopened after a short, growing wait: the app sees a
new ``gateway.ready`` and resumes its chats, as after a dropped socket. After a few closes in a row that answered
nothing the authority ends instead, with its waiting lines refused.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import os
import queue
import tempfile
import threading
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import function_in, start_ends_in, start_goes_first, start_serve_thread
from hermes_constants import SCRATCH_DIR_MARKER_ENV, SCRATCH_TMP_ENV_VARS, apply_scratch_tmp_env

__layer__ = "lanes"
__all__ = ["EmbeddedAuthority", "OwnerLink", "desktop_authority", "is_authority_line"]

logger = logging.getLogger(__name__)

#: Seconds before a connection the handler closed is opened again, for each close in a row that answered nothing;
#: past the last one the authority ends.
REOPEN_AFTER = (0.5, 1.0, 2.0)
#: Seconds a call waits for the gateway to start: a slow phone's first start, and well past it.
START_WITHIN = 180.0
#: On a desktop: seconds before the next try while another owner of the root starts, or has left and not ended yet.
TRY_AGAIN_AFTER = (1.0, 2.0, 4.0, 8.0)
#: Lines a computer may leave unread before its link ends.
_UNREAD = 10_000


def is_authority_line(line: str) -> bool:
    return line.startswith('{"gw"')


class _PipeSocket:
    """One client's lines as the WebSocket ``handle_ws`` serves."""

    client = app = None

    def __init__(self, receive: Callable[[], Any], write_line: Callable[[str], Any]) -> None:
        self.scope: dict[str, Any] = {}
        self._receive, self._write_line, self._closed = receive, write_line, asyncio.Event()
        self.app_gone = self.answered = False

    async def accept(self) -> None:
        return None

    async def receive_text(self) -> str:
        frame, closed = asyncio.ensure_future(self._receive()), asyncio.ensure_future(self._closed.wait())
        try:
            await asyncio.wait({frame, closed}, return_when=asyncio.FIRST_COMPLETED)
            if frame.done():
                return frame.result()
            raise ConnectionError("the authority closed this connection")
        finally:
            frame.cancel()
            closed.cancel()

    async def send_text(self, text: str) -> None:
        try:
            self._write_line(text)
            self.answered = self.answered or json.loads(text).get("id") is not None
        except Exception:
            self.app_gone = True
            raise

    async def close(self, code: int = 1000) -> None:
        self._closed.set()


class OwnerLink:
    """One more client of the app's gateway, for a relay's threads: :meth:`send` a line, iterate the owner's, until
    either side closes."""

    def __init__(self, runner: Any, loop: asyncio.AbstractEventLoop, subject: str) -> None:
        self._loop, self._in, self._out = loop, asyncio.Queue(), queue.SimpleQueue()
        self._task = asyncio.run_coroutine_threadsafe(self._serve(runner, subject), loop)

    async def _serve(self, runner: Any, subject: str) -> None:
        try:
            await _serve_client(runner, subject, _PipeSocket(self._in.get, self._put))
        finally:
            self._put(None)

    def _put(self, line: str | None) -> None:
        if line is not None and self._out.qsize() > _UNREAD:  # as a stalled socket's; the turns go on
            raise ConnectionError("the computer reads nothing")
        self._out.put(line)

    def send(self, line: str) -> None:
        self._loop.call_soon_threadsafe(self._in.put_nowait, line)

    def __iter__(self) -> Iterator[str]:
        while (line := self._out.get()) is not None:
            yield line

    def close(self) -> None:
        self._task.cancel()


async def _serve_client(runner: Any, subject: str, socket: _PipeSocket) -> None:
    """Upstream's own handler over ``socket`` as a native client whose ticket names ``subject``."""

    from gateway.runtime_bootstrap import TicketStore
    from gateway.session_authorities import owner_scope
    from tui_gateway.ws import handle_ws

    launch = runner.session_authorities.launch
    # The grant a native client's ticket carries. MUTATION: drop its capabilities and the person at the phone is a
    # stranger to every rule about who sent a message (test_a_chat_runs_on_the_pipe reddens).
    tickets, bound = TicketStore(launch.instance_id, frozenset({launch.profile_id})), launch.profile_id
    grant = tickets.redeem(tickets.mint(profile_id=bound, subject=subject, purpose="interactive", scope="host"),
                           profile_id=bound, purpose="interactive")
    socket.scope = {"hermes.session_authority": launch}
    with owner_scope(launch):
        await handle_ws(socket, operator=True, auth_identity={
            "user_id": grant["subject"], "provider": "local", "profile_id": bound, "native_bootstrap": True,
            "instance_id": grant["instance_id"], "capabilities": grant["capabilities"],
            "profile_scope": grant["scope"]})


CLOSED = "the app's link to its chats is closed"


class EmbeddedAuthority:
    """This program's one session authority: :meth:`start` it, or :meth:`send` a phone app's lines from any thread, the
    first one starts it. ``prepare(on_ready)`` fits upstream to the place before it is loaded; ``write_line`` None: no app
    is on a pipe."""

    def __init__(self, write_line: Callable[[str], None] | None, prepare: Callable[[Callable[[Any], None]], None],
                 phone_account_scope: Callable[[], str | None] | None = None) -> None:
        self._write_line, self._prepare, self.phone_account_scope = write_line, prepare, phone_account_scope
        self._lock = threading.Lock()
        self._waiting: deque[str] = deque()  # frames read off the pipe and not yet handed to the handler
        self._running = self._closed = False
        self._wake: Callable[[], None] | None = None  # set while the gateway's loop reads
        self._stop: Callable[[], None] | None = None
        self._gateway: Future[tuple[Any, asyncio.AbstractEventLoop]] = Future()  # of the run that goes on, if one does
        self.thread: threading.Thread | None = None

    def send(self, line: str) -> None:
        frame = json.dumps(json.loads(line)["gw"])
        with self._lock:
            if not self._closed:
                self._waiting.append(frame)
                self._ensure_running()
                if self._wake is not None:
                    self._wake()
                return
        self._refuse(frame, CLOSED)

    def _ensure_running(self) -> None:
        if not self._running:
            self._running, self._gateway = True, Future()
            start_goes_first()
            self.thread = start_serve_thread(self._run, name="hermes-embedded-authority")

    def running(self) -> tuple[Any, asyncio.AbstractEventLoop] | None:
        gateway = self._gateway
        return gateway.result() if gateway.done() and gateway.exception() is None and self._running else None

    def begin(self) -> None:
        """Start it, if it does not run, and wait for nothing."""
        with self._lock:
            if not self._closed:
                self._ensure_running()

    def start(self) -> tuple[Any, asyncio.AbstractEventLoop]:
        from hermes_cli.gateway_client import GatewayUnavailableError

        with self._lock:
            if self._closed:
                raise GatewayUnavailableError(CLOSED, "inaccessible", "authority_unavailable")
            self._ensure_running()
            gateway = self._gateway
        try:
            return gateway.result(START_WITHIN)
        except Exception as exc:
            raise GatewayUnavailableError(f"the chat engine did not start: {exc}", "inaccessible",
                                          getattr(exc, "reason", "deadline")) from exc

    def dial(self, subject: str) -> OwnerLink:
        return OwnerLink(*self.start(), subject)

    def close(self, within: float = 0.0) -> None:
        """The pipe or the serve ended: stop the gateway cleanly, if one runs, for good. Waits at most ``within`` seconds.

        The pipe ends when its account signs out, so a caller that still holds this must not wake that account's queue.
        MUTATION: leave it open and test_a_chat_runs_on_the_pipe reads an answer after the close."""
        with self._lock:
            self._closed = True
            if self._stop is not None:
                self._stop()
        if within and self.thread is not None:
            self.thread.join(within)

    def _run(self) -> None:
        from hermes_constants import get_default_hermes_root, set_hermes_home_override

        # A gateway serves the store's other agents only from the root home, where a desktop's owner is started too. The
        # process's own home is its first agent's, so this thread alone, and every task and thread of its, runs there.
        # MUTATION: start it in the process's home and test_every_agent_of_the_account finds the first agent alone.
        set_hermes_home_override(get_default_hermes_root())
        reason, refused, other = "the chat engine stopped", None, None
        try:
            asyncio.run(self._serve_gateway())
        except BaseException as exc:  # health: allow BLE001 -- the thread's boundary: logged, and every waiting call answered
            # A refusal says it all, and every request of an agent asks again.
            logger.error("the embedded session authority ended: %s", exc, exc_info=getattr(exc, "other", None) is None)
            reason, refused = f"the chat engine could not run: {type(exc).__name__}: {exc}", getattr(exc, "reason", None)
            other = getattr(exc, "other", None)
        start_ends_in(0)  # one that was refused has no chat to wait for
        with self._lock:
            self._running, self._wake, self._stop = False, None, None
            unanswered, self._waiting = self._waiting, deque()
            if not self._gateway.done():
                failed = RuntimeError(reason)
                failed.reason, failed.other = refused or "authority_unavailable", other
                self._gateway.set_exception(failed)
        for frame in unanswered:
            self._refuse(frame, reason)

    def _refuse(self, frame: str, reason: str) -> None:
        request = json.loads(frame)
        if isinstance(request, dict) and request.get("id") is not None and request.get("method"):
            error = {"code": -32000, "message": reason, "data": {"reason": "authority_unavailable"}}
            self._write_line(json.dumps({"gw": {"jsonrpc": "2.0", "id": request["id"], "error": error}}))

    async def _serve_gateway(self) -> None:
        from agent_runtime.serve import missing_in_this_process
        from hermes_constants import get_default_hermes_root

        # Upstream gives up with a word and no exception when another gateway holds the root's lock.
        # MUTATION: try once and test_a_terminals_hermes_that_starts_in_the_same_moment_is_looked_at_again is told that no chats run.
        for wait in (*(TRY_AGAIN_AFTER if self._write_line is None else ()), None):
            ready: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
            self._prepare(ready.set_result)
            from gateway.run_bootstrap import start_gateway

            # Quiet: a serve's stderr is Eternia's.
            # ``idle_exit``: the line Eternia dials is loaded before the gateway says it is ready.
            gateway = asyncio.create_task(start_gateway(
                sessions_only=True, verbosity=None, idle_exit=self._write_line is None))
            await asyncio.wait({gateway, ready}, return_when=asyncio.FIRST_COMPLETED)
            if ready.done():
                break
            if wait is None or self._closed:
                raise RuntimeError(f"the gateway did not start: {gateway.result()}")
            logger.warning("the chats did not start (%s); trying again in %ss", gateway.result(), wait)
            await asyncio.sleep(wait)
        runner = ready.result()
        if (missing := missing_in_this_process(get_default_hermes_root())) is not None:
            await runner.stop()
            await gateway
            raise RuntimeError(f"it started without a part of Eternia ({missing})")
        pipe = asyncio.create_task(self._serve_pipe(runner))
        loop = asyncio.get_running_loop()
        with self._lock:
            self._stop = lambda: loop.call_soon_threadsafe(pipe.cancel)
            if self._closed:  # while it started
                pipe.cancel()
        try:
            await asyncio.wait({gateway, pipe}, return_when=asyncio.FIRST_COMPLETED)
            if pipe.done():
                await runner.stop()
            await gateway
        finally:
            pipe.cancel()
        if pipe.done() and not pipe.cancelled():
            pipe.result()  # a pipe that failed, not one that was closed

    async def _serve_pipe(self, runner: Any) -> None:
        from gateway.owner_identity import host_owner_subject

        loop, arrived = asyncio.get_running_loop(), asyncio.Event()
        with self._lock:
            self._wake = lambda: loop.call_soon_threadsafe(arrived.set)
            self._gateway.set_result((runner, loop))
        if self._write_line is None:
            return await asyncio.Event().wait()  # until it is closed

        async def receive() -> str:
            while True:
                arrived.clear()
                with self._lock:
                    if self._waiting:
                        return self._waiting.popleft()
                await arrived.wait()

        unanswered = 0  # closes in a row
        while True:
            socket = _PipeSocket(receive, lambda text: self._write_line(f'{{"gw": {text}}}'))
            await _serve_client(runner, host_owner_subject(), socket)
            if socket.app_gone:
                return
            unanswered = 0 if socket.answered else unanswered + 1
            # MUTATION: reopen without end and test_a_chat_runs_on_the_pipe reads no refusal.
            if unanswered > len(REOPEN_AFTER):
                raise RuntimeError("the connection to the chats kept closing")
            wait = REOPEN_AFTER[max(unanswered, 1) - 1]
            logger.warning("the embedded authority's connection closed; reopening it in %ss", wait)
            await asyncio.sleep(wait)


def desktop_authority() -> EmbeddedAuthority:
    """The one a desktop's serve runs: upstream's gateway as it is, with its port, lock and control socket."""
    return EmbeddedAuthority(None, _fit_the_desktop)


def _fit_the_desktop(on_ready: Callable[[Any], None]) -> None:
    """Eternia starts its serve in one agent's home, whose keys the serve's surroundings may hold. That home stays the
    process's own, for upstream counts those keys as its agent's and no other's. But upstream keeps the gateway's lock,
    control socket and records there too, where a terminal's ``hermes`` would not look: here they are the root's, as of a
    gateway that runs alone."""
    from agent_runtime.serve import make_room_for_the_owner
    from hermes_cli.gateway_runtime_start import SUPERVISOR_MARKER_ENV
    from hermes_constants import get_default_hermes_root

    for name in SUPERVISOR_MARKER_ENV:  # what started Eternia does not supervise this
        os.environ.pop(name, None)
    root = get_default_hermes_root()
    make_room_for_the_owner(root)
    _work_in_the_roots_temp_folder(root)
    for module, name in _WHERE_ITS_RECORDS_LIE:
        owner, last, _function, _wrapper = function_in(importlib.import_module(module), name)
        # MUTATION: leave one and test_one_program finds the lock in the agent's home.
        setattr(owner, last, lambda: root)
    from gateway import run_idle_exit

    # Where upstream, once it is ready, arms the end of a gateway that nobody uses: the serve ends this one.
    # MUTATION: call upstream's too and the chats end after ten minutes without one, with Eternia open.
    run_idle_exit.arm_unmanaged_idle_exit = on_ready


def _work_in_the_roots_temp_folder(root: Path) -> None:
    """The program's own temp files are no agent's. A folder that the person or the system named stays."""
    env = {**os.environ, "HERMES_HOME": str(root)}
    if apply_scratch_tmp_env(env):
        os.environ.update({name: env[name] for name in (*SCRATCH_TMP_ENV_VARS, SCRATCH_DIR_MARKER_ENV)})
        tempfile.tempdir = None  # asked again


#: Upstream's own names for "the home of this gateway's pid, lock, status and markers".
_WHERE_ITS_RECORDS_LIE = (("gateway.status", "_get_process_hermes_home"),
                          ("gateway.lifecycle_ledger", "_process_hermes_home"),
                          ("gateway.shutdown_watchdog", "_process_hermes_home"))

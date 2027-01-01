"""The chat owner's loops that ask for what Eternia has not: held back until something of theirs is there.

Upstream's gateway looks every half second to 30 seconds, in every agent's store, for a chat to hand to a messenger, a
``/loop`` or ``/heartbeat`` that is due, a group room, a kanban notice, another skin, a bot's desktop. An owner Eternia
started has none of it: its chats take no commands (``turn_run.authority_text``), its discussions and schedules run in
the serve, it connects no messenger. That was most of what such an owner did in an idle minute, and it grew with each
agent.

None of it is taken away. Each loop starts as upstream would have started it, all of them together, the moment one may be
needed, and whoever makes that so tells it:

- a window of hermes' own says who it is (``client.capabilities``, ``client.hello``). Eternia's window never does. What
  the serve sends for a device, a schedule or another agent does, by a name of ours (:data:`_OURS`), and waits for none;
- a ``/loop`` or ``/heartbeat`` is saved, a terminal's too, which does not say who it is;
- one is found saved when the owner starts, or at the housekeeping's minute: another program saved it, and tells nobody.

What guards a person's words, a helper's result, a stop from outside or a sign-in is not held: :data:`_HELD` names all
that is. A full gateway, and an owner somebody else started, start as before.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
import threading
from collections.abc import Callable
from typing import Any

from agent_runtime.install_roots import launcher_spawned
from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["hold_what_eternia_has_not"]

logger = logging.getLogger(__name__)

#: Upstream's names (``GatewayRunner._spawn_supervised``) of the loops that wait.
_HELD = frozenset({
    "hosted_room_worker", "kanban_notifier_watcher", "kanban_dispatcher_watcher", "handoff_watcher",
    "loop_wakeup_watcher", "session_stall_watcher", "platform_reconnect_watcher"})


#: How every name begins that Eternia's own callers give themselves (``devices.left_waiting``, ``submit_alone``).
_OURS = "eternia-"


class _Waiting:
    """What one gateway has not started yet. A process runs one gateway at a time."""

    def __init__(self, runner: Any) -> None:
        self.runner, self.loop, self.lock = runner, asyncio.get_running_loop(), threading.Lock()
        self.starts: list[Callable[[], Any]] = []
        self.over = False

    def hold(self, start: Callable[[], Any]) -> bool:
        with self.lock:
            if not self.over:
                self.starts.append(start)
            return not self.over

    def start_all(self, why: str) -> None:
        """From any thread, and more than once."""
        with self.lock:
            if self.over:
                return
            self.over, starts, self.starts = True, self.starts, []
        logger.info("the gateway's own loops start now: %s", why)
        self.loop.call_soon_threadsafe(self._run, starts)

    @staticmethod
    def _run(starts: list[Callable[[], Any]]) -> None:
        for start in starts:
            try:
                start()
            except Exception:  # health: allow BLE001 -- one that cannot start must not keep the others back
                logger.exception("a loop of the gateway could not start")


_waiting: _Waiting | None = None


def _waits(runner: Any) -> _Waiting | None:
    """Where *runner*'s loops wait; None: they start at once. Asked on its loop."""
    global _waiting
    from gateway.run_sessions_only import runner_sessions_only

    # MUTATION: leave either out and test_every_other_gateway_starts_its_loops_as_before reddens.
    if not (runner_sessions_only(runner) and launcher_spawned(os.environ)):
        return None
    if _waiting is None or _waiting.runner is not runner:
        _waiting = _Waiting(runner)
    return _waiting


def _start_all(why: str) -> None:
    if _waiting is not None:
        _waiting.start_all(why)


def hold_what_eternia_has_not(gateway: Any) -> None:
    """Put on with the rest of Eternia's part (``owner_start``). ``gateway``: ``gateway.run``."""

    runner = gateway.GatewayRunner
    spawn, poll = runner._spawn_supervised, runner._start_heartbeat_poller
    if hasattr(spawn, "__wrapped__"):
        return

    @functools.wraps(spawn)
    def spawns(self, coro_factory, name, **how):
        # MUTATION: hold every name and test_what_guards_a_person_is_never_held reddens.
        if name in _HELD and (waiting := _waits(self)) and waiting.hold(
                functools.partial(spawn, self, coro_factory, name, **how)):
            return None
        return spawn(self, coro_factory, name, **how)

    @functools.wraps(poll)
    def polls(self):
        waiting = _waits(self)
        if waiting is None or not waiting.hold(functools.partial(poll, self)):
            return poll(self)
        _look_again(gateway, waiting)

    runner._spawn_supervised, runner._start_heartbeat_poller = spawns, polls
    when_whole("gateway.session_hosted_service", "rooms-wait", _hold_rooms)
    when_whole("gateway.run_delivery_queue_watch", "no-cron-queue",
               functools.partial(_leave_the_queue_to_the_minute, gateway))
    when_whole("tui_gateway.server", "windows-wait", _hold_the_windows_watchers)
    when_whole("tui_gateway.connection_capabilities", "a-window-came", _hear_a_window)
    for module, save in (("hermes_cli.loops", "save_loop"), ("hermes_cli.heartbeat", "save_heartbeat")):
        when_whole(module, "one-was-saved", functools.partial(_hear_a_save, save))


async def _look_once(gateway: Any, waiting: _Waiting) -> None:
    """A loop or heartbeat saved before this owner started, or by another program: nobody tells of it. A store that
    cannot be read may hold one (``run_idle_gates`` fails open)."""
    from gateway.run_idle_gates import profile_has_active_heartbeat, profile_has_active_loop
    from hermes_constants import get_hermes_home

    homes = [home or get_hermes_home() for _name, home in await gateway._resolve_handoff_watch_scopes(waiting.runner)]

    def saved() -> bool:
        return any(profile_has_active_loop(home) or profile_has_active_heartbeat(home) for home in homes)

    # MUTATION: never look and test_a_loop_saved_before_the_start_is_found reddens.
    if await asyncio.to_thread(saved):
        waiting.start_all("a saved loop or heartbeat was found")


def _look_again(gateway: Any, waiting: _Waiting) -> None:
    waiting.runner._retain_background_task(asyncio.get_running_loop().create_task(_look_once(gateway, waiting)))


def _wrap(module: Any, name: str, make: Callable[[Callable], Callable]) -> None:
    real = getattr(module, name)
    if not hasattr(real, "__wrapped__"):
        setattr(module, name, functools.wraps(real)(make(real)))


def _hold_rooms(module: Any) -> None:
    """One driver thread for each agent's group rooms. Their preparation is not held: others wait for it."""

    def make(start):
        def starts(runner):
            waiting = _waits(runner)
            if waiting is None or not waiting.hold(functools.partial(start, runner)):
                start(runner)
        return starts

    _wrap(module, "start_ready_hosted_services", make)


def _leave_the_queue_to_the_minute(gateway: Any, module: Any) -> None:
    """Between its minutes the housekeeping looks each second for what a cron worker left for a messenger. Each minute
    it looks for a saved loop instead."""

    def make(wait):
        def waits(stop_event, interval, watch, chore):
            held = _waiting is not None and not _waiting.over
            if held:
                # MUTATION: leave it out and test_a_loop_another_program_saves_is_found_within_a_minute reddens.
                with contextlib.suppress(RuntimeError):  # its loop has ended: so has the owner
                    _waiting.loop.call_soon_threadsafe(_look_again, gateway, _waiting)
            wait(stop_event, interval, None if held else watch, chore)
        return waits

    _wrap(module, "wait_for_next_tick", make)


def _hold_the_windows_watchers(server: Any) -> None:
    """What they see is told to hermes' own windows; Eternia knows none of those notices. Nothing is decided by it: an
    approval reads the mode in force when it is asked for, and a list of commands or skills looks at the disk itself."""

    def make(ensure):
        def ensures():
            if _waiting is None or not _waiting.hold(ensure):
                ensure()
        return ensures

    for name in ("_ensure_skin_watcher", "_ensure_lease_watcher"):
        _wrap(server, name, make)


def _hear_a_window(module: Any) -> None:
    def make(apply):
        def applies(transport, params):
            answer = apply(transport, params)
            # MUTATION: tell of every name, or of none, and test_only_a_window_of_hermes_own_starts_the_loops reddens.
            if not str((params.get("client") or {}).get("name") or "").startswith(_OURS):
                _start_all("a window of hermes attached")
            return answer
        return applies

    _wrap(module, "apply_client_capabilities", make)


def _hear_a_save(name: str, module: Any) -> None:
    def make(save):
        def saves(session_id, state):
            save(session_id, state)
            # MUTATION: do not tell and test_a_loop_a_terminal_saves_is_not_forgotten reddens.
            if state.status == "active":
                _start_all("a loop or heartbeat was saved")
        return saves

    _wrap(module, name, make)

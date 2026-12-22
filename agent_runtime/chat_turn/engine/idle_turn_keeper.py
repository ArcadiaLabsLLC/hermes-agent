"""h-idle-turn: the first turn after an idle pause reads warm memos and rides a warm socket (2026-10-07).

**What it cost.** Live 2026-10-07 00:44-00:45 (``dev_agent_8b319ebf``, serve w18) the first turn
after 35 s and after 2.5 min idle took 1139 / 1729 ms anchor -> ``request_sent`` and opened a new
connection; the next turn, 10 s later, 481 ms on a pooled one. Two causes, both reproduced offline
(``tests/agent_runtime/test_idle_turn_guard_downstream.py``):

* **Expired memos rebuilt inside the window.** The installed-skill catalog memo
  (``prompt_observability.skills_resolver``, 15 s TTL) answered stale and started its refresh walk
  on a thread at the turn's read -- the walk (upstream ``find_all_skills``, a frontmatter parse per
  skill) then held the GIL beside the turn through ``turn_context_built``; offline, 180 skills,
  ``cpu_ms`` 484 over a 386 ms window. The runtime-resolve memo (``operator_turn_policy``, 30 s
  TTL) re-resolved inline in ``agent_ready``.
* **The socket expired.** The shared transport reaps an idle connection after 20 s
  (``keepalive_expiry``, ``agent/process_bootstrap.py``) and the prewarm's keep-warm stops at the
  process's first send (``provider_preconnect``), so after any pause over 20 s a turn handshook.

**What this module does.** It knows when a turn is between its anchor and ``request_sent``
(:func:`note_window_opened` / :func:`note_window_closed`, from
``mission_chat_phases.TurnPhaseMarks``), and holds ONE daemon thread, armed by every
``request_sent`` -- and by a disk tier's unflushed load, so a serve that takes no turn still
writes back -- in a serve, resident chats or not (owner ruling 2026-10-16: with
``persona_chat.hot_sessions_enabled`` off every turn handshook after a 20 s pause, ~25 ms). Every
:data:`KEEPER_INTERVAL_SECONDS`, at most :data:`KEEPER_MAX_TICKS` times after the last send, a tick
that finds no turn window open runs every registered refresh (each refreshes its own memo only
when it is old enough to lapse before the next tick) and sends one ``HEAD`` on the most recently
active chat's connection -- or, when that chat's actor is gone (no resident chats: a fresh actor
per turn), on the process-shared pool through a client of the keeper's own
(``provider_connections.idle_connection.refresh_process_connection``). A turn reads the last value; a memo past its TTL inside a window is
refreshed after that turn's ``request_sent``, never inside it.

**Why 15 s and not a minute.** The pool's ``keepalive_expiry`` is 20 s (upstream's value; reverse
proxies close at 30-60 s): a refresh less often than that finds no connection to keep. At most
:data:`KEEPER_MAX_TICKS` (five minutes) per pause; a longer pause pays as before.

The thread stops when the serve's chat registry is reset, on :func:`stop` (the serve's drain)
and at its tick cap. Observability is one log receipt per tick, never a parity-envelope key.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref
from typing import Any, Callable

from agent_runtime.vocabulary import register_process_state

__layer__ = "policy"

logger = logging.getLogger(__name__)

KEEPER_RECEIPT = "idle_turn_keeper tick=%d refreshed=%s socket=%s elapsed_ms=%d"
KEEPER_THREAD_NAME = "idle-turn-keeper"

#: Under the pool's 20 s ``keepalive_expiry``; the same cadence as the prewarm's keep-warm.
KEEPER_INTERVAL_SECONDS = 15.0

#: Five minutes of one pause; every ``request_sent`` starts the count again.
KEEPER_MAX_TICKS = 20

#: A window older than this never reached ``request_sent`` (the turn failed first): not open.
WINDOW_MAX_SECONDS = 240.0

class _IdleKeeper:
    """This process's idle keeper: the open turn windows, the registered refreshes, the keeper
    thread and its tick count, the last active actor, and the serve's registry-live answers.

    Process scope because the memos it refreshes and the connection pool it keeps warm are
    process-wide (one serve process serves one profile); windows are keyed by each turn's marks.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.windows: weakref.WeakKeyDictionary[Any, float] = weakref.WeakKeyDictionary()
        self.refreshes: dict[str, Callable[[], Any]] = {}
        self.thread: threading.Thread | None = None
        self.ticks = 0
        self.agent: weakref.ref | None = None
        self.stop_event = threading.Event()
        #: Whether this process is a serve that has set up its chat registry -- resident chats ON
        #: OR OFF -- and whether it keeps resident chats. Injected by the layer that owns the
        #: registry (``persona_chat_continuity.runtime_registry.initialize_persona_chat_runtime_registry``)
        #: so this policy module never imports a store.
        self.live_check: Callable[[], bool] | None = None
        self.resident_check: Callable[[], bool] | None = None

    def answer(self, check: Callable[[], bool] | None) -> bool:
        try:
            return bool(check()) if check is not None else False
        except Exception:
            return False

    def stop(self) -> None:
        with self.lock:
            self.stop_event.set()
            self.thread = None

    def reset(self) -> None:
        """Back to a fresh import: the thread stopped, no windows, refreshes, actor or live answers."""

        self.stop()
        with self.lock:
            self.windows.clear()
            self.refreshes.clear()
            self.ticks = 0
            self.agent = None
            self.live_check = None
            self.resident_check = None


_KEEPER = _IdleKeeper()


# ── turn windows ────────────────────────────────────────────────────────────

def note_window_opened(marks: Any) -> None:
    """A turn took its anchor."""

    try:
        with _KEEPER.lock:
            _KEEPER.windows[marks] = time.monotonic()
    except TypeError:  # not weak-referenceable: not a turn this module can track
        pass


def note_window_closed(marks: Any) -> None:
    """The turn's request left (``request_sent``): its window is shut, and the keeper is re-armed."""

    with _KEEPER.lock:
        _KEEPER.windows.pop(marks, None)
    arm()


def turn_window_open() -> bool:
    """True while any turn in this process is between its anchor and ``request_sent``."""

    now = time.monotonic()
    with _KEEPER.lock:
        return any(now - anchored < WINDOW_MAX_SECONDS for anchored in _KEEPER.windows.values())


# ── what a tick refreshes ───────────────────────────────────────────────────

def register_refresh(key: str, refresh: Callable[[], Any]) -> None:
    """Run ``refresh`` on every idle tick (latest registration per ``key`` wins).

    ``refresh`` decides for itself whether its memo is old enough to rebuild, carries the
    context it must run in, and never raises (a failure is logged at debug and skipped).
    """

    with _KEEPER.lock:
        _KEEPER.refreshes[key] = refresh


#: The tick's own refresh: the store's disk tiers write this process's fresh parses back off the turn thread.
DISK_TIERS_REFRESH = "disk_tiers"


def _flush_disk_tiers() -> bool:
    from agent_runtime.store import flush_disk_tiers

    return bool(flush_disk_tiers())


def note_active_agent(agent: Any) -> None:
    """The actor of the turn that is starting: the chat whose connection the keeper keeps."""

    try:
        _KEEPER.agent = weakref.ref(agent)
    except TypeError:
        _KEEPER.agent = None
    from agent_runtime.provider_connections import remember_process_target

    remember_process_target(agent)


# ── the thread ──────────────────────────────────────────────────────────────

def bind_registry_live(check: Callable[[], bool] | None, resident: Callable[[], bool] | None = None) -> None:
    """Set the callables that answer "has this serve set up its chat registry?" and "does it keep
    resident chats?" (None: no). Without resident chats the last actor is discarded at turn end, so
    the socket refresh never reads it back (it would build a client on a closed actor)."""

    _KEEPER.live_check = check
    _KEEPER.resident_check = resident
    from agent_runtime.store import on_disk_tier_dirty

    # A serve that takes no turn still writes its parses back: a disk tier's fresh load arms the thread.
    # MUTATION: pass None here and test_skill_frontmatter_disk_cache's
    # test_a_serve_that_takes_no_turn_arms_the_keeper_on_its_first_parse reddens.
    on_disk_tier_dirty(arm if check is not None else None)


def _enabled() -> bool:
    return _KEEPER.answer(_KEEPER.live_check)


def arm() -> threading.Thread | None:
    """Restart the tick count; start the thread when none runs. Never raises."""

    try:
        if not _enabled():
            return None
        with _KEEPER.lock:
            _KEEPER.ticks = 0
            thread = _KEEPER.thread
            if thread is not None and thread.is_alive():
                return thread
            stop_event = threading.Event()
            thread = threading.Thread(target=_keeper_loop, args=(stop_event,), name=KEEPER_THREAD_NAME, daemon=True)
            _KEEPER.thread, _KEEPER.stop_event = thread, stop_event
        thread.start()
        return thread
    except Exception:
        logger.debug("idle turn keeper not started", exc_info=True)
        return None


def stop() -> None:
    """Stop the thread (the serve's drain, a test's teardown)."""

    _KEEPER.stop()


def _keeper_loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(KEEPER_INTERVAL_SECONDS):
        with _KEEPER.lock:
            if _KEEPER.ticks >= KEEPER_MAX_TICKS or not _enabled():
                if _KEEPER.thread is threading.current_thread():
                    _KEEPER.thread = None
                return
            _KEEPER.ticks += 1
            tick = _KEEPER.ticks
        if turn_window_open():
            continue
        tick_once(tick)


def tick_once(tick: int = 0) -> tuple[list[str], str]:
    """One idle tick: every refresh, then the socket. Returns ``(refreshed keys, socket status)``."""

    started = time.perf_counter()
    # MUTATION: drop the disk-tier refresh and test_the_write_back_waits_for_the_idle_tick reddens.
    with _KEEPER.lock:
        refreshes = {DISK_TIERS_REFRESH: _flush_disk_tiers, **_KEEPER.refreshes}
    refreshed: list[str] = []
    for key, refresh in refreshes.items():
        if turn_window_open():  # a turn arrived mid-tick: the rest waits for the next idle tick
            break
        try:
            if refresh():
                refreshed.append(key)
        except Exception:
            logger.debug("idle refresh %s failed", key, exc_info=True)
    socket = "none"
    ref = _KEEPER.agent
    agent = ref() if ref is not None and _KEEPER.answer(_KEEPER.resident_check) else None
    if not turn_window_open():
        from agent_runtime.provider_connections import refresh_idle_connection, refresh_process_connection

        socket = refresh_idle_connection(agent) if agent is not None else refresh_process_connection()
    kinds = sorted({key.split(":", 1)[0] for key in refreshed})  # the key's tail is a home path
    logger.info(KEEPER_RECEIPT, tick, ",".join(kinds) or "none", socket,
                max(0, int((time.perf_counter() - started) * 1000)))
    return refreshed, socket


def keeper_thread_for_tests() -> threading.Thread | None:
    return _KEEPER.thread


def reset_for_tests() -> None:
    _KEEPER.reset()


register_process_state(__name__, reset_for_tests, holds=("_KEEPER",))


__all__ = [
    "DISK_TIERS_REFRESH", "KEEPER_INTERVAL_SECONDS", "KEEPER_MAX_TICKS", "KEEPER_RECEIPT", "KEEPER_THREAD_NAME", "arm",
    "bind_registry_live",
    "keeper_thread_for_tests", "note_active_agent", "note_window_closed", "note_window_opened",
    "register_refresh", "reset_for_tests", "stop", "tick_once", "turn_window_open",
]

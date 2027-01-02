"""The serve's half of launcher supervision: the ``launcher_beat`` op and the parent-watch hook.

Manual: ``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher
(the ``play_sessions_pending`` / ``play_sessions_ack`` ops). The
watchdog (``agent_runtime.launcher_supervision``) owns the watch and the table; this mixin answers
the op (``SubscriptionLanes._on_connection_closed`` routes a closed connection to it), and carries out its effects — latch an end reason,
drain through the serve's existing drain path (``LauncherSupervision._on_parent_gone``), and answer whether a
relaunch may still fire.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from typing import Any

from agent_runtime.serve_process.constants import DRAIN_TIMEOUT_EXIT_CODE
from agent_runtime.serve_process.end_reason import EndReason
from agent_runtime.serve_process.frames import _SafeSink
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["LauncherSupervision"]

#: One serve per process, so one lock: two lanes' first beats must not mint two watchdogs.
_WATCHDOG_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


class _ServeEffects:
    """:class:`agent_runtime.launcher_supervision.watchdog.SupervisionEffects` over one serve session."""

    def __init__(self, session: Any) -> None:
        self._session = session

    def note_end(self, word: str) -> None:
        self._session._note_end(word)

    def drain(self, word: str, pid: int | None) -> bool:
        return self._session._on_parent_gone(word)

    def may_relaunch(self) -> bool:
        """Not once a drain has begun, anything has latched an end (stdin EOF, logoff, SIGTERM) or the park is stopping."""
        session = self._session
        # MUTATION: drop this and test_a_runtime_told_to_stop_leaves_its_launcher_alone[stopping] reddens.
        if getattr(session, "drain_state", None) is not None:
            return False
        recorder = getattr(session, "end_reason", None)
        if recorder is not None and recorder.latched is not None:
            return False
        stop = getattr(session, "service_stop", None)
        return not (stop is not None and stop.is_set())


def _games_on_disk() -> bool:
    from agent_runtime.launcher_supervision import launcher_supervision_games_dir

    directory = launcher_supervision_games_dir()
    return directory.is_dir() and any(directory.glob("*.json"))


class LauncherSupervision:
    """Mixed into ``ServeSession``; ``launcher_watchdog`` is created at boot or by the first beat."""

    launcher_watchdog: Any = None
    _answers_end = False  # Eternia is closed, and this runtime waits for the last answers

    def _launcher_watchdog(self) -> Any:
        with _WATCHDOG_LOCK:
            if self.launcher_watchdog is None:
                from agent_runtime.launcher_supervision import LauncherWatchdog

                self.launcher_watchdog = LauncherWatchdog(parent_pid=self.parent_pid,
                                                          effects=_ServeEffects(self),
                                                          service=bool(getattr(self, "service", False))).start()
            return self.launcher_watchdog

    def _arm_parent_watch(self) -> None:
        """Transfer owner death from the boot fence to the running drain."""
        with self._owner_admission:
            self._owner_admitted = True
            previous_end = self._owner_end_before_admission
        if previous_end is not None:
            self._on_parent_gone(previous_end)
        elif self.parent_pid is None:
            self._arm_launcher_supervision()

    def _answers_end_first(self, reason: str = EndReason.LAUNCHER_QUIT) -> bool:
        """Whether Eternia is closed and this runtime does not end yet. Agents still answer: it ends when they have, by
        itself (``serve.lifecycle.last_answers``), and not at all when Eternia is opened again before. An agent's bot is
        set to keep answering: it stays, until Eternia was opened again and quits without one."""

        from agent_runtime.install_roots import runs_here
        from agent_runtime.launcher_supervision import eternia_is_gone
        from agent_runtime.serve import end_the_last_answers
        from agent_runtime.store import owner_work

        # A ``--service`` without a parent outlives Eternia anyway, and ends at once when somebody asks for that.
        if self.parent_pid is None or not self.service or self.drain_state is not None or not eternia_is_gone():
            return False
        # MUTATION: leave this out and test_eternia_closes_while_agents_answer's bot is gone with Eternia.
        if runs_here("agent_runtime.messaging.platforms"):  # no phone connects a bot
            from agent_runtime.messaging import one_keeps_answering

            if one_keeps_answering():
                if self.end_reason is not None:
                    self.end_reason.forget()  # the Quit ends nothing here
                return True
        authority = getattr(self, "authority", None)
        with _WATCHDOG_LOCK:
            if self._answers_end:
                return True
            # MUTATION: answer no and test_eternia_closes_while_agents_answer's answer is cut off.
            if authority is None or (here := authority.running()) is None or not owner_work().chats:
                return False
            self._answers_end = True
        runner, loop = here

        def wait() -> None:
            over = True
            try:
                over = asyncio.run_coroutine_threadsafe(end_the_last_answers(runner, eternia_is_gone), loop).result()
            except BaseException:  # health: allow BLE001 -- the chats ended some other way, and so does this runtime
                logger.warning("the last answers could not be waited for", exc_info=True)
            self._answers_end = False
            if over:
                self._on_parent_gone(reason)
            elif self.end_reason is not None:
                # An Eternia that crashes after it came back is started again only then.
                # MUTATION: keep the word and test_eternia_closes_while_agents_answer reads ``launcher_quit``.
                self.end_reason.forget()

        start_serve_thread(wait, name="harness-serve-last-answers")
        return True

    def _on_parent_gone(self, reason: str = EndReason.PARENT_EXITED) -> bool:
        """The owner is gone (or quit): the same drain a stdio ``drain`` asks for, named for why. True: not yet, an
        agent still answers."""
        with self._owner_admission:
            if not self._owner_admitted:
                self._owner_end_before_admission = reason
                # The protocol cannot drain before admission. In the CLI the
                # OS releases the listener and the next Hermes boot prunes
                # any row this process already published.
                if self.hard_exit is not None:
                    self.hard_exit(DRAIN_TIMEOUT_EXIT_CODE)
                return False
        if self._answers_end_first(reason):
            return True
        self._note_end(reason)
        gone = {"event": str(reason), "pid": os.getpid(), "boot_id": self.boot_id,
                "parent_pid": self.parent_pid}
        try:
            self.frames.emit(gone)
        except Exception:
            pass  # the owner's pipe went with it
        self._broadcast_lanes(gone)
        try:
            self._request_drain({"op": "drain"}, _SafeSink(self.frames), None, only_if_idle=False)
        except Exception:
            # A drain that cannot even start must not leave an ownerless runtime running.
            self._write_end()
            if self.hard_exit is not None:
                self.hard_exit(DRAIN_TIMEOUT_EXIT_CODE)
            else:
                self.service_stop.set()
        return False

    def _arm_launcher_supervision(self) -> None:
        """``--parent-pid``: watch it now. A ``--service`` runtime that finds a watched game a previous
        harness left on disk arms too, to resume that watch (G1, decision 15). Otherwise nothing is
        armed until a launcher beats."""
        if self.parent_pid is not None or (getattr(self, "service", False) and _games_on_disk()):
            self._launcher_watchdog()

    def _op_launcher_beat(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        """``{"op":"launcher_beat",…}`` → ``launcher_beat_ok {seq, watching}``. Local transports only."""

        from agent_runtime.launcher_supervision import BeatRefused, parse_beat

        beat = parse_beat(message)
        if isinstance(beat, BeatRefused):
            sink.emit({"id": message.get("id"), "event": "error", "error": "invalid_launcher_beat",
                       "field": beat.field, "detail": beat.detail})
            return None
        watching = self._launcher_watchdog().beat(beat, connection=connection)
        sink.emit({"id": message.get("id"), "event": "launcher_beat_ok", "seq": beat.seq, "watching": watching})
        return None

    def _op_play_sessions_pending(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        """``{"op":"play_sessions_pending"}`` → ``play_sessions_pending_ok {sessions}`` (P1). Reading deletes nothing."""

        from agent_runtime.launcher_supervision import pending

        sink.emit({"id": message.get("id"), "event": "play_sessions_pending_ok", "sessions": pending()})
        return None

    def _op_play_sessions_ack(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        """``{"op":"play_sessions_ack","session_ids":[…]}`` → ``play_sessions_ack_ok {ok}`` — the only delete (P1)."""

        ids = message.get("session_ids")
        if not isinstance(ids, list) or not all(isinstance(item, str) and item for item in ids):
            sink.emit({"id": message.get("id"), "event": "error", "error": "invalid_play_sessions_ack",
                       "field": "session_ids", "detail": "session_ids is a list of non-empty strings"})
            return None
        from agent_runtime.launcher_supervision import ack

        ack(ids)
        sink.emit({"id": message.get("id"), "event": "play_sessions_ack_ok", "ok": True})
        return None

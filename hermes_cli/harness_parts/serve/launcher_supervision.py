"""The serve's half of launcher supervision: the ``launcher_beat`` op and the parent-watch hook.

Plan ``docs/agent-runtime-harness/planned/launcher-mutual-supervision-2026-10-27.md`` slices W1, W2, G1 and P1
(the ``play_sessions_pending`` / ``play_sessions_ack`` ops). The
watchdog (``agent_runtime.launcher_supervision``) owns the watch and the table; this mixin answers
the op (``SubscriptionLanes._on_connection_closed`` routes a closed connection to it), and carries out its effects — latch an end reason,
drain through the serve's existing drain path (``ServeSession._on_parent_gone``), and answer whether a
relaunch may still fire.
"""

from __future__ import annotations

import threading
from typing import Any

from hermes_cli.harness_parts.serve.manifest import _is_gateway

__layer__ = "lanes"

__all__ = ["LauncherSupervision"]

#: One serve per process, so one lock: two lanes' first beats must not mint two watchdogs.
_WATCHDOG_LOCK = threading.Lock()


class _ServeEffects:
    """:class:`agent_runtime.launcher_supervision.SupervisionEffects` over one serve session."""

    def __init__(self, session: Any) -> None:
        self._session = session

    def note_end(self, word: str) -> None:
        self._session._note_end(word)

    def drain(self, word: str, pid: int | None) -> None:
        self._session._on_parent_gone(word)

    def may_relaunch(self) -> bool:
        """Not once anything has latched an end (a drain, stdin EOF, logoff, SIGTERM) or the park is stopping."""
        session = self._session
        recorder = getattr(session, "end_reason", None)
        if recorder is not None and recorder.latched is not None:
            return False
        stop = getattr(session, "service_stop", None)
        return not (stop is not None and stop.is_set())


def _games_on_disk() -> bool:
    from agent_runtime.install_roots import paths

    directory = paths.launcher_supervision_games_dir()
    return directory.is_dir() and any(directory.glob("*.json"))


class LauncherSupervision:
    """Mixed into ``ServeSession``; ``launcher_watchdog`` is created at boot or by the first beat."""

    launcher_watchdog: Any = None

    def _launcher_watchdog(self) -> Any:
        with _WATCHDOG_LOCK:
            if self.launcher_watchdog is None:
                from agent_runtime.launcher_supervision import LauncherWatchdog

                self.launcher_watchdog = LauncherWatchdog(parent_pid=self.parent_pid,
                                                          effects=_ServeEffects(self),
                                                          service=bool(getattr(self, "service", False))).start()
            return self.launcher_watchdog

    def _arm_launcher_supervision(self) -> None:
        """``--parent-pid``: watch it now. A ``--service`` runtime that finds a watched game a previous
        harness left on disk arms too, to resume that watch (G1, decision 15). Otherwise nothing is
        armed until a launcher beats."""
        if self.parent_pid is not None or (getattr(self, "service", False) and _games_on_disk()):
            self._launcher_watchdog()

    def _op_launcher_beat(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        """``{"op":"launcher_beat",…}`` → ``launcher_beat_ok {seq, watching}``. Local transports only."""

        if _is_gateway(connection):
            sink.emit({
                "event": "error",
                "error": "op_not_available_on_gateway",
                "detail": "launcher_beat supervises the local launcher; a paired device never sends it",
            })
            return None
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

        if _refused_on_gateway("play_sessions_pending", sink, connection):
            return None
        from agent_runtime.launcher_supervision.play_sessions import pending

        sink.emit({"id": message.get("id"), "event": "play_sessions_pending_ok", "sessions": pending()})
        return None

    def _op_play_sessions_ack(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        """``{"op":"play_sessions_ack","session_ids":[…]}`` → ``play_sessions_ack_ok {ok}`` — the only delete (P1)."""

        if _refused_on_gateway("play_sessions_ack", sink, connection):
            return None
        ids = message.get("session_ids")
        if not isinstance(ids, list) or not all(isinstance(item, str) and item for item in ids):
            sink.emit({"id": message.get("id"), "event": "error", "error": "invalid_play_sessions_ack",
                       "field": "session_ids", "detail": "session_ids is a list of non-empty strings"})
            return None
        from agent_runtime.launcher_supervision.play_sessions import ack

        ack(ids)
        sink.emit({"id": message.get("id"), "event": "play_sessions_ack_ok", "ok": True})
        return None


def _refused_on_gateway(op: str, sink: Any, connection: Any) -> bool:
    if not _is_gateway(connection):
        return False
    sink.emit({"event": "error", "error": "op_not_available_on_gateway",
               "detail": f"{op} hands back the local launcher's play records; a paired device never sends it"})
    return True

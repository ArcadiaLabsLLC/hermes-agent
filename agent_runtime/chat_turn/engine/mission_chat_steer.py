from __future__ import annotations

from agent_runtime.chat_turn.engine.operator_message import OperatorMessageInvalid, normalize_operator_message

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Mapping
from typing import Any, Callable

from agent_runtime.chat_turn.engine.chat_root_send_queue import ORIGIN_ARG
from agent_runtime.install_roots import MISSION_CHAT_STEER_DIRNAME, safe_path_token, unlink_quietly

__layer__ = "lanes"

CAPABILITY_ID = "mission.chat.steer"
_POLL_SECONDS = 0.05
_ACK_TIMEOUT_SECONDS = 4.0


@dataclass(slots=True)
class MissionChatSteerHandle:
    runtime_root: Path
    session_id: str
    agent: Any
    input_position: Callable[[], dict[str, Any]] | None = None
    #: The turn this handle watches for; stamped on each accepted steer's ledger record.
    client_message_id: str | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    processed_client_ids: set[str] = field(default_factory=set)
    thread: threading.Thread | None = None

    def close(self) -> None:
        self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=1.0)
        _mark_active_complete(self.runtime_root, self.session_id)


def start_active_mission_chat_turn(
    *,
    runtime_root: Path,
    session_id: str,
    agent: Any,
    persona_id: str | None = None,
    persona_instance_id: str | None = None,
    client_message_id: str | None = None,
    poll_seconds: float = _POLL_SECONDS,
    input_position: Callable[[], dict[str, Any]] | None = None,
    send_args: dict[str, Any] | None = None,
) -> MissionChatSteerHandle:
    """Register a live Mission Control chat turn and watch its steer inbox.

    ``send_args`` is the turn's own send as the busy-root queue persists one
    (``chat_root_send_queue.persistable_args``). It is kept in ``active.json`` so that, when
    this process dies with accepted steers in its ledger, the next serve boot can queue them
    as the root's next turn without waiting for another send (:func:`roots_owing_steers`).
    """

    normalized_session_id = _require_text(session_id, "session_id")
    root = Path(runtime_root)
    turn_dir = _turn_dir(root, normalized_session_id)
    (turn_dir / "inbox").mkdir(parents=True, exist_ok=True)
    (turn_dir / "ack").mkdir(parents=True, exist_ok=True)
    _write_json_atomic(
        _active_path(root, normalized_session_id),
        {
            "ok": True,
            "capability_id": CAPABILITY_ID,
            "execution_state": "active",
            "session_id": normalized_session_id,
            "persona_id": persona_id,
            "persona_instance_id": persona_instance_id,
            "client_message_id": client_message_id,
            "pid": os.getpid(),
            "started_at": time.time(),
            "updated_at": time.time(),
            **({"send_args": dict(send_args)} if send_args else {}),
        },
    )
    handle = MissionChatSteerHandle(
        runtime_root=root,
        session_id=normalized_session_id,
        agent=agent,
        input_position=input_position,
        client_message_id=client_message_id,
    )
    handle.thread = threading.Thread(
        target=_watch_inbox,
        name=f"mission-chat-steer-{safe_path_token(normalized_session_id, fallback='default')}",
        args=(handle, poll_seconds),
        daemon=True,
    )
    handle.thread.start()
    return handle


def submit_mission_chat_steer(
    *,
    runtime_root: Path,
    session_id: str,
    message: str,
    client_message_id: str,
    persona_id: str | None = None,
    persona_instance_id: str | None = None,
    timeout_seconds: float = _ACK_TIMEOUT_SECONDS,
    notification: bool = False,
    origin: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Hand a steer to the root's running turn and wait for its watcher's answer.

    ``origin`` is who sent it — the serve request's ``queued_turn_origin.send_origin()`` — kept on the
    accepted record so a steer that arrives too late is answered where it was typed
    (:func:`accepted_steer_origin`); ``None`` for a caller with no sender to name.
    """

    normalized_session_id = (session_id or "").strip()
    normalized_client_id = (client_message_id or "").strip()
    try:
        normalized_message = normalize_operator_message(message)
    except OperatorMessageInvalid as exc:
        return _rejected("invalid_request", session_id=normalized_session_id,
                         client_message_id=normalized_client_id, error=exc.message)
    if not normalized_session_id or not normalized_client_id or not normalized_message:
        return _rejected(
            "invalid_request",
            session_id=normalized_session_id,
            client_message_id=normalized_client_id,
            error="session_id, client_message_id, and non-empty message are required",
        )
    root = Path(runtime_root)
    if steer_taking_turn(runtime_root=root, session_id=normalized_session_id) is None:
        return _rejected(
            "no_active_turn",
            session_id=normalized_session_id,
            client_message_id=normalized_client_id,
            error="No active Mission Control chat turn is registered for this session.",
        )
    ack_path = _ack_path(root, normalized_session_id, normalized_client_id)
    existing = _read_json(ack_path)
    if existing is not None:
        return {**existing, "idempotent_replay": True}

    request_path = _request_path(root, normalized_session_id, normalized_client_id)
    if not request_path.exists():
        _write_json_atomic(
            request_path,
            {
                "capability_id": CAPABILITY_ID,
                "session_id": normalized_session_id,
                "client_message_id": normalized_client_id,
                "persona_id": persona_id,
                "persona_instance_id": persona_instance_id,
                "message": normalized_message,
                "notification": notification,
                **({ORIGIN_ARG: dict(origin)} if isinstance(origin, Mapping) else {}),
                "created_at": time.time(),
            },
        )

    deadline = time.monotonic() + max(0.05, timeout_seconds)
    while time.monotonic() < deadline:
        ack = _read_json(ack_path)
        if ack is not None:
            return ack
        if steer_taking_turn(runtime_root=root, session_id=normalized_session_id) is None:
            return _rejected(
                "no_active_turn",
                session_id=normalized_session_id,
                client_message_id=normalized_client_id,
                error="The active Mission Control chat turn ended before steer was accepted.",
            )
        time.sleep(_POLL_SECONDS)
    return _rejected(
        "mission_chat_steer_timeout",
        session_id=normalized_session_id,
        client_message_id=normalized_client_id,
        error="Timed out waiting for the live Mission Control chat turn to acknowledge steer.",
    )


def _watch_inbox(handle: MissionChatSteerHandle, poll_seconds: float) -> None:
    inbox = _turn_dir(handle.runtime_root, handle.session_id) / "inbox"
    while not handle.stop_event.is_set():
        for path in sorted(inbox.glob("*.json"), key=lambda item: (item.stat().st_mtime, item.name)):
            _process_request(handle, path)
        handle.stop_event.wait(max(0.01, poll_seconds))


def _process_request(handle: MissionChatSteerHandle, path: Path) -> None:
    request = _read_json(path)
    if request is None:
        return
    client_message_id = _require_text(str(request.get("client_message_id") or path.stem), "client_message_id")
    ack_path = _ack_path(handle.runtime_root, handle.session_id, client_message_id)
    if client_message_id in handle.processed_client_ids:
        if not ack_path.exists():
            _write_json_atomic(
                ack_path,
                _accepted(session_id=handle.session_id, client_message_id=client_message_id, duplicate=True),
            )
        unlink_quietly(path)
        return
    message = str(request.get("message") or "")
    if not message.strip():
        _write_json_atomic(
            ack_path,
            _rejected(
                "invalid_request",
                session_id=handle.session_id,
                client_message_id=client_message_id,
                error="message is required",
            ),
        )
        unlink_quietly(path)
        return
    steer = getattr(handle.agent, "steer", None)
    if not callable(steer):
        _write_json_atomic(
            ack_path,
            _rejected(
                "steer_unavailable",
                session_id=handle.session_id,
                client_message_id=client_message_id,
                error="The active agent does not expose AIAgent.steer(text).",
            ),
        )
        unlink_quietly(path)
        return
    try:
        from agent_runtime.upstream_doors import PendingSteer
        from agent.completion_notices.rendering import TimelineNotification

        from agent_runtime.persona_chat_continuity.bounds import _redacted

        # A steer row is sent to the model BEFORE its first flush (upstream appends it after the
        # newest tool result and flushes it at the next tool round), and the flush's wire boundary
        # rewrites the live row with its redacted content. Text the redactor changes was therefore
        # sent raw once and rewritten after, so every later request differed from that row on and
        # paid for the tail again. Redacting at this door makes the first bytes the stored bytes
        # (RT-REDACTION-REWRITE-MAY-BREAK-PROMPT-CACHE; the redaction is idempotent).
        message = _redacted(message)
        position = handle.input_position() if handle.input_position else {}
        text = (TimelineNotification(message, "Background process update", "process_completed")
                if request.get("notification") is True else message)
        pending = PendingSteer.from_text(text, platform_id=client_message_id, metadata=position)
        if steer(pending) is False:
            raise ValueError("agent refused the input")
        # On disk BEFORE the ack: the agent holds an accepted steer only in memory, and a turn
        # that raises, hits its hard wall or dies takes that memory with it. The turn's settle
        # reads this ledger (``take_accepted_steers``) and re-delivers what never reached the
        # transcript (RT-STEER-LOST-WHEN-TURN-FAILS).
        _write_json_atomic(
            _accepted_path(handle.runtime_root, handle.session_id, client_message_id),
            {"client_message_id": client_message_id, "message": message,
             "notification": request.get("notification") is True,
             # MUTATION: drop this line and test_late_steer_is_an_ordinary_message's device tests redden.
             **({ORIGIN_ARG: request[ORIGIN_ARG]} if isinstance(request.get(ORIGIN_ARG), dict) else {}),
             "turn": handle.client_message_id, "accepted_at": time.time()},
        )
        handle.processed_client_ids.add(client_message_id)
        _mirror_steer_to_live_log(handle.session_id, message, client_message_id,
                                position=position, notification=request.get("notification") is True)
        _write_json_atomic(
            ack_path,
            {**_accepted(session_id=handle.session_id, client_message_id=client_message_id), **position},
        )
    except Exception as exc:
        _write_json_atomic(
            ack_path,
            _rejected(
                "steer_failed",
                session_id=handle.session_id,
                client_message_id=client_message_id,
                error=type(exc).__name__,
            ),
        )
    finally:
        unlink_quietly(path)


def _mirror_steer_to_live_log(session_id: str, message: str, client_message_id: str,
                            *, position: dict[str, Any], notification: bool) -> None:
    """Put an accepted mid-turn steer into the session's live chat log.

    ``handle.session_id`` is the ROOT chat session (``_agent_ready_for_steer``
    binds the turn with it), so this lands in the same file the turn's order and
    reply do. Without it a head agent tailing that file sees an agent visibly
    change course with nothing in the stream explaining why — and would have to
    wait for a rebuild to learn a steer had been sent at all.

    Best effort: a steer is accepted the moment ``steer()`` returns, and a
    mirror problem must never turn an accepted steer into a rejected one.
    """

    try:
        from agent_runtime.chat_live_log import record_chat_message

        record_chat_message(
            session_id=session_id,
            role="system" if notification else "operator",
            text=message,
            client_message_id=client_message_id,
            steered=not notification,
            turn_id=position.get("turn_id"),
            turn_seq=position.get("turn_seq"),
        )
    except Exception:
        return
    return


def accepted_steer_origin(*, runtime_root: Path, session_id: str, client_message_id: str) -> dict[str, Any] | None:
    """Who sent an accepted steer (its record's :data:`ORIGIN_ARG`), read without taking the record.

    ``None`` for a steer whose sender was not recorded: one accepted before 2026-11-12, a process notice,
    or a caller that named none.
    """

    record = _read_json(_accepted_path(Path(runtime_root), session_id, client_message_id)) or {}
    origin = record.get(ORIGIN_ARG)
    return dict(origin) if isinstance(origin, dict) else None


def take_accepted_steers(*, runtime_root: Path, session_id: str) -> list[dict[str, Any]]:
    """Every steer this chat root accepted and no settle has accounted for yet, oldest first.

    Each record is ``{client_message_id, message, notification, turn, accepted_at}``; reading
    one removes it, so a caller owns what it is handed. Called by the turn's settle under the
    chat-root lease, after the watcher has stopped.
    """

    taken: list[dict[str, Any]] = []
    try:
        paths = sorted((_turn_dir(Path(runtime_root), session_id) / "accepted").glob("*.json"))
    except OSError:
        return taken
    for path in paths:
        record = _read_json(path)
        unlink_quietly(path)
        if record is not None and str(record.get("client_message_id") or "").strip():
            taken.append(record)
    return sorted(taken, key=lambda item: float(item.get("accepted_at") or 0.0))


def roots_owing_steers(*, runtime_root: Path) -> list[dict[str, Any]]:
    """Every chat root whose ledger still holds an accepted steer, with its last turn's send.

    Each item is ``{session_id, persona_instance_id, send_args}`` read from the root's
    ``active.json``; a root whose record carries no ``send_args`` (written before they were
    stored) is left out and waits for the root's next settle, as before. Reads only — whether
    the turn is dead is the caller's to prove (the chat-root lease), never a pid here.
    """

    owing: list[dict[str, Any]] = []
    try:
        turn_dirs = sorted(path for path in (Path(runtime_root) / MISSION_CHAT_STEER_DIRNAME).iterdir() if path.is_dir())
    except OSError:
        return owing
    for turn_dir in turn_dirs:
        try:
            if not any((turn_dir / "accepted").glob("*.json")):
                continue
        except OSError:
            continue
        record = _read_json(turn_dir / "active.json") or {}
        session_id = str(record.get("session_id") or "").strip()
        send_args = record.get("send_args")
        if session_id and isinstance(send_args, dict) and send_args:
            owing.append({"session_id": session_id, "persona_instance_id": record.get("persona_instance_id"),
                          "send_args": dict(send_args)})
    return owing


def _accepted(*, session_id: str, client_message_id: str, duplicate: bool = False) -> dict[str, Any]:
    return {
        "ok": True,
        "capability_id": CAPABILITY_ID,
        "execution_state": "accepted",
        "session_id": session_id,
        "client_message_id": client_message_id,
        "idempotent_replay": duplicate,
        "next_expected": "steer accepted into the active Mission Control chat turn",
    }


def _rejected(error_kind: str, *, session_id: str, client_message_id: str, error: str) -> dict[str, Any]:
    return {
        "ok": False,
        "capability_id": CAPABILITY_ID,
        "execution_state": "rejected",
        "session_id": session_id,
        "client_message_id": client_message_id,
        "error_kind": error_kind,
        "error": error,
        "next_expected": "fall back to mission.chat.message if operator text should start a new turn",
    }


def steer_taking_turn(*, runtime_root: Path, session_id: str) -> dict[str, Any] | None:
    """The watcher record of the turn that takes a steer for this chat root NOW; ``None`` when none does.

    THE read of "is a steer accepted": :func:`submit_mission_chat_steer` admits or refuses
    ``no_active_turn`` on it, and the running ``chat_turn`` row's ``steerable`` is
    :func:`turn_takes_steer` over it — one record, one rule, so the row and the door cannot
    disagree (RT-CHAT-TURN-ROW-SAYS-WHETHER-IT-TAKES-A-STEER). A watcher is up from
    :func:`start_active_mission_chat_turn` until its handle closes (``execution_state``
    ``active``), in a process that is still alive.
    """

    # MUTATION: a read of its own at ``submit_mission_chat_steer``'s admission (``_read_json(...) is None``)
    # and test_chat_turn_row_says_steerable's agreement test reddens (a refused steer left in the inbox).
    if not str(session_id or "").strip():
        return None
    record = _read_json(_active_path(Path(runtime_root), session_id))
    if record is None or record.get("execution_state") != "active":
        return None
    pid = record.get("pid")
    if isinstance(pid, int) and pid > 0 and not _pid_is_alive(pid):
        return None
    return record


def turn_takes_steer(*, runtime_root: Path, session_id: str, client_message_id: Any) -> bool:
    """Whether a steer sent to this chat root now is accepted INTO this turn.

    A steer is addressed to the chat root, and the root's one watcher belongs to one turn
    (``client_message_id`` in its record); any other turn of the root — one whose agent is
    still being built, a crashed one still listed in flight — takes none.
    """

    turn = str(client_message_id or "").strip()
    record = steer_taking_turn(runtime_root=runtime_root, session_id=session_id) if turn else None
    return record is not None and str(record.get("client_message_id") or "").strip() == turn


def _pid_is_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            import ctypes

            process_query_limited_information = 0x1000
            still_active = 259
            handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return False
                return exit_code.value == still_active
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _mark_active_complete(runtime_root: Path, session_id: str) -> None:
    path = _active_path(runtime_root, session_id)
    record = _read_json(path) or {}
    record.update(
        {
            "ok": True,
            "capability_id": CAPABILITY_ID,
            "execution_state": "completed",
            "session_id": session_id,
            "pid": os.getpid(),
            "updated_at": time.time(),
        }
    )
    _write_json_atomic(path, record)


def _turn_dir(runtime_root: Path, session_id: str) -> Path:
    return Path(runtime_root) / MISSION_CHAT_STEER_DIRNAME / safe_path_token(session_id, fallback="default")


def _active_path(runtime_root: Path, session_id: str) -> Path:
    return _turn_dir(runtime_root, session_id) / "active.json"


def _request_path(runtime_root: Path, session_id: str, client_message_id: str) -> Path:
    return _turn_dir(runtime_root, session_id) / "inbox" / f"{safe_path_token(client_message_id, fallback='default')}.json"


def _ack_path(runtime_root: Path, session_id: str, client_message_id: str) -> Path:
    return _turn_dir(runtime_root, session_id) / "ack" / f"{safe_path_token(client_message_id, fallback='default')}.json"


def _accepted_path(runtime_root: Path, session_id: str, client_message_id: str) -> Path:
    return _turn_dir(runtime_root, session_id) / "accepted" / f"{safe_path_token(client_message_id, fallback='default')}.json"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temp_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    temp_path.replace(path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        decoded = json.loads(path.read_text(encoding="utf-8"))
        return decoded if isinstance(decoded, dict) else None
    except Exception:
        return None


def _require_text(value: str | None, name: str) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{name} is required")
    return text

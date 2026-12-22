"""The cross-install leg (Gateway Stage 7): the peer params, one call to the paired install, and its answer
sent back to the sender as the request's reply (row ``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``:
no retry loop and no record; an install that does not answer is the reply).

Map: ``agent_runtime/running_work/dispatch/agent_chat_dispatch/__init__.py``.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import dial_installed_peer, register_process_state
from agent_runtime.running_work.dispatch.agent_chat_dispatch.outcome import KILL_GRACE_SECONDS, SERVE_STDOUT_EVENT, _detached_error_text, parse_reply_payload

logger = logging.getLogger(__name__)

__layer__ = "lanes"


#: Gateway Stage 7 (R8), the "bounded per-attempt dial timeout" half. How long
#: ONE attempt waits for a paired install to complete TCP, TLS and the peer
#: hello. Short on purpose: an install that is off, asleep or moved answers
#: nothing, and eight attempts at a generous timeout would take an hour to
#: converge on a fact that is knowable in seconds. It is not the budget for the
#: TURN — see :data:`~agent_runtime.serve.socket.serve_socket.ServeSocketClient.set_timeout`.
PEER_DIAL_TIMEOUT_SECONDS = 15.0


def build_peer_execute_params(dispatch_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    """The ``peer.agent_chat.execute`` params for one cross-install dispatch.

    * ``turn_request_id`` is derived from the DISPATCH ID, so B's reservation and turn journal
      answer a re-presented request ``idempotent_replay`` instead of running the agent twice.
    * The relay CHAIN does not travel. Locally the chain is seeded in-process by
      the handler and forwarded so depth and cycle detection run at B's
      chokepoint; across an install boundary it would be an assertion B cannot
      check, and a chain a sender can understate is a cycle guard that can be
      talked past. So a cross-install dispatch is a fresh chain root on B —
      which is what a DETACHED dispatch already is locally (the 2026-08-03 relay
      ruling), applied one boundary further out. The honest consequence is
      named in the plan's notes rather than hidden: A→B→A across two installs is
      not detected as a cycle by either side's guard.
    * There is no ``requested_by``: install B decides it for itself, from the
      connection. A ``clarify_token`` travels when the send answers B's question
      (plan agent-request-runs-on-its-targets-own-serve D6): it is B's ticket, and
      B takes it only from the peer whose turn asked (``chat_turn.peer_clarify_token``).
    """

    params: dict[str, Any] = {
        "turn_request_id": str(spec["client_message_id"]),
        "target": str(spec["remote_target"]),
        "message": str(spec["message"]),
        "max_seconds": float(spec["max_seconds"]),
    }
    if spec.get("title"):
        params["title"] = str(spec["title"])
    if spec.get("session_id"):
        params["session_id"] = str(spec["session_id"])
    if spec.get("new_session") is True:
        params["new_session"] = True
    if spec.get("clarify_token"):
        params["clarify_token"] = str(spec["clarify_token"])
    return params


def _remote_reply_payload(connection: Any, request_id: str) -> dict[str, Any] | None:
    """Read one accepted remote turn's frames to its exit, and parse the payload.

    Install A does here exactly what the local launcher does with a local turn,
    and that is the point: the ack is an ACCEPT (Stage 3's constraint — B's
    dispatcher answers the method lane inline, so it cannot run a turn there),
    and the turn's real output rides the per-request frame lane under the
    returned ``request_id``. The lines are re-joined and handed to
    :func:`~.outcome.parse_reply_payload`, which finds the handler's payload by its marker among
    whatever else the far turn printed.

    ``None`` means the connection ended before the exit frame. The caller treats
    that as TRANSPORT, not as a result, which is the whole R8 distinction.

    **The stdout event is called ``line``, not ``stdout``**, and this comment is
    here because the obvious guess is wrong and cost the Stage 7 acceptance a
    round: ``serve.py`` builds its two proxies as
    ``_LineFrameProxy(frames, "line")`` and ``_LineFrameProxy(frames, "stderr")``
    — the OUT stream is the unqualified one and only the error stream is named
    after itself. Spelled as a constant so the next reader is told rather than
    having to find it.
    """

    lines: list[str] = []
    while True:
        frame = connection.read_frame()
        if frame is None:
            return None
        if frame.get("id") != request_id:
            # Another request's frames, or a push on the same socket. Not ours.
            continue
        event = frame.get("event")
        if event == SERVE_STDOUT_EVENT:
            lines.append(str(frame.get("line") or ""))
        elif event == "exit":
            return {
                "payload": parse_reply_payload("\n".join(lines)),
                "code": frame.get("code"),
            }


def _call(connection: Any, rid: str, method: str, params: dict[str, Any]) -> dict[str, Any] | None:
    """Send one peer request and read to its answer frame; ``None`` if the edge ends first."""

    connection.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
    while True:
        frame = connection.read_frame()
        if frame is None:
            return None
        if frame.get("id") == rid and ("result" in frame or "error" in frame):
            return frame


def _cancel_params(dispatch_id: str, reason: str) -> dict[str, Any]:
    return {"dispatch_id": dispatch_id, "reason": str(reason or "operator_cancel")[:80]}


#: The outcome named when the paired install could not be reached.
REMOTE_UNREACHABLE_REASON = "peer_unreachable"

#: The requests whose peer call is open in THIS process: dispatch id -> (paired install id, sender root). What a
#: Stop reads to know whom to ask, and whose request it is; an entry lives exactly as long as its call.
_FAR: dict[str, tuple[str, str]] = {}
_FAR_LOCK = threading.Lock()


def _reset_far() -> None:
    with _FAR_LOCK:
        _FAR.clear()


register_process_state(__name__, _reset_far, holds=("_FAR",))


def far_request(dispatch_id: str) -> dict[str, str] | None:
    """``{dispatch_id, remote_install_id, sender_root}`` of a request whose peer call is open here, else None."""

    with _FAR_LOCK:
        held = _FAR.get(str(dispatch_id or ""))
    if held is None:
        return None
    return {"dispatch_id": str(dispatch_id), "remote_install_id": held[0], "sender_root": held[1]}


def request_remote_cancel(far: dict[str, str], *, reason: str) -> dict[str, Any]:
    """D1.07 S2: cancel a request whose turn runs on a PAIRED INSTALL -- ask that install, once.

    The far install's answer (``stopping`` / ``already_finished`` / ``not_running``) is returned as is;
    the request's reply is still what its turn's own frames report, so a turn stopped with partial
    output keeps it (owner ruling D1.07 b).
    """

    from agent_runtime.chat_turn import PEER_CHAT_CANCEL_METHOD
    from agent_runtime.vocabulary import PEER_CANCEL_OUTCOMES
    from agent_runtime.devices import peer_store_root

    dispatch_id, install_id = far["dispatch_id"], far["remote_install_id"]
    answer: dict[str, Any] = {"dispatch_id": dispatch_id, "remote_install_id": install_id, "reason": reason}
    try:
        connection, _hello = dial_installed_peer(
            peer_store_root(), install_id, timeout_seconds=PEER_DIAL_TIMEOUT_SECONDS
        )
    except Exception as exc:  # every dial failure is transport
        return {**answer, "outcome": REMOTE_UNREACHABLE_REASON, "detail": f"{type(exc).__name__}: {exc}"[:200]}
    try:
        frame = _call(connection, f"peer-cancel-{dispatch_id}", PEER_CHAT_CANCEL_METHOD,
                      _cancel_params(dispatch_id, reason))
    except Exception as exc:
        frame = None
        answer["detail"] = f"{type(exc).__name__}: {exc}"[:200]
    finally:
        try:
            connection.close()
        except Exception:  # pragma: no cover - defensive
            pass
    if frame is None:
        return {**answer, "outcome": REMOTE_UNREACHABLE_REASON}
    if "error" in frame:
        error = frame.get("error") or {}
        return {**answer, "outcome": "peer_refused",
                "detail": str((error.get("data") or {}).get("reason") or error.get("message") or "")[:200]}
    peer_outcome = str((frame.get("result") or {}).get("outcome") or "")
    if peer_outcome not in PEER_CANCEL_OUTCOMES:
        return {**answer, "outcome": "peer_refused", "detail": f"unknown outcome {peer_outcome!r}"[:200]}
    return {**answer, "outcome": peer_outcome}


def claim_far_call(dispatch_id: str, install_id: str, sender_root: str) -> bool:
    """Take the one call this process may have open for a request; False while one is."""

    with _FAR_LOCK:
        if dispatch_id in _FAR:
            return False
        _FAR[dispatch_id] = (install_id, sender_root)
    return True


def release_far_call(dispatch_id: str) -> None:
    with _FAR_LOCK:
        _FAR.pop(dispatch_id, None)


def start_far_request(dispatch_id: str, spec: dict[str, Any], request: dict[str, Any],
                      reply: Callable[[dict[str, Any], dict[str, Any]], Any]) -> None:
    """Make the request's one peer call on a thread of its own; ``reply(request, result)`` tells the sender."""

    with _FAR_LOCK:
        _FAR[dispatch_id] = (str(spec["remote_install_id"]), str(request.get("sender_root") or ""))
    threading.Thread(target=_far_call, args=(dispatch_id, spec, request, reply), daemon=True,
                     name=f"agent-request-far-{dispatch_id[:28]}").start()


def _far_call(dispatch_id: str, spec: dict[str, Any], request: dict[str, Any],
              reply: Callable[[dict[str, Any], dict[str, Any]], Any]) -> None:
    try:
        result = far_result(dispatch_id, spec)
    except Exception as exc:  # the sender is told rather than left waiting
        logger.exception("request %s to a paired install failed", dispatch_id)
        result = {"state": "error", "error": f"the request to the paired install failed: {type(exc).__name__}: {exc}"}
    finally:
        with _FAR_LOCK:
            _FAR.pop(dispatch_id, None)
    reply(request, result)


def far_result(dispatch_id: str, spec: dict[str, Any], *, sent: Callable[[], Any] = lambda: None,
               asked: bool | None = None) -> dict[str, Any] | None:
    """One ``peer.agent_chat.execute`` call: dial, ack, read the turn's frames; what came back, as a reply result.

    ``asked`` (whether an earlier call got as far as sending it; ``sent`` is told when this one does) is a caller that
    asks again: for it None says the turn goes on there, or that the call ended before it was answered. An install that
    keeps the answer for a later call is not waited on past the first seconds (a refusal, a quick turn)."""

    from agent_runtime.chat_turn import PEER_CHAT_EXECUTE_METHOD
    from agent_runtime.devices import peer_store_root

    install_id = str(spec["remote_install_id"])
    display = str(spec.get("remote_display_name") or install_id)
    remote = {"install_id": install_id}
    try:
        connection, _hello = dial_installed_peer(peer_store_root(), install_id,
                                                 timeout_seconds=PEER_DIAL_TIMEOUT_SECONDS)
    except Exception as exc:
        return {"state": "error", "remote": {**remote, "reason": REMOTE_UNREACHABLE_REASON},
                "error": (f"{display} did not answer ({REMOTE_UNREACHABLE_REASON}): {type(exc).__name__}: {exc}"[:400]
                          + ". The install may be off, asleep, or moved; send again later.")}
    try:
        sent()
        ack = _call(connection, f"peer-exec-{dispatch_id}", PEER_CHAT_EXECUTE_METHOD,
                    build_peer_execute_params(dispatch_id, spec))
        if ack is None and asked is not None:
            return None
        if ack is None:
            return {"state": "unknown", "remote": remote,
                    "error": f"the connection to {display} closed before it accepted the request; it may have run."}
        if "error" in ack:
            error = ack["error"] or {}
            return {"state": "error", "remote": {**remote, "reason": str((error.get("data") or {}).get("reason") or "")},
                    "error": f"{display} refused the request: {str(error.get('message') or 'no reason given')[:300]}"}
        result = ack.get("result") or {}
        keeps = asked is not None and "answer" in result
        if result.get("idempotent_replay") and keeps:
            return _as_result(result["answer"], remote, bool(result["answer"].get("ok"))) if result["answer"] else None
        if result.get("idempotent_replay"):
            return {"state": "unknown", "remote": {**remote, "reason": "peer_turn_replayed"},
                    "error": f"{display} already ran this request; its answer is in the thread on that install."}
        connection.set_timeout(_QUICK_SECONDS if keeps else float(spec["max_seconds"]) + KILL_GRACE_SECONDS)
        try:
            answered = _remote_reply_payload(connection, str(result.get("request_id") or ""))
        except OSError:
            if not keeps:
                raise
            answered = None
    finally:
        try:
            connection.close()
        except Exception:  # pragma: no cover - defensive
            pass
    payload = (answered or {}).get("payload")
    if payload is None and keeps:
        return None
    if payload is None:
        return {"state": "unknown", "remote": remote,
                "error": f"{display} ran the turn but no reply came back; anything it wrote is in its own thread."}
    return _as_result(payload, remote, bool(payload.get("ok")) and answered.get("code") == 0)


#: How long the first call to an install that keeps its answers stays on for a refusal or a quick turn.
_QUICK_SECONDS = 3.0


def _as_result(payload: dict[str, Any], remote: dict[str, Any], ok: bool) -> dict[str, Any]:
    from agent_runtime.chat_turn import TurnVisibility

    return {
        "state": "completed" if ok else state if (state := payload.get("state")) in ("cancelled", "unknown") else "error",
        "reply": str(payload.get("reply") or ""),
        "error": str(payload.get("error") or "") if ok else _detached_error_text(payload),
        "target_session_id": str(payload.get("session_id") or payload.get("chat_session_id") or ""),
        "visibility": TurnVisibility.from_payload(payload).as_dict(),
        "remote": remote,
        # B's question and the token B minted for it, so the reply hands the asker a token to answer by (D6).
        "clarify_request": payload.get("clarify_request"),
        "media": payload.get("media"),  # the handles B minted for the pictures its reply names
        "background_jobs": payload.get("background_jobs"),
    }


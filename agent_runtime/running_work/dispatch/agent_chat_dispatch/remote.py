"""The cross-install leg (Gateway Stage 7): the peer params, the frame reader, the dial / ack / read / settle loop.

Map: ``agent_runtime/running_work/dispatch/agent_chat_dispatch/__init__.py``.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from agent_runtime.running_work.dispatch.peer_dialler import dial_installed_peer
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


#: The gap between dial attempts. Deliberately flat rather than exponential:
#: the case this cap exists for is a machine that is off, and backing off
#: geometrically would turn a converge-in-a-minute answer into a converge-in-an-
#: hour one for no information gained. With the cap at
#: ``MAX_DELIVERY_ATTEMPTS`` an offline install settles in roughly two minutes,
#: which is the same order as the local lane's own attempt-cap convergence.
PEER_RETRY_BACKOFF_SECONDS = 5.0


def build_peer_execute_params(dispatch_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    """The ``peer.agent_chat.execute`` params for one cross-install dispatch.

    The mirror of the local leg's door arguments (:func:`~.native.turn_args`), and the
    differences between the two are the whole of what "the far side runs it" costs:

    * ``turn_request_id`` is derived from the DISPATCH ID rather than minted per
      attempt, and that is what makes R8's retry posture safe. A dial that dies
      after install B accepted the turn is a transport failure the sender must
      retry; if each retry carried a fresh id, B would run the turn again. With
      the dispatch's own id, B's reservation and its turn journal answer the
      second attempt ``idempotent_replay`` with the first attempt's ack — the
      exactly-once property Stage 3 built, used here for the first time by
      something that actually retries. It is the same derivation
      ``dispatch_store.delivery_client_message_id`` uses on the sender's own
      side, for the same reason.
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

    from agent_runtime.running_work.dispatch.dispatch_store.models import dispatch_turn_request_id

    params: dict[str, Any] = {
        "turn_request_id": str(spec.get("client_message_id") or dispatch_turn_request_id(dispatch_id)),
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


def _durable_cancel_reason(dispatch_id: str) -> str:
    from agent_runtime.running_work.dispatch import dispatch_store

    return str((dispatch_store.get_dispatch(dispatch_id) or {}).get("cancel_requested") or "")


def request_remote_cancel(row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """D1.07 S2: cancel a dispatch whose turn runs on a PAIRED INSTALL -- ask the owner.

    Any process on this install may ask; the row is the only state it needs. The
    durable mark is written FIRST (as the local leg's mark is): this row's own
    supervisor (:class:`RemoteDispatch`, wherever it runs) reads it before each
    attempt and right after an accept, so it never re-sends the execute after a
    Stop, and a cancel racing an attempt is caught by one side. Then ONE dial at
    :data:`PEER_DIAL_TIMEOUT_SECONDS`, no retry loop: an install that cannot be
    reached is answered ``peer_unreachable`` (the row stays ``running`` and its
    supervisor settles it at its next boundary). The far install's answer --
    ``stopping`` / ``already_finished`` / ``not_running`` -- is returned as is;
    the row's terminal state is still the one the turn's own frames report, so a
    turn stopped with partial output keeps it (owner ruling D1.07 b).
    """

    from agent_runtime.running_work.dispatch import dispatch_store
    from agent_runtime.chat_turn import PEER_CHAT_CANCEL_METHOD
    from agent_runtime.devices import peer_store_root
    from agent_runtime.devices import PEER_CANCEL_OUTCOMES

    dispatch_id = str(row.get("dispatch_id") or "")
    install_id = str(row.get("remote_install_id") or "")
    answer: dict[str, Any] = {"dispatch_id": dispatch_id, "remote_install_id": install_id, "reason": reason}
    if not dispatch_store.request_dispatch_cancel(dispatch_id, reason):
        settled = dispatch_store.get_dispatch(dispatch_id) or row
        return {**answer, "outcome": "already_finished", "state": settled.get("state")}
    try:
        connection, _hello = dial_installed_peer(
            peer_store_root(), install_id, timeout_seconds=PEER_DIAL_TIMEOUT_SECONDS
        )
    except Exception as exc:  # every dial failure is transport (see RemoteDispatch.run)
        return {**answer, "outcome": dispatch_store.REMOTE_UNREACHABLE_REASON,
                "detail": f"{type(exc).__name__}: {exc}"[:200]}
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
        return {**answer, "outcome": dispatch_store.REMOTE_UNREACHABLE_REASON}
    if "error" in frame:
        error = frame.get("error") or {}
        return {**answer, "outcome": "peer_refused",
                "detail": str((error.get("data") or {}).get("reason") or error.get("message") or "")[:200]}
    peer_outcome = str((frame.get("result") or {}).get("outcome") or "")
    if peer_outcome not in PEER_CANCEL_OUTCOMES:
        return {**answer, "outcome": "peer_refused", "detail": f"unknown outcome {peer_outcome!r}"[:200]}
    return {**answer, "outcome": peer_outcome}


def _run_remote_dispatch(dispatch_id: str, spec: dict[str, Any]) -> None:
    """Perform a dispatch whose target lives on a PAIRED INSTALL (Stage 7).

    The substitution is for the local native turn and for nothing else. The row was
    written before this ran, is written again when this finishes, and the
    delivery drain forges the answer into the sender's chat afterwards — all
    unchanged. What changes is that the turn happens on install B, under B's
    admission rules, recorded in B's own chat store.

    **R8's posture, and the one line that decides which class a failure is in.**
    A failure to REACH the install is transport: nothing was refused, nothing
    ran, and the same attempt tomorrow might work — so it costs an attempt out
    of :data:`~agent_runtime.running_work.dispatch.dispatch_store.MAX_DELIVERY_ATTEMPTS` and retries.
    A failure the far install ANSWERED with is deterministic: an unknown
    persona, an admission refusal, a revoked edge are pure functions of B's
    state that another attempt cannot change, so the row settles immediately —
    the same fail-fast rule ``_terminal_forge_rejections`` applies on the
    delivery side, and for the same reason (burning eight attempts ends with the
    operator reading "attempts ran out" instead of the verdict that happened).

    The attempts are spent HERE, inside one supervised run, rather than by
    re-queueing the row on the drain's cadence. That holds a slot on the
    dispatch pool for as long as the retries take — which is the honest cost and
    a small one: a LOCAL dispatch holds its slot for the whole of a
    thirty-minute turn, so a remote one holding it for two minutes of dialling
    is well inside what the cap already admits. The alternative wanted a durable
    copy of the spec, a second claim protocol and a second attempt counter on a
    row that already has one, to buy a property (surviving a serve restart
    mid-dial) that the local lane does not have either.

    :class:`RemoteDispatch` carries the run: the loop, one attempt, and the
    three ways it settles.
    """

    RemoteDispatch.for_spec(dispatch_id, spec).run()


@dataclass
class RemoteDispatch:
    """One cross-install dispatch's attempts. The fields are what every attempt reads."""

    dispatch_id: str
    spec: dict[str, Any]
    install_id: str
    display: str
    budget: float
    params: dict[str, Any]
    root: Any
    failures: list[str] = field(default_factory=list)
    attempts: int = 0

    @classmethod
    def for_spec(cls, dispatch_id: str, spec: dict[str, Any]) -> RemoteDispatch:
        from agent_runtime.devices import peer_store_root

        install_id = str(spec["remote_install_id"])
        return cls(
            dispatch_id=dispatch_id,
            spec=spec,
            install_id=install_id,
            display=str(spec.get("remote_display_name") or install_id),
            budget=float(spec["max_seconds"]),
            params=build_peer_execute_params(dispatch_id, spec),
            root=peer_store_root(),
        )

    def run(self) -> None:
        """Attempt until one settles the row, or the cap does."""

        from agent_runtime.running_work.dispatch import dispatch_store

        while self.attempts < dispatch_store.MAX_DELIVERY_ATTEMPTS:
            if self._settle_if_cancelled():
                return
            self.attempts += 1
            try:
                connection, _hello = dial_installed_peer(
                    self.root, self.install_id, timeout_seconds=PEER_DIAL_TIMEOUT_SECONDS
                )
            except Exception as exc:
                # The dialler raises ``ConnectionError`` for every unreachable
                # endpoint and for a revoked or credential-less row. The revoked
                # case is already refused deterministically at send time, so what
                # reaches here is transport — and anything else that raises out of a
                # dial is transport too, because a dial that raised did not run a
                # turn.
                self._retry(f"{type(exc).__name__}: {exc}")
                continue
            if self._attempt(connection):
                return
        self._settle_unreachable()

    def _retry(self, reason: str, *, backoff: bool = True) -> None:
        """One transport failure: recorded, and slept off unless it was the last attempt."""

        from agent_runtime.running_work.dispatch import dispatch_store

        self.failures.append(f"attempt {self.attempts}: {reason}")
        if backoff and self.attempts < dispatch_store.MAX_DELIVERY_ATTEMPTS:
            time.sleep(PEER_RETRY_BACKOFF_SECONDS)

    def _attempt(self, connection: Any) -> bool:
        """One dialled attempt: send, read the ack, settle or read the turn. True = settled."""

        try:
            ack = self._send_and_ack(connection)
            if ack is None:
                self._retry("the edge closed before an ack")
                return False
            if "error" in ack:
                # THE far install answered. Deterministic — settle now.
                self._settle_refused(ack["error"] or {})
                return True
            result = ack.get("result") or {}
            # **A REPLAY carries no frames, and waiting for them is a hang.**
            # Found by the acceptance rather than reasoned to: B's per-request
            # frames go to the sink of the connection that ASKED, so a turn
            # started on a socket that then died emits nothing on the socket
            # that retries — the reader would sit until its own timeout for an
            # exit frame that already happened somewhere else. This arm is
            # reached exactly when the retry posture worked (the same
            # ``turn_request_id`` stopped B running the agent twice), so it is
            # the success path of the property, not an error path.
            if result.get("idempotent_replay"):
                return self._settle_replay(result)
            # Accepted, fresh. The turn's own budget governs the read from here
            # — the dial timeout was about reaching the machine, not about how
            # long its agent may think.
            connection.set_timeout(self.budget + KILL_GRACE_SECONDS)
            request_id = str(result.get("request_id") or "")
            if not request_id:  # pragma: no cover - the ack always carries one
                self._retry("the ack named no request id", backoff=False)
                return False
            self._forward_cancel_if_marked(connection)
            answered = _remote_reply_payload(connection, request_id)
        except Exception as exc:
            self._retry(f"{type(exc).__name__}: {exc}")
            return False
        finally:
            try:
                connection.close()
            except Exception:  # pragma: no cover - defensive
                pass
        if answered is None:
            # The edge died mid-turn. Retrying is SAFE and this is the reason
            # ``turn_request_id`` is derived from the dispatch id: the next
            # attempt presents the same key, and B replays its first ack rather
            # than running the agent twice.
            self._retry("the edge closed mid-turn")
            return False
        self._settle_payload(answered)
        return True

    def _send_and_ack(self, connection: Any) -> dict[str, Any] | None:
        from agent_runtime.chat_turn import PEER_CHAT_EXECUTE_METHOD

        return _call(connection, f"peer-exec-{self.dispatch_id}", PEER_CHAT_EXECUTE_METHOD, self.params)

    def _settle_if_cancelled(self) -> bool:
        """A Stop reached this row (D1.07): send nothing more. True = settled."""

        from agent_runtime.running_work.dispatch import dispatch_store

        reason = _durable_cancel_reason(self.dispatch_id)
        if not reason:
            return False
        asked = ", which was asked to stop any turn it had started" if self.attempts else ""
        dispatch_store.record_completion(
            self.dispatch_id,
            state=dispatch_store.STATE_CANCELLED,
            error=f"the dispatch was cancelled ({reason}); nothing further was sent to {self.display}{asked}",
            remote={"install_id": self.install_id, "attempts": self.attempts, "reason": "cancelled"},
            only_if_running=True,
        )
        return True

    def _forward_cancel_if_marked(self, connection: Any) -> None:
        """A Stop that landed while this attempt was being accepted goes to B on this edge.

        The canceller's own dial may have reached B before B accepted the turn
        (``not_running``); this side reads the mark after the accept, so B is told
        here. Its answer frame carries another id and the frame reader skips it;
        the turn's own exit frame settles the row.
        """

        from agent_runtime.chat_turn import PEER_CHAT_CANCEL_METHOD

        reason = _durable_cancel_reason(self.dispatch_id)
        if reason:
            connection.send({"jsonrpc": "2.0", "id": f"peer-cancel-{self.dispatch_id}",
                             "method": PEER_CHAT_CANCEL_METHOD,
                             "params": _cancel_params(self.dispatch_id, reason)})

    def _settle_refused(self, error: dict[str, Any]) -> None:
        from agent_runtime.running_work.dispatch import dispatch_store

        reason = str((error.get("data") or {}).get("reason") or "")
        dispatch_store.record_completion(
            self.dispatch_id,
            state=dispatch_store.STATE_ERROR,
            error=(
                f"{self.display} refused the request: "
                f"{str(error.get('message') or 'no reason given')[:300]}"
            ),
            remote={
                "install_id": self.install_id,
                "attempts": self.attempts,
                "reason": reason or "peer_refused",
            },
        )

    def _settle_replay(self, result: dict[str, Any]) -> bool:
        from agent_runtime.running_work.dispatch import dispatch_store

        if not result.get("settled"):
            # Accepted by an earlier attempt and STILL RUNNING over there.
            # Nothing to read and nothing to fix; another attempt after the
            # backoff may find it settled.
            self._retry(f"the turn is still running on {self.display}")
            return False
        code = result.get("exit_code")
        dispatch_store.record_completion(
            self.dispatch_id,
            state=dispatch_store.STATE_COMPLETED if code == 0 else dispatch_store.STATE_ERROR,
            error="" if code == 0 else f"{self.display} ran the turn and it ended with code {code}.",
            # Honest about what is NOT here: the reply text went to the
            # connection that started the turn, and that connection is gone.
            # The thread on the other install has it.
            reply=(
                f"[{self.display} ran this turn on an earlier attempt; its "
                "answer is in the thread on that install — the "
                "connection that carried it did not survive.]"
            ),
            remote={
                "install_id": self.install_id,
                "attempts": self.attempts,
                "reason": "peer_turn_replayed",
            },
        )
        return True

    def _settle_payload(self, answered: dict[str, Any]) -> None:
        from agent_runtime.running_work.dispatch import dispatch_store
        from agent_runtime.chat_turn import TurnVisibility

        payload = answered["payload"]
        remote = {"install_id": self.install_id, "attempts": self.attempts}
        if payload is None and self._settle_if_cancelled():
            # Stopped before it wrote a reply: the cancel decides the row. A turn
            # that DID reply keeps its reply below, partial or not (ruling b).
            return
        if payload is None:
            dispatch_store.record_completion(
                self.dispatch_id,
                state=dispatch_store.STATE_UNKNOWN,
                error=(
                    f"{self.display} ran the turn and its process exited with code "
                    f"{answered['code']} without a reply payload; the outcome is "
                    "unknown. Anything it wrote is in its own chat thread."
                ),
                remote=remote,
            )
            return
        ok = bool(payload.get("ok")) and answered["code"] == 0
        dispatch_store.record_completion(
            self.dispatch_id,
            state=dispatch_store.STATE_COMPLETED if ok else dispatch_store.STATE_ERROR,
            reply=str(payload.get("reply") or ""),
            error="" if ok else _detached_error_text(payload),
            target_session_id=str(payload.get("session_id") or payload.get("chat_session_id") or ""),
            total_tokens=payload.get("total_tokens"),
            visibility=TurnVisibility.from_payload(payload).as_dict(),
            remote=remote,
            # Stage P4 (R-P3). The far install minted these — it is the only one
            # that could, because a handle is a digest of bytes it alone holds —
            # and this is the ONLY moment they are in reach of the row that has
            # to outlive them. The reply text lands in the sender's transcript
            # with `MEDIA:` lines naming paths on B's disk; without the map, A's
            # media scope can never name those pictures and every fetch answers
            # `unknown_handle`. Read here, validated by `dispatch_store` (shape)
            # and by `media_handles` (grammar, allowlist, cap) — never trusted.
            media=payload.get("media"),
            # B's question and the token B minted for it, so the delivery hands the asker a token
            # to answer by (D6); without it a far question arrived as text with nothing to bind.
            clarify_request=payload.get("clarify_request"),
        )

    def _settle_unreachable(self) -> None:
        # Every attempt was transport. R8's cap, converging on a terminal answer the
        # sender is actually TOLD — see ``dispatch_store.REMOTE_UNREACHABLE_REASON``
        # for why this is not a ``dropped`` delivery.
        from agent_runtime.running_work.dispatch import dispatch_store

        logger.info(
            "dispatch %s: %s unreachable after %d attempts",
            self.dispatch_id,
            self.install_id,
            self.attempts,
        )
        dispatch_store.record_completion(
            self.dispatch_id,
            state=dispatch_store.STATE_ERROR,
            error=(
                f"{self.display} did not answer: {self.attempts} attempts over "
                f"~{self.attempts * PEER_RETRY_BACKOFF_SECONDS:.0f}s reached no endpoint on "
                f"its paired row ({dispatch_store.REMOTE_UNREACHABLE_REASON}). The "
                "install may be off, asleep, or moved to a new address — its "
                f"operator re-runs `harness gateway peers pair` to update it. Last: "
                f"{self.failures[-1][:200] if self.failures else 'no detail'}"
            ),
            remote={
                "install_id": self.install_id,
                "attempts": self.attempts,
                "reason": dispatch_store.REMOTE_UNREACHABLE_REASON,
            },
        )

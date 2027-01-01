"""The serve's request dispatch: a frame no op claims, and ``cancel``.

A response frame resolves its waiter; a JSON-RPC frame goes to the method lane
with its :class:`~agent_runtime.serve.RpcContext`; anything else is an argv
request admitted onto the pool (refused while draining). ``cancel`` withdraws
the asker's own queued request. Composed into
:class:`~agent_runtime.serve_process.handle_message.MessageHandling`.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from agent_runtime.serve_process.argv_lane import _ArgvRequest
from agent_runtime.serve_process.constants import DRAINING_EXIT_CODE
from agent_runtime.serve_process.lanes import argv_label
from agent_runtime.serve_process.manifest import _is_gateway
from agent_runtime.vocabulary import CALLER_UNKNOWN

__layer__ = "lanes"

__all__ = [
    "RequestDispatch",
]


class RequestDispatch:
    """The request half of the dispatcher: the method lane, the argv lane and ``cancel``."""

    def _op_cancel(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        cancel_id = message.get("id")
        cancel_id = cancel_id.strip() if isinstance(cancel_id, str) else ""
        if not cancel_id:
            sink.emit(
                {
                    "id": None,
                    "event": "error",
                    "error": "invalid_request",
                    "detail": 'cancel needs {"op": "cancel", "id": "<request id>"}',
                }
            )
            return None
        # Scoped to the asker's OWN work: the inflight table is keyed
        # per owner, so one client can neither cancel nor even observe
        # another's request id.
        owner = self._owner_of(connection)
        cancel_key = (
            cancel_id if owner == "stdio" else f"{owner}:{cancel_id}"
        )
        with self.inflight_lock:
            future = self.inflight_futures.get(cancel_key)
            running_request = self.inflight.get(cancel_key)
            known = running_request is not None
        if future is not None and future.cancel():
            with self.inflight_lock:
                self.inflight.pop(cancel_key, None)
                self.inflight_futures.pop(cancel_key, None)
            sink.emit(
                {
                    "id": cancel_id,
                    "event": "exit",
                    "code": 130,
                    "cancelled": True,
                }
            )
        else:
            # Already running (uninterruptible) or unknown — the
            # side effect may still land; mutation verbs' own
            # --issued-at replay guard is what makes that safe.
            sink.emit(
                {
                    "id": cancel_id,
                    "event": "cancel_denied",
                    "state": "running" if known else "unknown",
                }
            )
        return None

    def _handle_request(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        """A frame no op claims: a paired device's chat link (``gw``), the METHOD lane if it is JSON-RPC, else argv."""

        from agent_runtime.vocabulary import is_response_frame, resolve_response
        from agent_runtime.serve_methods import is_rpc_frame

        if is_response_frame(message):
            # A client's ANSWER to a request this runtime sent it (the Launcher's
            # app functions, Stage 7). Never answered back: an error frame for a
            # response nobody waits on would be a reply to a reply.
            resolve_response(message, sink)
            return None
        if "gw" in message and self.gateway_relays.serves(connection):
            self.gateway_relays.handle(message["gw"], sink, connection)
        elif is_rpc_frame(message):
            self._dispatch_rpc(message, sink, connection)
        else:
            self._dispatch_argv_request(message, sink, connection)
        return None

    def _dispatch_rpc(self, message: dict[str, Any], sink: Any, connection: Any) -> None:
        # ── the METHOD lane ─────────────────────────────────────────────
        #
        # Named JSON-RPC 2.0 methods, BESIDE the argv lane rather than
        # instead of it (decision doc §3 / launcher `fa2226750`). The argv
        # lane below is unchanged and stays the fallback: it has never sent
        # `jsonrpc` or `method`, so nothing that used to reach it can be
        # captured here, and nothing about its frames or exit codes moves.
        #
        # Answered INLINE, like `ping` / `version` / `connections` and
        # unlike an argv request. The pool exists for handlers that block —
        # streams, generations — and these methods touch a handful of small
        # JSON files under the office lock and are done in microseconds.
        #
        # It is also why the lane is not refused while draining, and the
        # test that matters here is NOT "is it a read": `runtime.office.
        # upsert` mutates and is still answered. A drain refuses new WORK so
        # in-flight work can land, and the work it is protecting is the kind
        # that can be CUT OFF HALF-DONE — a stream whose frames stop
        # when the process exits. An inline handler cannot be:
        # `OfficeStore` has written the actor file atomically and released
        # the lock before the ack is emitted, and the replacement runtime
        # reads that same file. Refusing it would fail an operator's drag
        # during a restart to protect against a loss that cannot occur.
        # `version` and `ping` are answered throughout for the same reason.
        # (Pinned by `test_a_write_during_a_drain_lands_because_it_cannot_be
        # _cut_off_half_done` in tests/agent_runtime/test_serve_rpc_office_
        # upsert.py — this is a decision, not an oversight.)
        #
        # The handler is told WHO asked, not just what. All of it comes
        # from this frame's own dispatch — ``sink`` is the stable
        # per-connection writer ``_sink_for`` hands out, and ``connection``
        # is None exactly on stdio. Nothing here is office-specific: it is
        # the argument a method needs before it can push to its caller
        # LATER, which request/response methods simply ignore.
        #
        # ``caller`` is the AUTHORIZATION half (chokepoint plan, Stage A2),
        # and this is the ONE place a live connection becomes one. It is
        # derived from the connection object the transport handed us — never
        # from ``message`` — so no field a client can type reaches the front
        # door's predicate. ``caller_for_connection`` reads the connection's
        # own ``authenticated`` flag, which is set only after
        # ``verify_hello_proof``, so the socket lane's identity is proven
        # here rather than assumed, and stdio's is the process owner's.
        #
        # ``spawn_reply`` is the seam onto the pool (``lanes.ArgvLanes``),
        # bound to THIS frame's sink.
        from agent_runtime.serve_methods import caller_for_connection
        from agent_runtime.devices import drop_session_remote_callers
        from agent_runtime.serve_methods import handle_request, remote_connection
        from agent_runtime.serve_methods import RpcContext, is_deferred

        rpc_frame = handle_request(
            message,
            RpcContext(
                # The ROUTING key, not the bare ``conn-N``: the speech, office, peer-directory,
                # suggestion and Launcher-answerer registries key on it (route_owner's docstring).
                connection_key=self._push_key(connection),
                transport=getattr(connection, "transport", "stdio"),
                emit=sink.emit,
                caller=caller_for_connection(connection),
                computer_binding=getattr(connection, "computer_binding", None),
                phone_account_scope=getattr(self, "phone_account_scope", None) if connection is None else None,
                spawn_reply=partial(self._spawn_reply, sink),
                launcher_request=self._launcher_requester(connection, sink),
                work_executor=partial(getattr, self, "work_executor", None),
                console_suggestions=self._console_suggestions_service,
                provider_signins=self._provider_signins_service,
                speech=self._speech_service, discussions=partial(getattr, self, "discussion_owner", None),
                reverse_lanes=partial(getattr, self, "reverse_lanes", None),
                disconnect=getattr(connection, "close", None),
                lend_turn_token=None if connection is None else partial(
                    self.turn_requesters.lend, holder=self._owner_of(connection)),
                turn_chat=self.turn_requesters.chat_for_token,
                hold=None if connection is None else partial(self._hold_for, connection),
                gateway_listener=getattr(self, "gateway_listener", None),
                close_remote_callers=partial(drop_session_remote_callers, self, remote=remote_connection),
            ),
        )
        # The ONE frame this lane does not write: the handler took the
        # deferral and the worker owns the reply now. Compared by
        # identity, so no result a handler builds can land here.
        if not is_deferred(rpc_frame):
            sink.emit(rpc_frame)

    def _dispatch_argv_request(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> None:
        if _is_gateway(connection):
            # THE ARGV LANE IS NOT REACHABLE FROM A DEVICE, and this is the
            # load-bearing refusal of the whole stage. The front-door tier
            # gate (`authorize_call`) sits on the METHOD lane; the argv lane
            # runs `harness <anything>` through the CLI dispatcher, where a
            # tier declaration does not exist and every verb is the local
            # operator's. Without this line a `read`-tier device refused
            # `runtime.agent.retire` on the method lane could simply send
            # `{"argv": ["harness", "agent", "retire", ...]}` and be obeyed —
            # the gate would be real and bypassable in one frame.
            #
            # This is a refusal rather than a second gate on purpose. Gating
            # argv would mean deciding a tier for every CLI verb this repo
            # has and keeping that map correct forever, which is the
            # duplicated-authority shape this stack keeps retiring. A device
            # has the method lane.
            sink.emit(
                {
                    "id": message.get("id") if isinstance(message.get("id"), str) else None,
                    "event": "error",
                    "error": "argv_lane_unavailable",
                    "detail": (
                        "the argv lane is the local console's; a paired "
                        "device calls JSON-RPC methods"
                    ),
                }
            )
            return
        rid = message.get("id")
        argv = message.get("argv")
        if (
            not isinstance(rid, str)
            or not rid.strip()
            or not isinstance(argv, list)
            or not argv
            or not all(isinstance(item, str) for item in argv)
        ):
            sink.emit(
                {
                    "id": rid if isinstance(rid, str) else None,
                    "event": "error",
                    "error": "invalid_request",
                    "detail": 'request needs {"id": "<non-empty>", "argv": ["harness", …]}',
                }
            )
            return
        request = _ArgvRequest(
            rid.strip(),
            [str(item) for item in argv],
            owner=self._owner_of(connection),
            sink=None if connection is None else sink,
        )
        relayed = "turn_authority" in message
        # The chat kept with the token, never one the frame names. Read first: a turn that ends in between is refused.
        # MUTATION: take the frame's own and test_a_relayed_command_acts_in_the_chat_its_token_was_lent_for reddens.
        chat, started_by = self.turn_requesters.chat_for_token(message["turn_authority"]) if relayed else (None, "")
        requester = self._argv_requester(message, connection)
        if requester is None or (relayed and (not chat or started_by == CALLER_UNKNOWN)):
            # A turn's shell relays with its turn's token; a token no running turn holds (an ended turn, a guess,
            # another shell's copy gone stale) runs nothing, never as the machine owner. Nor does one that stands for
            # nobody: a guest's turn, another agent's request.
            # MUTATION: drop the kind and test_a_relayed_command_acts_in_the_chat_its_token_was_lent_for reddens.
            sink.emit({"id": rid, "event": "error", "error": "turn_authority_invalid",
                       "detail": "this command came from an agent's turn that has ended or is unknown; nothing ran"})
            return
        request.requester = requester
        request.relayed_session = chat
        self._submit_request(request, sink)

    def _argv_requester(self, message: dict[str, Any], connection: Any) -> Any:
        """Who an argv frame runs as: the turn requester its ``turn_authority`` names, else its connection's caller;
        ``None`` for a token no running turn holds."""

        from agent_runtime.serve_methods import caller_for_connection

        if "turn_authority" in message:
            # MUTATION: fall back to the connection's caller here and test_a_session_token_no_turn_holds_is_refused
            # sees the verb run as the machine owner.
            return self.turn_requesters.requester_for_token(message.get("turn_authority"))
        return caller_for_connection(connection)

    def _refuse_while_draining(self, rid: str, sink: Any) -> None:
        # Refused, and ACCOUNTED: the count lands on the terminal
        # drain frame, so "the restart dropped work" is a number an
        # operator can read rather than an inference.
        self.drain_state.note_refused()
        sink.emit(
            {
                "id": rid,
                "event": "draining",
                "detail": (
                    "serve is draining and is not accepting new requests; "
                    "reconnect to the replacement runtime"
                ),
                "drain_ms": self.drain_state.elapsed_ms(),
            }
        )
        # Terminal frame too: a client that predates the `draining`
        # event is waiting for an `exit` and would otherwise hang
        # for the life of its request.
        sink.emit(
            {
                "id": rid,
                "event": "exit",
                "code": DRAINING_EXIT_CODE,
                "draining": True,
            }
        )

    def _submit_request(self, request: _ArgvRequest, sink: Any) -> None:
        with self.inflight_lock:
            if self.drain_state is not None:
                self._refuse_while_draining(request.rid, sink)
                return
            if request.key in self.inflight:
                sink.emit(
                    {
                        "id": request.rid,
                        "event": "error",
                        "error": "duplicate_request_id",
                        "detail": "a request with this id is still in flight",
                    }
                )
                return
            self.inflight[request.key] = request
        self.pump_bell.set()
        future = self.pool.submit(self._run, request, label=argv_label(request.argv))
        with self.inflight_lock:
            # _run may already have finished and popped the request;
            # only track the future while the request is in flight so
            # the registry cannot leak completed entries.
            if request.key in self.inflight:
                self.inflight_futures[request.key] = future

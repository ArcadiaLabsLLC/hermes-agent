"""The pool lanes: one argv request run end to end, and the two seams the METHOD
lane uses to put work on the same pool (a whole chat turn; a deferred reply).

``_run`` is ADMIT (the running stamp and the request's contextvars), then
EXECUTE (the poll-cache replay or the dispatch, under the request's own home
and cancel scope), then REPLY (settle, flush, account, the exit frame). One
implementation for both lanes: an RPC chat turn is the same ``_ArgvRequest``
through the same ``_run``, so the drain ledger counts it exactly as it counts
a local one.
"""

from __future__ import annotations

import logging
import time
from functools import partial
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from agent_runtime.chat_tools import (
    ORIGIN_LOCAL,
    ORIGIN_PAIRED_DEVICE,
    LauncherLink,
    answers_launcher_requests,
    bind_launcher_link,
    latest_answerer,
    refresh_app_function_tools,
    reset_launcher_link,
)

from hermes_cli.harness_parts.serve.argv_lane import (
    ArgvRootUnsupported,
    HandlerExit,
    _ArgvRequest,
    _clean_argv_root,
    _system_exit_code,
)
from hermes_cli.harness_parts.serve.constants import _CACHEABLE_ARGV
from hermes_cli.harness_parts.serve.frames import (
    _emit_deferred_reply,
    _request_id,
    _request_sink,
)
from hermes_cli.harness_parts.serve.manifest import _is_gateway
from hermes_cli.harness_parts.serve.request_pool import (
    DUPLICATE_IN_FLIGHT_EXIT_CODE,
    DUPLICATE_REFUSED_RECEIPT,
    turn_claim_key,
)
from agent_runtime.serve import READ_LANE
from agent_runtime.chat_turn import accepted_turn_scope

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = ["ArgvLanes"]



#: ``harness persona instance open-chat`` -- the argv twin of the open method.
_OPEN_CHAT_ARGV = ("persona", "instance", "open-chat")


def _is_open_chat_argv(argv: Any) -> bool:
    tail = list(argv or [])
    if tail and tail[0] == "harness":
        tail = tail[1:]
    return tuple(tail[: len(_OPEN_CHAT_ARGV)]) == _OPEN_CHAT_ARGV

def accept_chat_turn(request: _ArgvRequest) -> Any:
    """A chat turn's accepted-not-anchored hold, taken before its pool submit (h-prewarm-order)."""

    from agent_runtime.chat_turn import AcceptedTurn

    return AcceptedTurn(request.rid)


def _run_with_turn_secrets(run: Any, turn_request_id: str, request: _ArgvRequest) -> Any:
    """``run(request)`` with the turn's secrets (kept on *request*) bound as CURRENT for the run only
    (RT-COURSE-TURN-SECRETS; ``agent_runtime.chat_turn.engine.turn_secrets``)."""

    from agent_runtime.chat_turn import turn_secrets

    from agent_runtime.chats import chat_principal_scope

    with turn_secrets.bound(turn_request_id, request.secrets), chat_principal_scope(request.principal):
        return run(request)


@contextmanager
def _requester_scopes(request: _ArgvRequest, session: Any) -> Iterator[None]:
    """Run *request* as its requester: a relayed ``harness`` verb mints for it (``cli_authority``), and a chat turn
    holds a token for it in its serve *session*'s ``turn_requesters`` that its commands carry
    (``serve.authorization.turn_tokens``)."""

    from agent_runtime.serve import cli_requester_scope

    requester = request.requester
    if requester is None:
        yield
        return
    with cli_requester_scope(requester):
        if not request.is_chat_turn:
            yield
            return
        with session.turn_requesters.scope(requester):
            yield


def _argv_label(argv: Any) -> str:
    """Up to three argv words after ``harness`` (``persona.instance.open-chat``), flags left out, for a receipt."""

    tail = [str(item) for item in argv or ()]
    if tail and tail[0] == "harness":
        tail = tail[1:]
    return "argv:" + (".".join(word for word in tail[:3] if not word.startswith("-")) or "-")


def submit_accepted(pool: Any, run: Any, request: _ArgvRequest) -> Any:
    """``run(request)`` on the pool -- a chat turn on its own lane (``RequestPool.submit_turn``,
    lane h-pool-starve), anything else on the shared one; a submit that raises
    releases the request's hold."""

    try:
        if request.is_chat_turn:
            return pool.submit_turn(run, request)
        return pool.submit(run, request, label=_argv_label(request.argv))
    except BaseException:
        if request.accepted is not None:
            request.accepted.release()
        raise


class _RunState:
    """One argv request's bookkeeping, carried from EXECUTE to REPLY."""

    __slots__ = (
        "cache_age_ms",
        "cache_key",
        "capturing",
        "code",
        "fingerprint",
        "served_from_cache",
        "settle_capturing",
        "sink",
        "turn_payload",
    )

    def __init__(self, sink: Any, cache_key: Any) -> None:
        self.sink = sink
        self.cache_key = cache_key
        self.code = 1
        self.fingerprint: tuple | None = None
        self.served_from_cache = False
        self.cache_age_ms = 0
        self.capturing = False
        #: A chat turn this worker OWNS (not a duplicate refused by the claim):
        #: its stdout tail is mirrored so its settle can be recorded and pushed.
        self.settle_capturing = False
        #: The turn's terminal payload, handed over by the handler (``capture_turn_payload``).
        self.turn_payload: list | None = None


def _tag_worker_session(request: Any) -> None:
    """A pooled worker's log ``[session]`` tag is THIS request's (RT-SERVE-LOG-SESSION-TAG-LEAK).

    ``hermes_logging``'s tag is thread-local and nothing cleared it between requests, so a turn's
    admission lines (``chat_turn_effort``, ``context_build_receipt``) carried the PREVIOUS turn's
    session until the agent set its own. A chat turn is tagged with its ``--session-id`` (the root
    it names) at admission; any other request, or a ``--new-session`` turn, starts untagged. Reset at
    the START of every request, so this is the one chokepoint: whatever a request leaves on the thread
    is overwritten before the next one logs.
    """

    from hermes_logging import clear_session_context, set_session_context

    argv = [str(item) for item in getattr(request, "argv", None) or ()]
    session = None
    if getattr(request, "is_chat_turn", False):
        for index, item in enumerate(argv):
            if item == "--session-id" and index + 1 < len(argv):
                session = argv[index + 1] or None
            elif item.startswith("--session-id="):
                session = item.split("=", 1)[1] or None
    if session:
        set_session_context(session)
    else:
        clear_session_context()


class _AuthorizedTurnSink:
    """Queued work may outlive its grant. Recheck the original root before releasing output."""

    def __init__(self, sink, principal, turn_id):
        self._sink = sink
        self._principal = principal
        self._turn_id = turn_id

    def emit(self, frame):
        from agent_runtime.chats import require_peer_chat
        from agent_runtime.chat_turn import read_chat_turn_receipt

        try:
            self._principal.require_live()
            peer = self._principal.peer_install_id
            if peer:
                record = read_chat_turn_receipt(self._turn_id)
                if record is None or not record.session_scope.startswith(f"peer:{peer}/"):
                    return
                if record.peer_root:
                    require_peer_chat(record.peer_root, peer)
        except Exception:
            return  # No delivery when the owning store cannot be read.
        self._sink.emit(frame)


class ArgvLanes:
    """The pool half of :class:`~hermes_cli.harness_parts.serve.session.ServeSession`."""

    def _run(self, request: _ArgvRequest) -> None:
        # FIRST act of the worker, before any import or any handler code: from
        # here on the request is RUNNING, and the liveness pump says so instead
        # of reporting it as queued. A stamp taken later would describe a
        # request that is inside its handler as still waiting for a worker,
        # which is the exact confusion this field exists to end.
        request.started_monotonic = time.monotonic()
        if getattr(self, "_suggestions", None) is not None and request.is_chat_turn:
            self._suggestions.turn_changed(request.argv, started=True)
        token = _request_id.set(request.rid)
        # Answers go back to whoever asked. ``request.sink`` is None on stdio,
        # which leaves the contextvar unset and the proxy on stdout — the
        # pre-socket path, unchanged.
        sink_token = _request_sink.set(request.sink)
        _tag_worker_session(request)
        accepted = request.accepted
        if accepted is not None:
            accepted.started = request.started_monotonic
        state = _RunState(
            request.sink if request.sink is not None else self.frames,
            _CACHEABLE_ARGV.get(tuple(request.argv)),
        )
        claim_key = turn_claim_key(request.argv) if request.is_chat_turn else None
        twin = self.turn_claims.claim(claim_key, request.key)
        with accepted_turn_scope(accepted):
            if twin is not None:
                try:
                    self._refuse_duplicate_turn(request, state, twin, claim_key)
                finally:
                    self._reply_exit(request, state, token, sink_token)
                return
            link_token = self._bind_launcher_link(request, state.sink)
            if accepted is not None:
                accepted.link_bound = time.monotonic()
            if claim_key is not None:
                from agent_runtime.chat_turn import RESULT_TAIL_LINES

                self.stdout_proxy.begin_capture(request.rid, keep_last=RESULT_TAIL_LINES)
                state.settle_capturing = True
            try:
                if claim_key is not None:
                    from agent_runtime.chat_turn import capture_turn_payload

                    with capture_turn_payload() as payloads:
                        state.turn_payload = payloads
                        self._execute_request(request, state)
                else:
                    self._execute_request(request, state)
            finally:
                self.turn_claims.release(claim_key, request.key)
                if link_token is not None:
                    reset_launcher_link(link_token)
                self._reply_exit(request, state, token, sink_token)

    def _refuse_duplicate_turn(self, request: _ArgvRequest, state: _RunState, twin: str, key) -> None:
        """A second presentation of a turn another worker is running: no handler (``request_pool``)."""

        verb, client_message_id = key
        logger.info(DUPLICATE_REFUSED_RECEIPT, request.rid, twin, verb.replace(" ", "."), client_message_id)
        state.code = DUPLICATE_IN_FLIGHT_EXIT_CODE
        state.sink.emit(
            {
                "id": request.rid,
                "event": "error",
                "error": "chat_turn_duplicate_in_flight",
                "client_message_id": client_message_id,
                "detail": (
                    "this turn is already running in this runtime; re-present the same "
                    "client_message_id for its outcome, never a new one"
                ),
            }
        )

    def _bind_launcher_link(self, request: _ArgvRequest, sink: Any) -> Any:
        """A chat turn's app-function link (Stage 7): refresh the tools, bind the link.

        The Launcher that answers app functions is the local client, and only a
        connection that declared it answers ``launcher.`` requests is asked. A
        turn it started gets its own sink; a turn a paired device started over
        the gateway gets the stdio starter's pipe while that pipe is attached and
        declared, else the local socket connection that most recently declared
        it answers (a Launcher attached over the local socket), else none.
        """

        if not request.is_chat_turn:
            if not _is_open_chat_argv(request.argv):
                return None
            # h-chatperf: an open-chat binds the link WITHOUT refreshing on this
            # thread; its chat-actor prewarm refreshes on the prewarm worker, so
            # the actor is built against the tools the first turn will see.
            link = self._launcher_link(request.owner, request.from_gateway, sink)
            return None if link is None else bind_launcher_link(link)
        link = self._launcher_link(request.owner, request.from_gateway, sink)
        if link is None:
            return None
        try:
            refresh_app_function_tools(link)
        except Exception:  # a tool list must never cost the turn
            logger.warning("launcher app-function refresh failed", exc_info=True)
        return bind_launcher_link(link)

    def _launcher_link(self, owner, from_gateway, sink):
        if from_gateway:
            sink = self._gateway_turn_launcher_sink()
            return None if sink is None else LauncherLink(sink, ORIGIN_PAIRED_DEVICE)
        return LauncherLink(sink, ORIGIN_LOCAL) if answers_launcher_requests(owner) else None

    def _launcher_requester(self, connection, sink):
        link = self._launcher_link(self._owner_of(connection), _is_gateway(connection), sink)
        return link.request if link is not None else None

    def _gateway_turn_launcher_sink(self) -> Any:
        """The local Launcher a paired-device turn asks: stdio first, then a socket."""

        if not getattr(self.frames, "detached", False) and answers_launcher_requests("stdio"):
            return self.frames
        lock = getattr(self, "connection_sinks_lock", None)
        sinks = getattr(self, "connection_sinks", None)
        if lock is None or sinks is None:
            return None
        with lock:
            live = {str(key): sink for key, sink in sinks.items()}
        owner = latest_answerer(live)
        return None if owner is None else live[owner]

    def _execute_request(self, request: _ArgvRequest, state: _RunState) -> None:
        if request.principal is not None:
            from agent_runtime.chats import ConversationOwnerError
            try:
                request.principal.require_live()
            except ConversationOwnerError:
                state.code = 2
                return
        cached = None
        if state.cache_key is not None:
            state.fingerprint = self.fingerprint()
            cached = self.read_cache.get(
                state.cache_key, state.fingerprint, time.monotonic()
            )
        if cached is not None:
            state.served_from_cache = True
            state.cache_age_ms = int(
                (time.monotonic() - cached.built_monotonic) * 1000
            )
            state.code = cached.code
            for line in cached.lines:
                state.sink.emit({"id": request.rid, "event": "line", "line": line})
            return
        if state.cache_key is not None and state.fingerprint is not None:
            self.stdout_proxy.begin_capture(request.rid)
            state.capturing = True
        self._dispatch_guarded(request, state)

    def _dispatch_guarded(self, request: _ArgvRequest, state: _RunState) -> None:
        from agent_runtime.install_roots import process_home_scope
        from agent_runtime.serve import request_cancel_scope, RequestCancelled
        from gateway.session_context import scoped_current_session_id
        from hermes_cli.harness_parts.serve.operator_interrupt import operator_interrupt_scope

        try:
            # THE REQUEST'S OWN HOME, pinned for the width of the dispatch.
            #
            # A ContextVar, so it is per-worker and out-ranks
            # ``os.environ["HERMES_HOME"]`` in ``get_hermes_home()``'s
            # ladder — which is exactly the asymmetry the fix needs. A
            # persona lane that mirrors the env keeps the global channel it
            # genuinely requires (spawns, raw-env plugins), and this lane
            # stops being a passenger on it. See
            # ``install_roots.process_home_scope`` for the measured
            # incident and for what the scope deliberately does not cover.
            #
            # Placed OUTSIDE ``request_cancel_scope`` and around the whole
            # dispatch, not around a resolver: the bled reader was
            # ``agent_runtime.agents.characters.charsheet.draft.drafts_dir()``, four call frames deep
            # inside a ``_cmd_*`` handler, and there is no list of such
            # readers worth maintaining — every handler that resolves a home
            # is one. Binding at the seam covers all of them, including the
            # ones added tomorrow.
            #
            # Chat turns arrive here too, on both lanes (the RPC
            # ``spawn_chat_turn`` builds an ``_ArgvRequest`` and submits it
            # to this same ``_run``). This does not disturb them: a turn's
            # own ``persona_profile_context`` binds INSIDE this scope and
            # its ContextVar override nests over this one, so the persona
            # still gets its profile home. What changes is only the turn's
            # STARTING home, which is now this serve's rather than whatever
            # another lane last left in the environment.
            #
            # NO CHAT SESSION for a press. A request the serve runs that is not
            # a chat turn is Eternia's, the operator's: its session is bound
            # empty, which wins over the environment in ``get_session_env``.
            # A turn's agent build publishes its session process-wide
            # (``agent_init._publish_session_id`` writes ``os.environ``), so
            # without this a press made after a chat turn read that turn's
            # session and was judged as its agent (``terminal_request_actor``;
            # row RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-
            # CHATS-AGENT). A chat turn binds nothing here (``None``): its own
            # build or the environment names its session, as before. Either way
            # the scope restores the worker's prior value on exit, so a pooled
            # worker never carries one request's session into the next.
            # MUTATION: bind None for every request and
            # test_a_press_after_a_chat_turn_acts_as_you reddens.
            relayed = request.relayed_session or ""
            with scoped_current_session_id(None if request.is_chat_turn else relayed), process_home_scope(
                self.serve_request_home, head_home=getattr(self, "serve_head_home", None)
            ), request_cancel_scope(
                request.cancel_event
            ), operator_interrupt_scope(request) as stopped, _requester_scopes(request, self):
                if stopped:
                    state.code = 130
                    return
                state.code = self.dispatch(list(request.argv))
        except ArgvRootUnsupported as exc:
            # RL-24, refused before a parser existed. Ordered ABOVE the
            # generic ``SystemExit`` arm because both of RL-24's new types
            # are ``SystemExit`` subclasses — which is what keeps every
            # non-serve caller of ``ArgvLane.dispatch`` behaving as it did.
            state.code = _system_exit_code(exc)
            state.sink.emit(
                {
                    "id": request.rid,
                    "event": "error",
                    "error": "argv_root_unsupported",
                    "root": _clean_argv_root(exc.root),
                    "detail": (
                        "the serve argv lane owns the 'harness' parser only; "
                        "this root is a CLI verb the caller runs itself"
                    ),
                }
            )
        except HandlerExit as exc:
            # The handler ran and then exited. Its effect, whatever it was,
            # has already happened — so this frame carries the code and NOT
            # the parser's word, and the launcher treats it as terminal for
            # the attempt rather than as a stale child to replay.
            state.code = exc.handler_code
            state.sink.emit(
                {
                    "id": request.rid,
                    "event": "error",
                    "error": "handler_exit",
                    "code": state.code,
                    "detail": (
                        "the request handler exited; any effect it had "
                        "already happened and must not be replayed"
                    ),
                }
            )
        except RequestCancelled:
            state.code = 130
        except SystemExit as exc:  # argparse usage errors land here
            state.code = _system_exit_code(exc)
            if state.code != 0:
                state.sink.emit(
                    {
                        "id": request.rid,
                        "event": "error",
                        "error": "argv_parse_failed",
                        "detail": "argparse rejected the request argv; usage was forwarded as stderr frames",
                    }
                )
        except BaseException as exc:  # dispatch() already enveloped harness errors
            state.sink.emit(
                {
                    "id": request.rid,
                    "event": "error",
                    "error": "dispatch_failed",
                    "detail": f"{type(exc).__name__}",
                }
            )

    def _reply_exit(
        self, request: _ArgvRequest, state: _RunState, token: Any, sink_token: Any
    ) -> None:
        if request.turn_request_id:
            # Gateway Stage 3. The accept receipt learns its worker ended,
            # and the code goes on it.
            #
            # Placed FIRST in the finally, and that position was found by a
            # test rather than reasoned to. It has to be before the exit
            # frame, or a client that reads the exit and immediately retries
            # the same ``turn_request_id`` can observe a receipt still
            # saying ``accepted``. But putting it between the inflight POP
            # and the frame is worse than either: the drain monitor polls
            # the pending set, so a request that is out of ``inflight`` and
            # not yet emitted is a window in which the drain can complete
            # and close the lane UNDER the exit frame — reproduced, as a
            # lost exit, the first time this was written that way. Before
            # the pop, the monitor still counts this request and the window
            # does not exist.
            #
            # Best-effort by contract (``settle_chat_turn`` never raises):
            # the ack it settles is long since on the wire, the receipt's
            # REPLAY answer does not depend on the exit code, and a
            # bookkeeping failure must never take the place of a turn's own
            # exit frame.
            from agent_runtime.chat_turn import settle_chat_turn
            from agent_runtime.install_roots import process_home_scope

            with process_home_scope(self.serve_request_home, head_home=getattr(self, "serve_head_home", None)):
                settle_chat_turn(
                    turn_request_id=request.turn_request_id, exit_code=state.code
                )
        self.stdout_proxy.flush_request(request.rid)
        self.stderr_proxy.flush_request(request.rid)
        if state.settle_capturing:
            # Settle push: durable BEFORE the exit frame and before the inflight
            # pop, for the receipt's reason above. Never raises.
            self._record_turn_settle(
                request, self.stdout_proxy.end_capture(request.rid), state.code,
                payload=(state.turn_payload or [None])[-1],
            )
        if state.capturing:
            self.read_cache.put(
                state.cache_key,
                state.fingerprint,
                self.stdout_proxy.end_capture(request.rid),
                state.code,
                time.monotonic(),
            )
        _request_id.reset(token)
        _request_sink.reset(sink_token)
        with self.inflight_lock:
            self.inflight.pop(request.key, None)
            self.inflight_futures.pop(request.key, None)
            # Accounted here rather than by the monitor's before/after
            # arithmetic: the monitor only ever sees the pending SET, so a
            # request that both started and finished during the drain would
            # be invisible to it.
            #
            # And accounted INSIDE the same critical section as the pop,
            # which it did not used to be. With the increment outside, a
            # request sat in a window where it was gone from ``inflight``
            # and not yet in ``completed`` — the monitor could observe an
            # empty pending set and publish ``drain_complete`` with a
            # completion count LOWER than the number of exits it had
            # actually let land (reproduced: 5 reported for 8 exits). The
            # counters are the drain's only evidence, so an under-count
            # reads to an operator as work the restart dropped.
            #
            # Lock order is inflight_lock → _DrainState.lock, and it is the
            # only nesting of the two: every other site takes them one after
            # the other, never one inside the other.
            if self.drain_state is not None:
                self.drain_state.note_completed()
        exit_frame: dict[str, Any] = {
            "id": request.rid,
            "event": "exit",
            "code": state.code,
        }
        if state.served_from_cache:
            exit_frame["served_from_cache"] = True
            exit_frame["cache_age_ms"] = state.cache_age_ms
        state.sink.emit(exit_frame)
        if getattr(self, "_suggestions", None) is not None and request.is_chat_turn:
            self._suggestions.turn_changed(request.argv, started=False)

    def _spawn_chat_turn(
        self,
        sink: Any,
        connection: Any,
        request_id: str,
        argv: list[str],
        turn_request_id: str,
    ) -> None:
        """The METHOD lane's chat-turn seam, bound per frame to its sink and connection.

        ``spawn_chat_turn`` is the ONE exception to "answered inline", and it
        proves the rule rather than breaking it: the chat methods do not run
        their turn on the dispatcher, they put it on the pool through this seam
        and ack. Everything the argv lane does for a chat turn happens here too —
        the same ``_ArgvRequest``, so ``is_chat_turn`` is derived from the same
        ``_CHAT_TURN_COMMANDS`` shapes and the drain ledger counts an RPC turn
        exactly as it counts a local one; the same inflight table, so
        ``connections`` and cancel see it; the same ``_run``, so the frames, the
        exit code and the completion accounting are one implementation. A serve
        that recycled mid-turn because the turn arrived on the other lane is the
        exact defect ``held_by_chat_turns`` exists to prevent.
        """

        from agent_runtime.chat_turn import ChatTurnSpawnRefused

        chat_request = _ArgvRequest(
            request_id,
            [str(item) for item in argv],
            owner=self._owner_of(connection),
            sink=None if connection is None else sink,
            turn_request_id=turn_request_id,
            from_gateway=_is_gateway(connection),
        )
        from agent_runtime.chats import current_chat_principal

        chat_request.principal = current_chat_principal()
        from agent_runtime.chat_turn import turn_secrets

        chat_request.secrets = turn_secrets.handed_secrets()
        from agent_runtime.serve import caller_for_connection

        chat_request.requester = caller_for_connection(connection)
        principal = chat_request.principal
        if principal is not None and (principal.peer_install_id or principal.computer_grant_current):
            chat_request.sink = _AuthorizedTurnSink(sink, principal, turn_request_id)
        chat_request.accepted = accept_chat_turn(chat_request)
        with self.inflight_lock:
            if self.drain_state is not None:
                chat_request.accepted.release()
                self.drain_state.note_refused()
                raise ChatTurnSpawnRefused(
                    "draining",
                    "serve is draining; reconnect and retry with the same turn_request_id",
                )
            # The id is server-minted and random, so a collision here is
            # not a client behaviour — it is a bug, and it refuses
            # rather than silently replacing a live request's entry.
            if chat_request.key in self.inflight:
                chat_request.accepted.release()
                raise ChatTurnSpawnRefused(
                    "request_id_collision",
                    "a request with this server-minted id is already in flight",
                )
            self.inflight[chat_request.key] = chat_request
        chat_future = submit_accepted(self.pool, partial(_run_with_turn_secrets, self._run, turn_request_id),
                                      chat_request)
        with self.inflight_lock:
            if chat_request.key in self.inflight:
                self.inflight_futures[chat_request.key] = chat_future

    def _spawn_reply(self, sink: Any, build: Any) -> bool:
        """The SECOND seam onto the pool, and the general one.

        A chat turn is a whole request handed over and acked; this is the TAIL
        of one request handed over — a callable that returns the very frame the
        handler would have returned — so the method lane keeps its
        request/response shape and only the thread that finishes the work moves.
        ``runtime.media.get``'s proxy arm is the first caller: it dials another
        machine, and a machine that is switched off parked the dispatcher for
        the dial's whole timeout with every other request from that client
        queued behind it.

        Refused while DRAINING, which puts the deferral on the same side of the
        drain as the pool it uses: a drain is waiting for the pool to empty, and
        handing it new work is the opposite of that. The handler answers inline
        instead — the pre-existing behaviour, for the seconds a drain lasts.
        """

        if self.drain_state is not None:
            return False
        try:
            label = getattr(build, "method_name", "-")
            origin = getattr(build, "origin", "-")
            if getattr(build, "lane", None) == READ_LANE:
                # MUTATION: send reads to ``self.pool.submit`` and
                # test_a_hung_shared_lane_never_starves_the_chat_list reddens.
                self.pool.submit_read(_emit_deferred_reply, build, sink, label=label, origin=origin)
            else:
                self.pool.submit(_emit_deferred_reply, build, sink, label=label, origin=origin)
        except RuntimeError:
            # The pool is already shutting down. False, so the handler
            # answers on this thread rather than a client waiting for a
            # frame no worker will ever write.
            return False
        return True

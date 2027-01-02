"""The pool lanes: one argv request run end to end, and the seam the METHOD
lane uses to put work on the same pool (a deferred reply).

``_run`` is ADMIT (the running stamp and the request's contextvars), then
EXECUTE (the poll-cache replay or the dispatch, under the request's own home
and cancel scope), then REPLY (flush, account, the exit frame).
"""

from __future__ import annotations

import itertools
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from agent_runtime.app_functions import (
    ORIGIN_LOCAL,
    ORIGIN_PAIRED_DEVICE,
    LauncherLink,
    answers_launcher_requests,
    latest_answerer,
)

from agent_runtime.serve_process.argv_lane import (
    ArgvRootUnsupported,
    HandlerExit,
    _ArgvRequest,
    _clean_argv_root,
    _system_exit_code,
)
from agent_runtime.serve_process.frames import (
    _emit_deferred_reply,
    _request_id,
    _request_sink,
)
from agent_runtime.serve_process.manifest import _is_gateway
from agent_runtime.serve_methods import ANSWER_LANE, READ_LANE, SHOWN_LANE

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = ["ArgvLanes", "argv_label"]


@contextmanager
def _requester_scope(request: _ArgvRequest) -> Iterator[None]:
    """Run *request* as its requester: a relayed ``harness`` verb mints for it (``cli_authority``)."""

    from agent_runtime.serve_methods import cli_requester_scope

    requester = request.requester
    if requester is None:
        yield
        return
    with cli_requester_scope(requester):
        yield


def argv_label(argv: Any) -> str:
    """Up to three argv words after ``harness`` (``persona.instance.create``), flags left out, for a receipt."""

    tail = [str(item) for item in argv or ()]
    if tail and tail[0] == "harness":
        tail = tail[1:]
    return "argv:" + (".".join(word for word in tail[:3] if not word.startswith("-")) or "-")


class _RunState:
    """One argv request's bookkeeping, carried from EXECUTE to REPLY."""

    __slots__ = (
        "code",
        "sink",
    )

    def __init__(self, sink: Any) -> None:
        self.sink = sink
        self.code = 1


_long_reply_numbers = itertools.count(1)


class _LongReply:
    """A deferred reply of minutes, as the in-flight table holds it beside the argv requests: the idle answer,
    the drain and the ``busy`` count read ``is_long_run`` off both. No ``owner``: a client that hangs up
    does not end its generation."""

    __slots__ = ("is_long_run", "key", "owner", "rid")

    def __init__(self, label: str) -> None:
        self.is_long_run = True
        self.key = f"rpc:{label}:{next(_long_reply_numbers)}"
        self.owner = None
        self.rid = None


def _clear_worker_session() -> None:
    """A pooled worker's log ``[session]`` tag starts empty (RT-SERVE-LOG-SESSION-TAG-LEAK): ``hermes_logging``'s tag
    is thread-local, and whatever the request before left on the thread is not this one's."""

    from hermes_logging import clear_session_context

    clear_session_context()


class ArgvLanes:
    """The pool half of :class:`~agent_runtime.serve_process.session.ServeSession`."""

    def _run(self, request: _ArgvRequest) -> None:
        # FIRST act of the worker, before any import or any handler code: from
        # here on the request is RUNNING, and the liveness pump says so instead
        # of reporting it as queued. A stamp taken later would describe a
        # request that is inside its handler as still waiting for a worker,
        # which is the exact confusion this field exists to end.
        request.started_monotonic = time.monotonic()
        token = _request_id.set(request.rid)
        # Answers go back to whoever asked. ``request.sink`` is None on stdio,
        # which leaves the contextvar unset and the proxy on stdout — the
        # pre-socket path, unchanged.
        sink_token = _request_sink.set(request.sink)
        _clear_worker_session()
        state = _RunState(request.sink if request.sink is not None else self.frames)
        try:
            self._dispatch_guarded(request, state)
        finally:
            self._reply_exit(request, state, token, sink_token)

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

    def _dispatch_guarded(self, request: _ArgvRequest, state: _RunState) -> None:
        from agent_runtime.install_roots import process_home_scope
        from gateway.session_context import scoped_current_session_id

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
            # Placed around the whole
            # dispatch, not around a resolver: the bled reader was
            # ``agent_runtime.characters.charsheet.draft.drafts_dir()``, four call frames deep
            # inside a ``_cmd_*`` handler, and there is no list of such
            # readers worth maintaining — every handler that resolves a home
            # is one. Binding at the seam covers all of them, including the
            # ones added tomorrow.
            #
            # NO CHAT SESSION for a press. A request the serve runs is
            # Eternia's, the operator's: its session is bound empty (or to the
            # turn's shell it was relayed from), which wins over the environment
            # in ``get_session_env``: an agent build publishes its session
            # process-wide (``agent_init._publish_session_id`` writes
            # ``os.environ``), and a press made after it was judged as that
            # agent (``terminal_request_actor``;
            # row RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-
            # CHATS-AGENT). The scope restores the worker's prior value on exit.
            # MUTATION: bind None for every request and
            # test_a_press_after_a_chat_turn_acts_as_you reddens.
            with scoped_current_session_id(request.relayed_session or ""), process_home_scope(
                self.serve_request_home, head_home=getattr(self, "serve_head_home", None)
            ), _requester_scope(request):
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
        self.stdout_proxy.flush_request(request.rid)
        self.stderr_proxy.flush_request(request.rid)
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
        state.sink.emit({"id": request.rid, "event": "exit", "code": state.code})

    def _spawn_reply(self, sink: Any, build: Any) -> bool:
        """The seam onto the pool: the TAIL of one request handed over — a callable that returns the very frame the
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
            # MUTATION: drop this arm and test_a_character_generation_holds_every_restart reddens.
            if getattr(build, "long_run", False):
                return self._spawn_long_reply(build, sink, label=label, origin=origin)
            if (lane := getattr(build, "lane", None)) in (READ_LANE, SHOWN_LANE):
                # MUTATION: send reads to ``self.pool.submit`` and
                # test_a_hung_shared_lane_never_starves_the_chat_list reddens.
                submit = self.pool.submit_read if lane == READ_LANE else self.pool.submit_shown
                submit(_emit_deferred_reply, build, sink, label=label, origin=origin,
                       wanted=lambda: not getattr(sink, "gone", False))
            elif lane == ANSWER_LANE:
                self.pool.submit_answer(_emit_deferred_reply, build, sink, label=label, origin=origin)
            else:
                self.pool.submit(_emit_deferred_reply, build, sink, label=label, origin=origin)
        except RuntimeError:
            # The pool is already shutting down. False, so the handler
            # answers on this thread rather than a client waiting for a
            # frame no worker will ever write.
            return False
        return True

    def _spawn_long_reply(self, build: Any, sink: Any, *, label: str, origin: str) -> bool:
        """:meth:`_spawn_reply` for a long run: in the in-flight table from here until its answer is written.

        Unlisted, a drain saw no work at all and the process was ended seconds later with the generation
        still running, its images paid for and lost.
        """

        reply = _LongReply(label)
        with self.inflight_lock:
            if self.drain_state is not None:
                return False
            self.inflight[reply.key] = reply
        self.pump_bell.set()
        try:
            self.pool.submit(self._run_long_reply, reply, build, sink, label=label, origin=origin, long_run=True)
        except RuntimeError:
            with self.inflight_lock:
                self.inflight.pop(reply.key, None)
            return False
        return True

    def _run_long_reply(self, reply: _LongReply, build: Any, sink: Any) -> None:
        try:
            _emit_deferred_reply(build, sink)
        finally:
            # After the answer is written: a drain completes on an empty table, and the process ends with it.
            with self.inflight_lock:
                self.inflight.pop(reply.key, None)
                if self.drain_state is not None:
                    self.drain_state.note_completed()

"""Provider stream timing receipts, read off upstream's stream observer hooks.

Upstream brackets every streamed provider call — the Codex passthrough included
(``agent.chat_completion_helpers._stream_codex_passthrough``) — with
``on_stream_start`` / ``on_stream_end`` and fires ``on_stream_delta`` per text
delta, all enqueued OFF the token path onto a dispatcher thread. The
eternia-harness plugin registers the three observers below; they write two
receipts into the persona agent's ``status_callback``:

* ``provider_stream_first_delta`` — ``on_stream_start`` to the first text delta
  (time to first token);
* ``provider_stream_consume`` — the first text delta to ``on_stream_end`` (start
  to end when no text arrived; ``provider_stream_text_delta_count`` is then 0).

The dispatch total is the plugin's ``llm_execution`` span
(``conversation_observability.time_provider_dispatch``). Two limits are the
price of the hook form: each instant is taken when the dispatcher DELIVERS the
event, not when upstream enqueued it (upstream runs one dispatcher per callback,
so a slow co-consumer does not delay ours, but a busy box can); and the
per-attempt split and the client-resolve stamp are gone (plugin-fit §4 Q4).

Because each hook has its OWN dispatcher thread, the three events of one stream can
be delivered in any order under load (owner 2026-09-29: tolerate it). Any event opens
the stream's record; the receipt is written once, when both its start and its end
have been delivered, whichever came last. A text delta delivered before the start
still counts, and times first-token as 0 ms; a text delta delivered after the receipt
was written is not counted (a start or end on that key is a retry's and opens it anew), so ``provider_stream_text_delta_count`` is a lower bound
on a busy box, never an over-count.

The observers run on the dispatcher thread, where the turn's ContextVar binding
(the vocabulary's ``turn_binding``) is not visible, so the plugin's ``llm_execution``
middleware — which runs in the turn's thread — names the bound agent for its
session first (``remember_stream_agent``). An unbound session gets no receipt.

The observers are registered only while a persona turn runs
(``stream_observers_armed``, entered by the profile runner around the bound turn).
Upstream reads "any ``on_stream_*`` callback registered" as "this agent has a stream
consumer" (``_has_stream_consumers``), which flips its streaming, spinner and
post-response-mute decisions; registered at plugin load, the observers made every
agent in the process a streaming consumer. The plugin hands its ``register_hook``
over at load (``install_stream_observers``); the first armed turn registers the
three, the last one out disposes them.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator

from agent_runtime.observability.receipt_sink import agent_receipt_callback
from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)

#: Open streams kept at most; an ``on_stream_end`` the dispatcher dropped
#: (drop-oldest queue) must not grow this without bound.
_MAX_OPEN_STREAMS = 256

_LOCK = threading.Lock()
_AGENTS: weakref.WeakValueDictionary[str, Any] = weakref.WeakValueDictionary()
_STREAMS: OrderedDict[tuple, _OpenStream] = OrderedDict()


@dataclass
class _OpenStream:
    started: float | None = None
    first_delta: float | None = None
    text_deltas: int = 0
    ended: float | None = None
    status: str = "completed"


#: Keys whose receipt was written, kept so a late delta does not reopen the stream.
_CLOSED: OrderedDict[tuple, None] = OrderedDict()


def _open(key: tuple) -> _OpenStream:
    """The stream's record, opened by whichever of its events is delivered first. Under _LOCK."""
    stream = _STREAMS.get(key)
    if stream is None:
        stream = _STREAMS[key] = _OpenStream()
        while len(_STREAMS) > _MAX_OPEN_STREAMS:
            _STREAMS.popitem(last=False)
    return stream


def _take_if_complete(key: tuple) -> _OpenStream | None:
    """Pop the record once both its start and end are in, and remember the key closed. Under _LOCK."""
    stream = _STREAMS.get(key)
    if stream is None or stream.started is None or stream.ended is None:
        return None
    del _STREAMS[key]
    _CLOSED[key] = None
    while len(_CLOSED) > _MAX_OPEN_STREAMS:
        _CLOSED.popitem(last=False)
    return stream


def _emit_provider_timing(
    agent: Any,
    step: str,
    duration_ms: int,
    *,
    status: str = "completed",
    timing_values: dict[str, int] | None = None,
    **extra: Any,
) -> None:
    callback = agent_receipt_callback(agent)
    if callback is None:
        return
    try:
        callback(
            {
                "type": "run.progress",
                "phase": "timing",
                "step": f"provider_{step}",
                "status": status,
                "summary": f"Provider {step.replace('_', ' ')} {status} in {duration_ms}ms.",
                "duration_ms": max(0, int(duration_ms)),
                "timing_key": f"provider_{step}_ms",
                "timing_values": timing_values or {},
                "provider": getattr(agent, "provider", None),
                "model": getattr(agent, "model", None),
                "api_mode": getattr(agent, "api_mode", None),
                **extra,
            }
        )
    except Exception:
        logger.debug("provider timing callback failed", exc_info=True)


def _ms(seconds: float) -> int:
    return max(0, int(seconds * 1000))


def _key(session_id: Any, turn_id: Any, iteration: Any) -> tuple:
    return (str(session_id or ""), str(turn_id or ""), str(iteration or 0))


def remember_stream_agent(agent: Any) -> None:
    """Name the persona agent for its session, so the observers can reach its sink.

    Called in the turn's thread (``llm_execution``) before the provider call with the
    turn's bound agent (None when unbound: nothing is named). Weakly held: a finished
    agent drops out."""
    session_id = str(getattr(agent, "session_id", "") or "") if agent is not None else ""
    if not session_id:
        return
    with _LOCK:
        _AGENTS[session_id] = agent


def on_stream_start(*, session_id: Any = "", turn_id: Any = "", iteration: Any = 0, **_kwargs: Any) -> None:
    """``on_stream_start`` observer: open the stream's clock (named sessions only)."""
    now = time.perf_counter()
    key = _key(session_id, turn_id, iteration)
    with _LOCK:
        agent = _AGENTS.get(str(session_id or ""))
        if agent is None:
            return
        _CLOSED.pop(key, None)  # a start or end on a written key is a retry's: it opens anew
        _open(key).started = now
        stream = _take_if_complete(key)
    if stream is not None:  # the end was delivered first
        _write_receipt(agent, stream)


def on_stream_delta(
    *, session_id: Any = "", turn_id: Any = "", iteration: Any = 0, kind: str = "text", **_kwargs: Any,
) -> None:
    """``on_stream_delta`` observer: the first TEXT delta stamps time-to-first-token."""
    if kind != "text":
        return
    now = time.perf_counter()
    key = _key(session_id, turn_id, iteration)
    with _LOCK:
        if str(session_id or "") not in _AGENTS or key in _CLOSED:
            return
        stream = _open(key)
        if stream.first_delta is None:
            stream.first_delta = now
        stream.text_deltas += 1


def on_stream_end(
    *, session_id: Any = "", turn_id: Any = "", iteration: Any = 0,
    finished: Any = True, error: Any = None, **_kwargs: Any,
) -> None:
    """``on_stream_end`` observer: write the first-delta and consume receipts."""
    now = time.perf_counter()
    key = _key(session_id, turn_id, iteration)
    with _LOCK:
        agent = _AGENTS.get(str(session_id or ""))
        if agent is None:
            return
        _CLOSED.pop(key, None)  # a start or end on a written key is a retry's: it opens anew
        stream = _open(key)
        stream.ended = now
        stream.status = "completed" if finished and not error else "failed"
        stream = _take_if_complete(key)
    if stream is not None:
        _write_receipt(agent, stream)


def _write_receipt(agent: Any, stream: _OpenStream) -> None:
    """The two receipts of one complete stream; instants delivered out of order clamp at 0."""
    values = {"provider_stream_text_delta_count": stream.text_deltas}
    if stream.first_delta is not None:
        _emit_provider_timing(agent, "stream_first_delta", _ms(stream.first_delta - stream.started))
    consume_from = stream.first_delta if stream.first_delta is not None else stream.started
    _emit_provider_timing(agent, "stream_consume", _ms(stream.ended - consume_from), status=stream.status,
                          timing_values=values)


_ARM_LOCK = threading.Lock()
_ARM: dict[str, Any] = {"register_hook": None, "delta": None, "turns": 0, "leases": []}


def install_stream_observers(register_hook: Callable[[str, Callable[..., Any]], Any],
                             delta: Callable[..., Any] | None = None) -> None:
    """The plugin's ``ctx.register_hook``, kept for the persona lane to arm with, and the plugin's own
    ``on_stream_delta`` observer, armed in place of :func:`on_stream_delta` (it calls that first); nothing is
    registered here. A reload hands fresh ones; turns already armed keep their leases."""
    with _ARM_LOCK:
        _ARM["register_hook"], _ARM["delta"] = register_hook, delta


@contextmanager
def stream_observers_armed() -> Iterator[None]:
    """Register the three observers for as long as at least one persona turn is inside."""
    with _ARM_LOCK:
        _ARM["turns"] += 1
        if _ARM["turns"] == 1 and _ARM["register_hook"] is not None:
            register = _ARM["register_hook"]
            for name, observer in (("on_stream_start", on_stream_start),
                                   ("on_stream_delta", _ARM["delta"] or on_stream_delta),
                                   ("on_stream_end", on_stream_end)):
                try:
                    _ARM["leases"].append(register(name, observer))
                except Exception:  # a turn without receipts still runs
                    logger.warning("stream observer %s could not be registered", name, exc_info=True)
    try:
        yield
    finally:
        with _ARM_LOCK:
            _ARM["turns"] -= 1
            leases = _ARM["leases"] if _ARM["turns"] == 0 else []
            if _ARM["turns"] == 0:
                _ARM["leases"] = []
        for lease in leases:
            dispose = getattr(lease, "dispose", None)
            if dispose is not None:
                dispose()


def reset_for_tests() -> None:
    """Every global back the way a fresh import leaves it (no agents, streams, closed keys, plugin
    ``register_hook`` or armed turns); leases still held are disposed."""
    with _LOCK:
        _AGENTS.clear()
        _STREAMS.clear()
        _CLOSED.clear()
    with _ARM_LOCK:
        leases, _ARM["leases"], _ARM["turns"], _ARM["register_hook"], _ARM["delta"] = _ARM["leases"], [], 0, None, None
    for lease in leases:
        getattr(lease, "dispose", lambda: None)()


register_process_state(__name__, reset_for_tests, holds=("_AGENTS", "_STREAMS", "_CLOSED", "_ARM"))

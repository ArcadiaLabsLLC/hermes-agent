"""The ``stream_gap_receipt``: where the first-event -> first-text gap goes (h-stream-gap, 2026-10-06).

**The question this answers.** On Neko turns of 2026-10-06 12:04-12:20 the
Codex stream's first parsed event and its first substantive progress were
2.9-5.0 s apart; at 01:25 the same model on the same input took 0.3-0.7 s.
That window holds three different things and only one is the provider's
silence: the provider sending nothing, the provider sending reasoning frames
that are not reply text, or this process holding bytes it already read (a
reader thread starved of the GIL, a slow parse). One summary line per streamed
request splits them.

**What is measured, and where.**

* *Byte arrival* -- a response event hook wraps the byte stream of the first
  response after the receipt opened (h-send-window: any content type -- the
  live Codex stream never matched a ``text/event-stream`` test, so every live
  receipt read ``chunks=0``); each chunk is stamped the moment the read returns
  in the consuming thread (the closest Python gets to the socket). The same
  stamp feeds the request's ``send_window_receipt``
  (:mod:`agent_runtime.observability.send_window_receipt`).
* *Parse* -- ``observe_stream_event`` is called from the Codex consume loop's
  ``on_event`` (one fork seam line in ``agent/codex_runtime.py``) when the SDK
  hands over a parsed event.
* *Read->parse lag* -- for each event, parse time minus the arrival of the
  latest chunk read before it: a LOWER bound on that event's lag (its bytes
  arrived no later than that chunk), so a large value is a real local delay.
  ``first_lag_ms`` is the window-opening event's own (on a cold process it
  carries the SDK's one-off event-model build, measured ~460 ms offline);
  ``max_lag_ms`` is the largest over the rest of the window, text included.
* *Stall probe* -- from the first event to the first output-text delta a daemon
  thread sleeps ``STALL_INTERVAL_S`` at a time and records how late it wakes.
  A starved reader cannot stamp its own late wake-up; the probe can.
* *Reasoning volume* -- the terminal event's ``usage.output_tokens`` and
  ``output_tokens_details.reasoning_tokens``, the reasoning-summary characters
  streamed, and ``gap_ms_per_reasoning_token``: a multi-second gap over a
  handful of reasoning tokens points away from model thinking.

All window times are milliseconds from the first parsed event.

**The turn's reasoning (h-think-tokens).** The same window feeds the Thinking
row: :func:`bind_turn_reasoning` opens a :class:`TurnReasoning` tally on the
agent for one turn, and every request that reaches its terminal event folds in
its ``reasoning_tokens`` and its reasoning time -- first event to the first
reply output (output text, or a function call's arguments on a tool round),
the terminal event when neither came. ``fields()`` is ``{}`` when no request
reported a reasoning count, so a provider that reports none leaves the turn's
fields ABSENT, and a reported zero stays ``0``.

**Cost and failure.** A few attribute writes per chunk and per event, one
short-lived thread per request, one ``INFO`` line per request. Every entry
point is fail-open: an instrument is never the reason a request fails.
"""

from __future__ import annotations

import functools
import logging
import threading
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, NamedTuple

from agent_runtime.observability.send_window_receipt import SendWindow

__layer__ = "policy"

logger = logging.getLogger(__name__)

STREAM_GAP_RECEIPT = "stream_gap_receipt"
TEXT_DELTA_TYPE = "response.output_text.delta"
FUNCTION_ARGS_DELTA_TYPE = "response.function_call_arguments.delta"
REASONING_SUMMARY_DELTA_TYPE = "response.reasoning_summary_text.delta"
TERMINAL_TYPES = frozenset({"response.completed", "response.incomplete", "response.failed"})
#: The anthropic Messages stream's vocabulary (RT-ANTHROPIC-STREAM-RECEIPT-ABANDONED):
#: its deltas are typed on ``event.delta.type``, its terminal event is
#: ``message_stop`` and its cumulative ``usage.output_tokens`` rides
#: ``message_delta``. Folded onto the Codex roles in :func:`_event_role`.
ANTHROPIC_DELTA_TYPE = "content_block_delta"
ANTHROPIC_USAGE_TYPE = "message_delta"
ANTHROPIC_TERMINAL_TYPE = "message_stop"
STALL_INTERVAL_S = 0.01
#: The ``run.progress`` step of the ONE stored event that carries a turn's
#: reasoning counts (``ChatProgressSink.record_reasoning_usage``); the trace
#: projection folds it onto the turn's Thinking rows.
REASONING_USAGE_STEP = "reasoning_usage"
STALL_REPORT_FLOOR_MS = 50.0

_AGENT_ATTR = "_hermes_stream_gap_receipt"
#: The receipt of the request about to go out on an httpx client. The hooks read
#: it from the CLIENT, never from an agent captured when the hook was installed:
#: a client outlives the agent that first hooked it (the request-client slot, a
#: rebuilt actor), and a hook bound to that first agent stamped a finished
#: receipt while the live one read ``chunks=0``.
_CLIENT_ATTR = "_hermes_open_stream_gap_receipt"
_TURN_ATTR = "_hermes_turn_reasoning"
_HOOK_MARK = "_hermes_stream_gap_hook"


def _field(obj: Any, name: str) -> Any:
    value = getattr(obj, name, None)
    if value is None and isinstance(obj, dict):
        value = obj.get(name)
    return value


class _EventRole(NamedTuple):
    """One parsed event, read: the kind counted in ``kinds=``, its role
    (``text`` / ``args`` / ``reasoning`` / ``terminal`` / ``None``), the text it
    carries, and where its usage lives (``None``: nowhere; ``""``: the event;
    else that attribute)."""

    kind: str
    role: str | None
    value: str
    usage_from: str | None


#: ``type`` -> ``(role, text field, usage source)``, both wires' top-level events.
_EVENT_ROLES: dict[str, tuple[str | None, str | None, str | None]] = {
    TEXT_DELTA_TYPE: ("text", "delta", None),
    FUNCTION_ARGS_DELTA_TYPE: ("args", None, None),
    REASONING_SUMMARY_DELTA_TYPE: ("reasoning", "delta", None),
    **{terminal: ("terminal", None, "response") for terminal in TERMINAL_TYPES},
    ANTHROPIC_TERMINAL_TYPE: ("terminal", None, None),
    ANTHROPIC_USAGE_TYPE: (None, None, ""),
}

#: The anthropic ``content_block_delta``'s ``delta.type`` -> ``(role, text field)``.
_ANTHROPIC_DELTA_ROLES: dict[str, tuple[str | None, str | None]] = {
    "text_delta": ("text", "text"),
    "input_json_delta": ("args", None),
    "thinking_delta": ("reasoning", "thinking"),
}


def _event_role(event: Any) -> _EventRole:
    """Read one parsed event of either wire through the two tables above.

    The anthropic wire types its deltas on ``event.delta.type``, so its kind
    keeps that type (``content_block_delta.text_delta``) — the event type alone
    would fold every delta into one bucket.
    """

    kind = str(_field(event, "type") or "?")
    role, text_field, usage_from = _EVENT_ROLES.get(kind, (None, None, None))
    source = event
    if kind == ANTHROPIC_DELTA_TYPE:
        source = _field(event, "delta")
        delta_type = str(_field(source, "type") or "?") if source is not None else "?"
        kind = f"{kind}.{delta_type}"
        role, text_field = _ANTHROPIC_DELTA_ROLES.get(delta_type, (None, None))
    value = str(_field(source, text_field) or "") if text_field and source is not None else ""
    return _EventRole(kind, role, value, usage_from)


class _StallProbe:
    """A sampler thread recording its own wake-up lateness until stopped."""

    def __init__(self, interval_s: float = STALL_INTERVAL_S) -> None:
        self.interval_s = interval_s
        self.samples = 0
        self.max_late_ms = 0.0
        self.late_over_floor_ms = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="stream-gap-stall-probe", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        clock = time.perf_counter
        while True:
            before = clock()
            if self._stop.wait(self.interval_s):
                return
            late_ms = max(0.0, (clock() - before - self.interval_s) * 1000.0)
            self.samples += 1
            self.max_late_ms = max(self.max_late_ms, late_ms)
            if late_ms >= STALL_REPORT_FLOOR_MS:
                self.late_over_floor_ms += late_ms


def receipt_value(value: Any) -> str:
    """One receipt field: ``na`` for unknown, one decimal for a float, else ``str``."""

    if value is None:
        return "na"
    if isinstance(value, float):
        return f"{value:.1f}"
    return str(value)


@dataclass
class StreamGapReceipt:
    """One streamed request's first-event -> first-text window."""

    clock: Callable[[], float] = time.perf_counter
    probe_factory: Callable[[], _StallProbe] | None = _StallProbe
    first_event_at: float | None = None
    text_at: float | None = None
    last_chunk_at: float | None = None
    text_chunk_at: float | None = None
    window_chunks: list[tuple[float, int]] = field(default_factory=list)
    kinds: Counter = field(default_factory=Counter)
    parse_ms: list[float] = field(default_factory=list)
    first_lag_ms: float | None = None
    max_lag_ms: float | None = None
    text_lag_ms: float | None = None
    reasoning_summary_chars: int = 0
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    end: str | None = None
    reply_at: float | None = None
    terminal_at: float | None = None
    logged: bool = False
    probe: _StallProbe | None = None
    #: h-send-window: the request's send window (request start -> first event).
    send: SendWindow | None = None
    #: The byte wrap goes on the FIRST response after this receipt opened (the
    #: stream it was opened for), whatever its content type: the live Codex
    #: backend's stream never matched the old ``text/event-stream`` test.
    wrap_armed: bool = True
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # -- byte side ---------------------------------------------------------
    def on_chunk(self, size: int) -> None:
        now = self.clock()
        self.last_chunk_at = now
        if self.send is not None and self.send.first_byte_at is None:
            self.send.first_byte_at = now
        if self.first_event_at is not None and self.text_at is None:
            self.window_chunks.append((now, size))

    # -- parse side --------------------------------------------------------
    def on_event(self, event: Any) -> None:
        now = self.clock()
        read = _event_role(event)
        kind = read.kind
        is_text, is_args, is_reasoning, is_terminal = (
            read.role == role for role in ("text", "args", "reasoning", "terminal")
        )
        text = is_text and bool(read.value)
        if is_reasoning:
            self.reasoning_summary_chars += len(read.value)
        if self.reply_at is None and self.first_event_at is not None and (is_args or text):
            self.reply_at = now
        if read.usage_from is not None:
            self._read_usage(_field(event, read.usage_from) if read.usage_from else event)
        if is_terminal:
            self.terminal_at = now
        if self.text_at is not None:
            return
        lag_ms = None if self.last_chunk_at is None else max(0.0, (now - self.last_chunk_at) * 1000.0)
        if self.first_event_at is None:
            if text:
                self.reply_at = now
            # The first event's lag is reported apart: it opens the window and,
            # on a cold process, carries the SDK's one-off event-model build.
            self.first_event_at, self.first_lag_ms = now, lag_ms
            if self.send is not None:
                self.send.on_first_event(lag_ms)
            if self.probe_factory is not None:
                self.probe = self.probe_factory()
                self.probe.start()
        elif lag_ms is not None:
            self.max_lag_ms = lag_ms if self.max_lag_ms is None else max(self.max_lag_ms, lag_ms)
        if text:
            self.text_at, self.text_lag_ms, self.end = now, lag_ms, "text"
            self.text_chunk_at = self.last_chunk_at
            if self.window_chunks and self.window_chunks[-1][0] == self.text_chunk_at:
                self.window_chunks.pop()  # the chunk that delivered the text closes the window
            self._stop_probe()
            return
        self.kinds[kind] += 1
        self.parse_ms.append((now - self.first_event_at) * 1000.0)

    def _read_usage(self, response: Any) -> None:
        usage = _field(response, "usage")
        if usage is None:
            return
        output = _field(usage, "output_tokens")
        details = _field(usage, "output_tokens_details")
        reasoning = _field(details, "reasoning_tokens") if details is not None else None
        self.output_tokens = int(output) if isinstance(output, (int, float)) else None
        self.reasoning_tokens = int(reasoning) if isinstance(reasoning, (int, float)) else None

    def _stop_probe(self) -> None:
        if self.probe is not None:
            self.probe.stop()

    # -- the line ----------------------------------------------------------
    def gap_ms(self) -> float | None:
        if self.first_event_at is None or self.text_at is None:
            return None
        return (self.text_at - self.first_event_at) * 1000.0

    def reasoning_ms(self) -> float | None:
        """First event -> first reply output (or the terminal event when none came)."""
        end = self.reply_at if self.reply_at is not None else self.terminal_at
        if self.first_event_at is None or end is None:
            return None
        return max(0.0, (end - self.first_event_at) * 1000.0)

    def fields(self) -> dict[str, Any]:
        origin = self.first_event_at

        def rel(t: float | None) -> float | None:
            return None if t is None or origin is None else (t - origin) * 1000.0

        gap = self.gap_ms()
        per_token = None
        if gap is not None and self.reasoning_tokens:
            per_token = gap / self.reasoning_tokens
        probe = self.probe
        return {
            "end": self.end or "no_text",
            "gap_ms": gap,
            "events": sum(self.kinds.values()),
            "kinds": ",".join(f"{k}:{n}" for k, n in self.kinds.most_common()) or "-",
            "chunks": len(self.window_chunks),
            "bytes": sum(size for _t, size in self.window_chunks),
            "first_chunk_ms": rel(self.window_chunks[0][0]) if self.window_chunks else None,
            "last_chunk_ms": rel(self.window_chunks[-1][0]) if self.window_chunks else None,
            "text_chunk_ms": rel(self.text_chunk_at),
            "parse_first_ms": self.parse_ms[0] if self.parse_ms else None,
            "parse_last_ms": self.parse_ms[-1] if self.parse_ms else None,
            "first_lag_ms": self.first_lag_ms,
            "max_lag_ms": self.max_lag_ms,
            "text_lag_ms": self.text_lag_ms,
            "stall_samples": probe.samples if probe else None,
            "stall_max_ms": probe.max_late_ms if probe else None,
            "stall_over50_ms": probe.late_over_floor_ms if probe else None,
            "output_tokens": self.output_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "reasoning_summary_chars": self.reasoning_summary_chars,
            "gap_ms_per_reasoning_token": per_token,
        }

    def line(self, *, request_id: Any = None, model: Any = None) -> str:
        fmt = receipt_value

        parts = [STREAM_GAP_RECEIPT, f"request={request_id or 'na'}", f"model={model or 'na'}"]
        parts += [f"{key}={fmt(value)}" for key, value in self.fields().items()]
        return " ".join(parts)

    def finish(self, *, end: str | None = None, request_id: Any = None, model: Any = None) -> str | None:
        with self._lock:
            if self.logged or self.first_event_at is None:
                self._stop_probe()
                return None
            self.logged = True
        self._stop_probe()
        if end is not None and self.end is None:
            self.end = end
        text = self.line(request_id=request_id, model=model)
        logger.info("%s", text)
        return text


@dataclass
class TurnReasoning:
    """One turn's reasoning, summed over the requests that reached a terminal event."""

    tokens: int | None = None
    ms: float = 0.0

    def fold(self, receipt: StreamGapReceipt) -> None:
        if receipt.terminal_at is None:
            return  # an abandoned attempt: no usage, no closed window
        if receipt.reasoning_tokens is not None:
            self.tokens = (self.tokens or 0) + receipt.reasoning_tokens
        self.ms += receipt.reasoning_ms() or 0.0

    def fields(self) -> dict[str, int]:
        """``reasoning_tokens`` / ``reasoning_ms``, or ``{}`` when no request reported a count."""
        if self.tokens is None:
            return {}
        return {"reasoning_tokens": self.tokens, "reasoning_ms": round(self.ms)}


@contextmanager
def bind_turn_reasoning(agent: Any) -> Iterator[TurnReasoning]:
    """Tally this turn's reasoning on *agent* for the life of the block."""

    tally = TurnReasoning()
    try:
        setattr(agent, _TURN_ATTR, tally)
    except Exception:
        logger.debug("turn reasoning tally not bound", exc_info=True)
    try:
        yield tally
    finally:
        if getattr(agent, _TURN_ATTR, None) is tally:
            try:
                delattr(agent, _TURN_ATTR)
            except Exception:
                pass


@functools.cache
def _timed_byte_stream_class() -> type:
    """``_TimedByteStream``, built on first use: the receipt's readers (``progress``,
    ``persona_chat_history.trace_rows``) take ``REASONING_USAGE_STEP`` from this module and
    must not pay the httpx import (~120 ms) for it (lane h5-boot)."""

    import httpx

    class _TimedByteStream(httpx.SyncByteStream):
        """The response's own byte stream, with each read stamped on the receipt."""

        def __init__(self, inner: httpx.SyncByteStream, receipt: StreamGapReceipt) -> None:
            self._inner = inner
            self._receipt = receipt

        def __iter__(self) -> Iterator[bytes]:
            for chunk in self._inner:
                try:
                    self._receipt.on_chunk(len(chunk))
                except Exception:
                    logger.debug("stream gap chunk stamp failed", exc_info=True)
                yield chunk

        def close(self) -> None:
            self._inner.close()

    return _TimedByteStream


def _finish_agent_receipt(agent: Any, end: str) -> None:
    receipt = getattr(agent, _AGENT_ATTR, None)
    if isinstance(receipt, StreamGapReceipt):
        request_id, model = getattr(agent, "_current_api_request_id", None), getattr(agent, "model", None)
        if receipt.send is not None:
            receipt.send.finish(end=end, request_id=request_id, model=model)
        receipt.finish(end=end, request_id=request_id, model=model)


def begin_send_window(http_client: Any, request: Any) -> SendWindow | None:
    """Open the send window of the request the client's open receipt was opened for. Never raises.

    ``None`` when there is no open receipt or it already has a window (a second
    request on one receipt -- a redirect -- keeps the first request's window).
    """

    try:
        receipt = getattr(http_client, _CLIENT_ATTR, None)
        if not isinstance(receipt, StreamGapReceipt) or receipt.send is not None:
            return None
        window = SendWindow(probe_factory=receipt.probe_factory)
        receipt.send = window
        window.begin(request)
        return window
    except Exception:
        logger.debug("send window not opened", exc_info=True)
        return None


def begin_stream_gap_receipt(agent: Any, client: Any) -> None:
    """Open a fresh receipt for the request about to be sent and hook *client*. Never raises.

    A previous receipt that never saw its terminal event is logged first with
    ``end=abandoned`` (a retried or interrupted attempt keeps its record).
    """

    try:
        _finish_agent_receipt(agent, "abandoned")
        receipt = StreamGapReceipt()
        setattr(agent, _AGENT_ATTR, receipt)
        http_client = getattr(client, "_client", None)
        hooks = getattr(http_client, "event_hooks", None)
        if not isinstance(hooks, dict):
            return
        setattr(http_client, _CLIENT_ATTR, receipt)
        if any(getattr(hook, _HOOK_MARK, False) for hook in hooks.get("response", ())):
            return

        def _on_response(response: Any) -> None:
            try:
                receipt = getattr(http_client, _CLIENT_ATTR, None)
                if not isinstance(receipt, StreamGapReceipt) or not receipt.wrap_armed:
                    return
                receipt.wrap_armed = False
                if receipt.send is not None:
                    receipt.send.content_type = str(response.headers.get("content-type", "")) or None
                import httpx

                stream, timed = response.stream, _timed_byte_stream_class()
                if isinstance(stream, httpx.SyncByteStream) and not isinstance(stream, timed):
                    response.stream = timed(stream, receipt)
            except Exception:
                logger.debug("stream gap byte stamps not attached", exc_info=True)

        setattr(_on_response, _HOOK_MARK, True)
        http_client.event_hooks = {**hooks, "response": [*hooks.get("response", ()), _on_response]}
    except Exception:
        logger.debug("stream gap receipt install skipped", exc_info=True)


#: The anthropic request client's ``messages`` resource, once its ``stream`` is
#: wrapped (``_ANTHROPIC_AGENT_ATTR`` names the agent its events go to).
_ANTHROPIC_WRAP_MARK = "_hermes_stream_gap_wrapped"
_ANTHROPIC_AGENT_ATTR = "_hermes_stream_gap_agent"


class _ObservedMessageStream:
    """The SDK's ``MessageStream``, with each event it yields handed to
    :func:`observe_stream_event` first. Everything else is the stream's own
    (``response``, ``get_final_message``, ``_raw_stream`` …), read and written
    through to it."""

    def __init__(self, inner: Any, resource: Any) -> None:
        object.__setattr__(self, "_hermes_inner", inner)
        object.__setattr__(self, "_hermes_resource", resource)

    def __iter__(self) -> Iterator[Any]:
        for event in self._hermes_inner:
            observe_stream_event(getattr(self._hermes_resource, _ANTHROPIC_AGENT_ATTR, None), event)
            yield event

    def __getattr__(self, name: str) -> Any:
        return getattr(self._hermes_inner, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._hermes_inner, name, value)


class _ObservedStreamManager:
    """``messages.stream(...)``'s manager; ``__enter__`` answers the observed stream."""

    def __init__(self, inner: Any, resource: Any) -> None:
        self._hermes_inner = inner
        self._hermes_resource = resource

    def __enter__(self) -> Any:
        return _ObservedMessageStream(self._hermes_inner.__enter__(), self._hermes_resource)

    def __exit__(self, *exc: object) -> Any:
        return self._hermes_inner.__exit__(*exc)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._hermes_inner, name)


def observe_anthropic_stream_events(agent: Any, client: Any) -> None:
    """Route the anthropic request client's stream events through the receipt. Never raises.

    RT-ANTHROPIC-STREAM-RECEIPT-ABANDONED: the Codex consume loop calls
    :func:`observe_stream_event` from a fork seam; the anthropic one
    (``agent/chat_completion_helpers.py``) has none, so every anthropic
    ``send_window_receipt`` closed ``end=abandoned`` when the NEXT request began.
    Rather than a new seam in that upstream file, the request client's
    ``messages.stream`` is wrapped here, at the checkout hook
    (``transport_phase_trace.install_transport_phase_trace``) the anthropic
    client already passes. Idempotent per client; each install re-points it at
    *agent*.
    """

    try:
        messages = getattr(client, "messages", None)
        stream = getattr(messages, "stream", None)
        if messages is None or not callable(stream):
            return
        setattr(messages, _ANTHROPIC_AGENT_ATTR, agent)
        # Read off the instance dict: a stand-in that answers every attribute
        # (a mock) must not look wrapped before it is.
        if (getattr(messages, "__dict__", None) or {}).get(_ANTHROPIC_WRAP_MARK):
            return

        def _observed_stream(*args: Any, **kwargs: Any) -> Any:
            return _ObservedStreamManager(stream(*args, **kwargs), messages)

        messages.stream = _observed_stream
        setattr(messages, _ANTHROPIC_WRAP_MARK, True)
    except Exception:
        logger.debug("anthropic stream observation not installed", exc_info=True)


def observe_stream_event(agent: Any, event: Any) -> None:
    """Record one parsed SSE event; log the receipt on the terminal event. Never raises.

    Called from both wires' consume loops: the Codex Responses loop
    (``agent/codex_runtime.py``, one fork seam) and the anthropic Messages loop,
    through :func:`observe_anthropic_stream_events`'s wrapped stream.
    """

    try:
        receipt = getattr(agent, _AGENT_ATTR, None)
        if not isinstance(receipt, StreamGapReceipt):
            return
        receipt.on_event(event)
        send = receipt.send
        if send is not None and send.first_event_at is not None and not send.logged:
            send.finish(request_id=getattr(agent, "_current_api_request_id", None),
                        model=getattr(agent, "model", None))
        if _event_role(event).role == "terminal":
            tally = getattr(agent, _TURN_ATTR, None)
            if isinstance(tally, TurnReasoning) and not receipt.logged:
                tally.fold(receipt)
            _finish_agent_receipt(agent, "no_text")
    except Exception:
        logger.debug("stream gap event observe failed", exc_info=True)


__all__ = [
    "REASONING_USAGE_STEP",
    "STREAM_GAP_RECEIPT",
    "StreamGapReceipt",
    "TurnReasoning",
    "begin_send_window",
    "begin_stream_gap_receipt",
    "bind_turn_reasoning",
    "observe_anthropic_stream_events",
    "observe_stream_event",
]

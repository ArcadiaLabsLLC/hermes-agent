"""Transport stamps for a chat turn's provider request (h-chatperf, 2026-10-03).

**The question this answers.** Cold turn ``1e4c06ba`` (Windows, 2026-10-03)
spent 9.0 s between "request client created" and the first parsed SSE event,
with nothing on the record inside that span. That window holds four different
things -- the TCP connect, the TLS handshake, the upload of a 31k-token body,
and the provider's own wait -- and only the last one is the provider's. These
stamps split it, so "the provider is slow" and "hermes could not get the request
out" stop being one number.

**How.** httpcore reports its connection lifecycle to a ``trace`` callable it
finds in ``request.extensions``. An httpx ``request`` event hook runs before the
transport sees the request, so it can put that callable there. The callable maps
three httpcore events onto three phase marks and announces each through the
same timing-marker payload the conversation loop already uses
(``conversation_observability._emit_phase_marker``), because this layer cannot
hold the turn's :class:`~agent_runtime.chat_turn.engine.mission_chat_phases.TurnPhaseMarks`.

* ``connection.start_tls.complete`` -> ``tls_done``. A request that rode a
  pooled connection never does a handshake, so its turn has NO ``tls_done`` --
  the absence is the connection-reuse receipt, not a gap.
* ``http11|http2 .send_request_body.complete`` -> ``request_sent``.
* ``http11|http2 .receive_response_headers.complete`` -> ``response_headers``.

``client_built`` is announced by :func:`install_transport_phase_trace` itself:
it is called where the stream is opened, by which point the request client
exists.

**Cost and failure.** One dict lookup per httpcore event; nothing per SSE
frame. Every path is fail-open -- an instrument must never be the reason a
request fails -- and an already-present ``trace`` (a caller's own) is chained,
never replaced.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from typing import Any, Callable, Iterator

from agent_runtime.observability.conversation import TRANSPORT_CLIENT_BUILT_STEP, TRANSPORT_REQUEST_SENT_STEP, TRANSPORT_RESPONSE_HEADERS_STEP, TRANSPORT_TLS_DONE_STEP, _emit_phase_marker
from agent_runtime.observability.send_window_receipt import SendWindow
from agent_runtime.observability.transport_dispatch_evidence import AttemptFact, note_attempt
from agent_runtime.observability.stream_gap_receipt import begin_send_window, begin_stream_gap_receipt, observe_anthropic_stream_events
from agent_runtime.vocabulary.process_state import register_process_state

__layer__ = "policy"

logger = logging.getLogger(__name__)

#: httpcore trace event -> the timing-marker step it announces. Closed: every
#: other event (connect started, headers sent, body chunks, ...) is ignored.
TRACE_EVENT_STEPS: dict[str, str] = {
    "connection.start_tls.complete": TRANSPORT_TLS_DONE_STEP,
    "http11.send_request_body.complete": TRANSPORT_REQUEST_SENT_STEP,
    "http2.send_request_body.complete": TRANSPORT_REQUEST_SENT_STEP,
    "http11.receive_response_headers.complete": TRANSPORT_RESPONSE_HEADERS_STEP,
    "http2.receive_response_headers.complete": TRANSPORT_RESPONSE_HEADERS_STEP,
}

_HOOK_MARK = "_hermes_transport_phase_trace_hook"
#: The agent whose turn the client's next request belongs to, re-pointed on
#: every install: the hook outlives the agent that installed it (h-send-window).
_CLIENT_AGENT_ATTR = "_hermes_transport_trace_agent"

#: ``listener(agent) -> int | None``, run in order when a turn's request body has left
#: (``request_sent``); a returned int is the ms of held writes it ran, charged to the send
#: window's ``persist_ms``. Registered by their owners (``on_request_sent``).
_REQUEST_SENT_LISTENERS: list[Callable[[Any], int | None]] = []
#: ``listener(http_client, agent_attr_name)``, run where a turn's httpx client is traced
#: (``on_client_traced``); the agent of the client's current turn is that attribute.
_CLIENT_TRACED_LISTENERS: list[Callable[[Any, str], None]] = []


def _keep_listeners() -> None:
    """The reset keeps both lists: the listeners are import-time wiring declared by their
    owning modules, and emptying them would lose wiring that no re-import puts back (the
    lists are declarations, like ``process_state``'s own registry, not state)."""


register_process_state(__name__, _keep_listeners, holds=("_REQUEST_SENT_LISTENERS", "_CLIENT_TRACED_LISTENERS"))


def on_request_sent(listener: Callable[[Any], int | None], *, first: bool = False) -> None:
    """Run *listener(agent)* at each turn's ``request_sent``; *first* puts it ahead of the rest."""

    if listener in _REQUEST_SENT_LISTENERS:
        return
    if first:
        _REQUEST_SENT_LISTENERS.insert(0, listener)
    else:
        _REQUEST_SENT_LISTENERS.append(listener)


def on_client_traced(listener: Callable[[Any, str], None]) -> None:
    """Run *listener(http_client, agent_attr_name)* wherever a turn's httpx client is traced."""

    if listener not in _CLIENT_TRACED_LISTENERS:
        _CLIENT_TRACED_LISTENERS.append(listener)


def _run_request_sent(agent: Any, window: SendWindow | None) -> None:
    for listener in tuple(_REQUEST_SENT_LISTENERS):
        try:
            persist_ms = listener(agent)
        except Exception:
            logger.debug("request-sent listener raised", exc_info=True)
            continue
        if persist_ms is not None and window is not None:
            window.persist_ms = persist_ms


def _run_client_traced(http_client: Any) -> None:
    for listener in tuple(_CLIENT_TRACED_LISTENERS):
        try:
            listener(http_client, _CLIENT_AGENT_ATTR)
        except Exception:
            logger.debug("client-traced listener raised", exc_info=True)


def phase_trace_for(
    agent: Any, chained: Callable[..., Any] | None = None, window: SendWindow | None = None,
) -> Callable[[str, Any], None]:
    """The httpcore ``trace`` callable that announces this agent's stamps.

    Every event also reaches *window* (h-send-window), the request's
    ``send_window_receipt``.
    """

    def _trace(event_name: str, info: Any) -> None:
        if window is not None:
            try:
                window.on_trace(event_name)
            except Exception:
                logger.debug("send window trace stamp failed", exc_info=True)
        started = window.clock() if window is not None else None
        try:
            if chained is not None:
                try:
                    chained(event_name, info)
                except Exception:
                    logger.debug("chained transport trace raised", exc_info=True)
            # RT-PROVIDER-REQUEST-START: this attempt's request reached the hooked transport.
            note_attempt(agent, AttemptFact.TRACED)
            step = TRACE_EVENT_STEPS.get(event_name)
            if step is not None:
                _emit_phase_marker(agent, step)
            if step == TRANSPORT_REQUEST_SENT_STEP:
                note_attempt(agent, AttemptFact.SENT)
            if step == TRANSPORT_REQUEST_SENT_STEP and agent is not None:
                # h-turn1-conn's held persist writes (first), then h-title-defer's held title
                # upgrade: their owners' listeners, now that the request is out.
                _run_request_sent(agent, window)
        finally:
            if window is not None and started is not None:
                window.callback_ms += max(0.0, (window.clock() - started) * 1000.0)
                window.callback_count += 1

    return _trace


#: Set while the provider pre-connect checks out a request client: that checkout
#: is not a turn, so it announces no ``client_built`` and opens no receipt (the
#: OpenAI arm says so with ``reason="prewarm_preconnect"``; the anthropic
#: checkout carries no reason, so the pre-connect holds this instead).
_PRECONNECT = threading.local()


@contextlib.contextmanager
def preconnect_checkout() -> Iterator[None]:
    """Mark this thread's request-client checkout as the pre-connect's, not a turn's."""

    previous = getattr(_PRECONNECT, "active", False)
    _PRECONNECT.active = True
    try:
        yield
    finally:
        _PRECONNECT.active = previous


def install_transport_phase_trace(agent: Any, client: Any) -> None:
    """Announce ``client_built`` and hook *client*'s httpx requests. Never raises.

    Idempotent per httpx client: the hook is marked, and a second install on
    the same client re-announces ``client_built`` (which the turn's
    first-mark-wins rule then ignores) and re-points the hook at *agent*.
    """

    if getattr(_PRECONNECT, "active", False):
        return  # a pre-connect checkout is not a turn (RT-ANTHROPIC-CONN-PER-TURN)
    _emit_phase_marker(agent, TRANSPORT_CLIENT_BUILT_STEP)
    begin_stream_gap_receipt(agent, client)  # h-stream-gap: a fresh receipt per opened stream
    if str(getattr(agent, "api_mode", "") or "") == "anthropic_messages":
        observe_anthropic_stream_events(agent, client)  # its events reach the receipt
    try:
        http_client = getattr(client, "_client", None)
        hooks = getattr(http_client, "event_hooks", None)
        if not isinstance(hooks, dict):
            return
        setattr(http_client, _CLIENT_AGENT_ATTR, agent)
        # RT-ITERATION-SUMMARY-CALL-UNCOUNTED: the summary call fires no post_api_request; its owner's
        # client-traced listener reads its usage here.
        _run_client_traced(http_client)
        hooks = http_client.event_hooks
        if any(getattr(hook, _HOOK_MARK, False) for hook in hooks.get("request", ())):
            note_attempt(agent, AttemptFact.HOOKED)  # the per-attempt fact the settle reads
            return

        def _on_request(request: Any) -> None:
            try:
                extensions = request.extensions
                window = begin_send_window(http_client, request)  # h-send-window
                current = getattr(http_client, _CLIENT_AGENT_ATTR, None)
                extensions["trace"] = phase_trace_for(current, extensions.get("trace"), window)
            except Exception:
                logger.debug("transport phase trace not attached", exc_info=True)

        setattr(_on_request, _HOOK_MARK, True)
        # httpx copies on assignment; rebuild the mapping (the served-model
        # capture in ``agent/served_model.py`` installs its hook the same way).
        http_client.event_hooks = {**hooks, "request": [*hooks.get("request", ()), _on_request]}
        note_attempt(agent, AttemptFact.HOOKED)  # the per-attempt fact the settle reads
    except Exception:
        logger.debug("transport phase trace install skipped", exc_info=True)


#: API modes whose request client is hooked where the stream OPENS, not at checkout: the Codex
#: Responses stream installs in ``codex_runtime._open_codex_stream``, so its ``client_built`` keeps
#: meaning "the stream open begins".
_HOOKED_AT_STREAM_OPEN = frozenset({"codex_responses"})


def install_request_client_trace(agent: Any, client: Any, *, reason: str = "") -> None:
    """Hook the OpenAI-SDK request client a turn checks out (chat completions and the rest).

    Before it only the Anthropic checkout and the Codex stream open were hooked, so a chat
    completions turn never marked ``request_sent`` and ``provider_request_dispatched`` could
    not be positive on it (runtime-queue row "Provider request-start evidence ..."). The
    pre-connect's checkout (``reason="prewarm_preconnect"``) is not a turn and is skipped.
    Never raises.
    """

    try:
        if reason == "prewarm_preconnect" or str(getattr(agent, "api_mode", "") or "") in _HOOKED_AT_STREAM_OPEN:
            return
        install_transport_phase_trace(agent, client)
    except Exception:
        logger.debug("request client trace not installed", exc_info=True)


__all__ = [
    "TRACE_EVENT_STEPS",
    "install_request_client_trace",
    "install_transport_phase_trace",
    "on_client_traced",
    "on_request_sent",
    "phase_trace_for",
    "preconnect_checkout",
]

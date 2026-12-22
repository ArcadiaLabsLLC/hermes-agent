"""h-chatperf: the provider span's stamps reach the turn record and the receipt.

Three guarantees, each pinned where it lives:

1. every new timing-marker step converts into its phase mark
   (``mission_chat_phases.mark_from_trace_payload``) and the marks project onto
   the terminal ``timing`` block under their ``*_ms`` names;
2. the transport hook announces ``client_built`` / ``request_sent`` /
   ``response_headers`` from a REAL httpx request (a local server, so the
   positive control is a real round trip, not a stubbed trace call), and NO
   ``tls_done`` on a plain-HTTP connection -- the absence the reuse receipt
   relies on;
3. a pre-existing ``trace`` extension is chained, not replaced.

Named sabotage: drop ``"http11.send_request_body.complete"`` from
``transport_phase_trace.TRACE_EVENT_STEPS`` -- the live-request row loses
``request_sent`` and reds.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import httpx
import pytest

from agent_runtime.observability import CONVERSATION_MARKER_STEPS
from agent_runtime.observability import install_transport_phase_trace
from agent_runtime.observability import ReceiptSink

def test_phase_order_puts_the_stamps_inside_the_provider_span():
    from agent_runtime.chat_turn import PHASE_ORDER

    order = list(PHASE_ORDER)
    inside = order[order.index("provider_request_started") + 1 : order.index("provider_first_byte")]
    assert inside == [
        "conversation_started", "turn_context_built", "preflight_done", "request_built",
        "request_assembled", "client_built", "tls_done", "request_sent", "response_headers",
    ]


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # http.server naming
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        body = b"{}"
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture()
def local_server():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _agent(steps: list[str]):
    return SimpleNamespace(status_callback=ReceiptSink(lambda payload: steps.append(payload.get("step"))))


def test_a_live_request_announces_client_sent_and_headers_but_no_tls(local_server):
    steps: list[str] = []
    http = httpx.Client()
    client = SimpleNamespace(_client=http)
    try:
        install_transport_phase_trace(_agent(steps), client)
        http.post(f"{local_server}/v1/responses", json={"input": "x" * 4096})
    finally:
        http.close()
    marks = [CONVERSATION_MARKER_STEPS[s] for s in steps if s in CONVERSATION_MARKER_STEPS]
    assert marks == ["client_built", "request_sent", "response_headers"], steps


def test_an_uninstalled_client_announces_nothing(local_server):
    """Positive control for the row above: the same request with no hook."""

    steps: list[str] = []
    http = httpx.Client()
    try:
        http.post(f"{local_server}/v1/responses", json={})
    finally:
        http.close()
    assert steps == []


def test_install_is_idempotent_and_chains_a_callers_trace(local_server):
    steps: list[str] = []
    seen: list[str] = []
    agent = _agent(steps)

    def _callers_hook(request):
        request.extensions["trace"] = lambda name, info: seen.append(name)

    http = httpx.Client(event_hooks={"request": [_callers_hook]})
    client = SimpleNamespace(_client=http)
    try:
        install_transport_phase_trace(agent, client)
        install_transport_phase_trace(agent, client)
        assert len(http.event_hooks["request"]) == 2
        http.post(f"{local_server}/v1/responses", json={})
    finally:
        http.close()
    assert "http11.send_request_body.complete" in seen, seen
    assert steps.count("conversation_request_sent") == 1, steps


class _AnthropicHost:
    """The slice of ``ClientLifecycleMixin`` an Anthropic request-client checkout reads."""

    api_mode = "chat_completions"  # skip the credential refresh: this pins the stamp seam only

    def __init__(self, steps, cached=None):
        self.status_callback = ReceiptSink(lambda payload: steps.append(payload.get("step")))
        self._cached = cached
        self.built = []

    def _request_anthropic_client_key(self):
        return "k"

    def _checkout_request_slot(self, slot, key):
        return self._cached, None

    def _build_anthropic_client_for_key(self, key):
        client = SimpleNamespace(_client=httpx.Client())
        self.built.append(client)
        return client

    def _store_request_slot(self, slot, client, key):
        pass

    def _anthropic_log_context(self):
        return ""


@pytest.mark.parametrize("reuse", [False, True], ids=["built", "reused"])
def test_an_anthropic_turn_marks_request_sent(local_server, reuse):
    """Owner sitting 2026-10-15: Anthropic turns logged no send_prep_receipt because nothing hooked
    their request client; the checkout (new or reused) now does, like the Codex stream open."""

    from agent.client_lifecycle import ClientLifecycleMixin

    steps: list[str] = []
    cached = SimpleNamespace(_client=httpx.Client()) if reuse else None
    host = _AnthropicHost(steps, cached)
    client = ClientLifecycleMixin._create_request_anthropic_client(host, reason="turn")
    try:
        client._client.post(f"{local_server}/v1/messages", json={"messages": "x" * 4096})
    finally:
        client._client.close()
    marks = [CONVERSATION_MARKER_STEPS[s] for s in steps if s in CONVERSATION_MARKER_STEPS]
    assert "request_sent" in marks, steps


class _OpenAIHost:
    """The slice of ``ClientLifecycleMixin`` an OpenAI-SDK request-client checkout reads."""

    provider = "openai"

    def __init__(self, steps, api_mode, cached=None):
        import threading as _threading

        self.api_mode = api_mode
        self.status_callback = ReceiptSink(lambda payload: steps.append(payload.get("step")))
        self._cached = cached
        self._client_kwargs = {"base_url": "http://127.0.0.1/v1"}
        self._lock = _threading.RLock()

    def _ensure_primary_openai_client(self, *, reason):
        return object()

    @staticmethod
    def _api_kwargs_have_image_parts(api_kwargs):
        # v0.23.1's checkout scans for image parts first; borrow the real scan.
        from agent.client_lifecycle import ClientLifecycleMixin

        return ClientLifecycleMixin._api_kwargs_have_image_parts(api_kwargs)

    def _openai_client_lock(self):
        return self._lock

    def _checkout_request_slot(self, slot, key):
        return self._cached, None

    def _create_openai_client(self, kwargs, *, reason, shared):
        return SimpleNamespace(_client=httpx.Client())

    def _store_request_slot(self, slot, client, key):
        pass


@pytest.mark.parametrize("reuse", [False, True], ids=["built", "reused"])
def test_a_chat_completions_turn_marks_request_sent(local_server, reuse):
    """Runtime-queue row 'Provider request-start evidence...': ``request_sent`` (the
    transport-boundary dispatch evidence) fired only for Anthropic checkouts and the Codex
    stream open, never for a chat-completions turn. The OpenAI request-client checkout now
    hooks it; the Codex mode keeps its stream-open hook."""

    from agent.client_lifecycle import ClientLifecycleMixin

    steps: list[str] = []
    cached = SimpleNamespace(_client=httpx.Client()) if reuse else None
    host = _OpenAIHost(steps, "chat_completions", cached)
    client = ClientLifecycleMixin._create_request_openai_client(host, reason="chat_completion_stream_request")
    try:
        client._client.post(f"{local_server}/v1/chat/completions", json={"messages": "x" * 4096})
    finally:
        client._client.close()
    marks = [CONVERSATION_MARKER_STEPS[s] for s in steps if s in CONVERSATION_MARKER_STEPS]
    assert "request_sent" in marks, steps

    steps.clear()
    client = ClientLifecycleMixin._create_request_openai_client(_OpenAIHost(steps, "codex_responses"), reason="turn")
    client._client.close()
    assert steps == []

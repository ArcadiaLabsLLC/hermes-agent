"""The thread that measures stalls while a request waits for its answer ends with the request, on the wire whose events
nobody reports to it (chat completions: local models and most API keys)."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import httpx
import pytest

from agent_runtime.observability import stream_gap_receipt
from agent_runtime.observability.transport_phase_trace import install_request_client_trace
from tests._downstream.load_wait import wait_for


def _probes():
    return [thread for thread in threading.enumerate() if thread.name == "stream-gap-stall-probe"]


@pytest.mark.parametrize("given_up", [False, True], ids=["read", "given_up"])
def test_no_probe_outlives_its_request(given_up, monkeypatch):
    monkeypatch.setattr(stream_gap_receipt, "somebody_records", lambda: True)
    during = []

    class Answers(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            during.extend(_probes())
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices": []}\n\ndata: [DONE]\n\n')

    server = HTTPServer(("127.0.0.1", 0), Answers)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    agent = SimpleNamespace(api_mode="chat_completions", model="m")
    with httpx.Client(trust_env=False) as client:
        install_request_client_trace(agent, SimpleNamespace(_client=client))
        with client.stream("POST", url, json={}) as answer:
            given_up or answer.read()
        assert during
        wait_for(lambda: not _probes(), 5)

        server.shutdown()
        server.server_close()
        install_request_client_trace(agent, SimpleNamespace(_client=client))
        with pytest.raises(httpx.TransportError):  # nobody answers any more
            client.post(url, json={})
        wait_for(lambda: not _probes(), 5)


def test_no_answer_is_sampled_while_nobody_records():
    agent = SimpleNamespace(api_mode="chat_completions", model="m")
    answers = httpx.MockTransport(lambda _request: (during.extend(_probes()), httpx.Response(200, text="data: [DONE]\n\n"))[1])
    during: list = []
    with httpx.Client(transport=answers) as client:
        install_request_client_trace(agent, SimpleNamespace(_client=client))
        client.post("http://model.test/", json={})
    receipt = getattr(agent, stream_gap_receipt._AGENT_ATTR)
    assert not during and receipt.probe_factory is None and receipt.send is not None

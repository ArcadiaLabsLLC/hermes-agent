"""A loopback HTTP model whose reply can be held, cut off or scripted (:class:`HeldModel`; the Eternia QA fixture's
``[[qa:hold]]`` is its ``hold``). Not a test module."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable


class HeldModel(ThreadingHTTPServer):
    """An OpenAI-compatible model. ``hold`` set: a chat call waits for ``release`` (or the client hanging up)."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.daemon_threads = True
        self.entered, self.release = threading.Event(), threading.Event()
        self.hold = True
        #: Which chat calls ``hold`` holds; the others answer at once (two agents, one model server).
        self.hold_if: Callable[[dict], bool] = lambda body: True
        #: Text a held call streams BEFORE it waits: the half-written reply a Stop lands on.
        self.partial = ""
        #: Every chat request body, in arrival order (the QA fixture's ``/qa/state``).
        self.requests: list[dict] = []
        #: ``reply(body) -> (text or a whole delta, finish_reason)`` for a call that is not held.
        self.reply: Callable[[dict], tuple[Any, str]] = lambda body: ("Thanks, noted.", "stop")
        #: ``(HTTP status, error body)`` every chat call is refused with instead (a provider's 429).
        self.refuse: tuple[int, dict] | None = None
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def configure(self, home) -> None:
        (home / "config.yaml").write_text(
            "model:\n  default: test-model\n  provider: custom:held\n"
            f"providers:\n  held:\n    api: http://127.0.0.1:{self.server_port}/v1\n    api_key: isolated\n"
            "dashboard:\n  turn_isolation: false\nmcp_servers: {}\n", encoding="utf-8")

    def close(self) -> None:
        self.release.set()
        self.shutdown()
        self.server_close()

    def user_texts(self, index: int = -1) -> list[str]:
        """The user messages of one chat request, as the model read them."""

        return [str(m.get("content")) for m in self.requests[index]["messages"] if m.get("role") == "user"]


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self._send("application/json", json.dumps({"object": "list", "data": [{"id": "test-model"}]}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.path.endswith("/chat/completions"):  # the client's context-length probe (/api/show)
            self.send_error(404)
            return
        self.server.requests.append(body)
        if self.server.refuse is not None:
            status, error = self.server.refuse
            data = json.dumps(error).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()  # HTTP/1.0: the stream ends when the connection closes
        base = {"id": "r", "object": "chat.completion.chunk", "created": 1, "model": "test-model"}

        def chunk(delta: dict, finish: str | None, **extra) -> None:
            row = {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}], **extra}
            self.wfile.write(("data: " + json.dumps(row) + "\n\n").encode())
            self.wfile.flush()

        held = self.server.hold and self.server.hold_if(body)
        try:
            if held and self.server.partial:
                chunk({"role": "assistant", "content": self.server.partial}, None)
            if held or not self.server.hold:
                self.server.entered.set()
            if held:
                self.server.release.wait(60)
            text, finish = self.server.reply(body)
            chunk(text if isinstance(text, dict) else {"role": "assistant", "content": text}, None)
            chunk({}, finish, usage={"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15})
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass  # the stopped turn hung up

    def _send(self, kind, data):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

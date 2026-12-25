"""A voice provider's key stays on the host it was set for."""

from __future__ import annotations

import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def seen():
    """``(address, seen)``: a server that sends every request on to another host, and what each of the two was asked."""
    seen, servers = {"here": [], "there": []}, []

    def serve(host, name, to=""):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["content-length"]))
                seen[name].append(self.headers.get("xi-api-key") or self.headers.get("x-goog-api-key"))
                self.send_response(307 if to else 200)
                self.send_header("location", self.path + "?again" if "same" in self.path and "again" not in self.path else to + self.path)
                self.send_header("content-length", "0")
                self.end_headers()

            def log_message(self, *_args):
                pass

        servers.append(server := ThreadingHTTPServer((host, 0), Handler))
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        return f"http://{host}:{server.server_port}"

    yield serve("127.0.0.1", "here", serve("127.0.0.2", "there")), seen
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("ask", ["elevenlabs_hears", "gemini_hears", "gemini_speaks", "gemini_streams"])
def test_a_voice_key_stays_on_its_host(seen, ask, tmp_path, monkeypatch):
    """MUTATION: take a fork seam out of any one of the four and its case is red."""
    from speech.synthesis import providers, streaming
    from speech.transcription import cloud

    address, asked = seen
    for name in ("ELEVENLABS_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, "a-made-up-key")
    section = {"base_url": f"{address}/same"}
    monkeypatch.setattr("speech.transcription.transcriber._load_stt_config", lambda: {"elevenlabs": section, "gemini": section})
    with wave.open(str(sound := tmp_path / "a.wav"), "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", ""))
        file.writeframes(b"\1\0" * 160)
    said = {"elevenlabs_hears": lambda: cloud._transcribe_elevenlabs(str(sound), "m")["error"],
            "gemini_hears": lambda: cloud._transcribe_gemini(str(sound), "m")["error"],
            "gemini_speaks": lambda: providers._generate_gemini_tts("hi", str(tmp_path / "b.wav"), {"gemini": section}),
            "gemini_streams": lambda: list(streaming.GeminiStreamer({}, section).stream("hi"))}[ask]
    try:
        words = said()
    except Exception as refused:
        words = str(refused)
    assert asked["there"] == []
    assert asked["here"] == ["a-made-up-key"] * 2, "sent on within one host is followed"
    assert "sends its requests on to another" in words

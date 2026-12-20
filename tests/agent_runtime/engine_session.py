"""One session on the in-process engine (``conversations.in_process_peer``), driven over the gateway's own methods.

The engine every chat with an agent runs on since RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT.
What its tests pin (profile isolation, a worker's close) is the gateway's, so they drive the gateway directly, as
its clients do: ``session.create``, ``prompt.submit`` and the ``message.complete`` event.
"""
from __future__ import annotations

import threading
from pathlib import Path

from agent_runtime.chats import start_in_process_worker

from tests._downstream.load_wait import wait_for

SOURCE = "eternia_intelligence"


def _model_target(home: Path) -> dict:
    from agent_runtime.providers.configuration import configuration_at

    model = configuration_at(home).get("model")
    if not isinstance(model, dict):
        return {}
    return {key: value for key, value in (("model", model.get("default") or model.get("name")),
                                          ("provider", model.get("provider"))) if isinstance(value, str) and value}


class EngineSession:
    def __init__(self, home: Path, *, cwd: str | None = None, auth_home=None):
        self.frames: list[dict] = []
        self.lost = threading.Event()
        self.peer = start_in_process_worker(Path(home), receive=self.frames.append, lost=self.lost.set,
                                            auth_home=auth_home)
        try:
            opened = self.peer.call("session.create", {"cwd": cwd, "source": SOURCE, **_model_target(home)})
            self.sid = opened["session_id"]
        except Exception:
            self.peer.close()
            raise

    def submit(self, text: str) -> int:
        """Start a turn; returns the frame index its ``message.complete`` is read after."""
        start = len(self.frames)
        reply = self.peer.call("prompt.submit", {"session_id": self.sid, "text": text})
        assert reply.get("status") == "streaming", reply
        return start

    def completion(self, after: int) -> dict | None:
        """The first ``message.complete`` payload the engine emitted after frame ``after``, if it has."""
        for frame in list(self.frames)[after:]:
            params = frame.get("params") or {}
            if frame.get("method") == "event" and params.get("type") == "message.complete":
                return params.get("payload") or {}
        return None

    def close(self) -> None:
        self.peer.close()


def until(read, accept, *, timeout: float = 60):
    last: list = [None]

    def reached():
        last[0] = read()
        return accept(last[0])

    try:
        wait_for(reached, timeout, interval=.05)
    except AssertionError as timed_out:
        raise AssertionError(f"condition not reached: {last[0]!r}"[:2000]) from timed_out
    return last[0]

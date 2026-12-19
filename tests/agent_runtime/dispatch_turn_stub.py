"""A stand-in for the mission-chat door, for the native dispatch lane's tests.

A dispatched turn runs natively (``agent_runtime/running_work/dispatch/agent_chat_dispatch/native.py``): the supervisor runs
``agent_runtime.chat_turn.engine.mission_chat_door.run_mission_chat_turn`` on a thread of the serve. :class:`StubTurn`
stands in for the turn handler the door runs (:func:`bind_stub_turn`): it records the arguments it was called with,
hands a payload to ``args.payload_sink`` as the real handler does, and, when ``block`` is set, registers
in ``live_turns`` under the request id (the key ``native.interrupt_dispatch_turn`` falls back to) and
waits there until its agent is interrupted — or ``release`` is set — so a test can drive Stop and the
budget through the real interrupt seam.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

from agent_runtime.chat_turn import live_turns
from agent_runtime.chat_turn import mission_chat_door, with_turn_request
from agent_runtime.vocabulary import safe_assignment_token

STOPPED_PAYLOAD = {"ok": True, "stopped": True, "execution_state": "stopped", "reply": "", "session_id": "s-dev"}


class StubTurn:
    def __init__(
        self,
        payload: dict[str, Any] | None = None,
        *,
        exit_code: int = 0,
        block: bool = False,
        ignore_interrupt: bool = False,
        raises: BaseException | None = None,
        payload_on_release: dict[str, Any] | None = None,
        register_after: float = 0.0,
    ) -> None:
        self.payload = payload
        self.exit_code = exit_code
        self.block = block
        self.ignore_interrupt = ignore_interrupt
        self.raises = raises
        self.payload_on_release = payload_on_release
        #: Seconds the turn takes before it registers in ``live_turns`` (a Stop sent sooner finds nothing).
        self.register_after = register_after
        self.calls: list[Any] = []
        self.observed: list[dict[str, Any]] = []
        self.started = threading.Event()
        self.release = threading.Event()
        self.interrupted = threading.Event()
        self.finished = threading.Event()

    def _interrupt(self) -> None:
        self.interrupted.set()
        if not self.ignore_interrupt:
            self.release.set()

    def __call__(self, args: Any) -> int:
        self.calls.append(args)
        from agent_runtime.install_roots import get_hermes_head_home
        from hermes_constants import get_hermes_home

        self.observed.append({"home": str(get_hermes_home()), "head": str(get_hermes_head_home()),
                              "thread": threading.current_thread().name})
        try:
            if self.raises is not None:
                raise self.raises
            if self.block:
                if self.register_after:
                    import time

                    time.sleep(self.register_after)
                key = safe_assignment_token(str(args.client_message_id or ""))
                agent = SimpleNamespace(interrupt=self._interrupt)
                with live_turns.live_turn(turn_id=key, session_id="s-dev", persona_instance_id="personainst_dev",
                                          agent=agent):
                    self.started.set()
                    self.release.wait(30)
                payload = STOPPED_PAYLOAD if self.interrupted.is_set() and not self.ignore_interrupt else (
                    self.payload_on_release if self.payload_on_release is not None else self.payload)
            else:
                self.started.set()
                payload = self.payload
            if payload is not None:
                args.payload_sink(dict(payload))
            return self.exit_code
        finally:
            self.finished.set()


def bind_stub_turn(monkeypatch, stub: StubTurn) -> StubTurn:
    """Stub the turn the door runs with ``stub``, for one test: in place of the handler and its head
    scope, so the stub sees the home the dispatch bound."""

    monkeypatch.setattr(mission_chat_door, "_turn", lambda args, request: stub(with_turn_request(args, request)))
    return stub


def a_lane_that_takes_the_answer_back(monkeypatch, sender_root: str, sender: tuple[str, str]):
    """A send's admission holds for one test, and its dispatched turn runs to its end in the call.

    Every agent request is a dispatch (owner 2026-12-04: no wait), so a send needs what its answer
    lands on: a declared delivery channel and a sender root the drain resolves (to *sender*). The
    supervisor is run in the call (``_run_dispatch``), so a test reads what the target's turn was
    given as soon as the send returns. A generator: ``yield from`` it in a fixture.
    """

    from agent_runtime.running_work import dispatch_delivery
    from agent_runtime.running_work import declare_async_delivery_channel
    from gateway.session_context import _SESSION_ASYNC_DELIVERY
    from tests._downstream.split_package_source import patch_where_bound
    from agent_runtime.running_work import agent_chat_dispatch

    token = _SESSION_ASYNC_DELIVERY.set(_SESSION_ASYNC_DELIVERY.get())
    declare_async_delivery_channel()
    patch_where_bound(monkeypatch, dispatch_delivery, "sender_persona",
                      lambda root: sender if root == sender_root else None)
    monkeypatch.setattr(
        agent_chat_dispatch, "dispatch_detached_turn",
        lambda *, dispatch_id, spec, max_concurrent: agent_chat_dispatch._run_dispatch(dispatch_id, spec),
    )
    yield
    _SESSION_ASYNC_DELIVERY.reset(token)

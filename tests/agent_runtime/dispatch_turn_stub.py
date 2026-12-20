"""A stand-in for the mission-chat door, for the agent-request tests, and the real queued-send run of a request.

A request to another agent is an ordinary entry on the target's chat root in the chat-root send queue
(``agent_chat_dispatch.local.queue_request``): the queued-send runner runs it through
``agent_runtime.chat_turn.engine.mission_chat_door.run_mission_chat_turn`` and, when it settles, the serve's
``on_settle`` (``serve_process.queued_turns.queued_turn_runner_policy``) queues the reply on the sender's root.
:class:`StubTurn` stands in for the turn handler the door runs (:func:`bind_stub_turn`): it records the
arguments it was called with, hands a payload to ``args.payload_sink`` as the real handler does, and, when
``block`` is set, registers in ``live_turns`` under the request id (the key ``local.interrupt_dispatch_turn``
falls back to) and waits there until its agent is interrupted, or ``release`` is set, so a test can drive
Stop through the real interrupt seam. :func:`request_policy` and :func:`run_queue` run the queue's entries
through the REAL runner (``QueuedSendRunner.dispatch_once`` -> ``_run_entry``) with the serve's own settle hook.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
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
    ) -> None:
        self.payload = payload
        self.exit_code = exit_code
        self.block = block
        self.ignore_interrupt = ignore_interrupt
        self.raises = raises
        self.payload_on_release = payload_on_release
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


def request_policy(*, idle: Callable[[str], bool] | None = None) -> Any:
    """The serve's own runner policy (``queued_turn_runner_policy``: ``on_settle`` answers a request with its
    reply), minus the control-channel stream; ``idle(root)`` says which roots are free (default: all)."""

    from agent_runtime.chat_turn import RunnerPolicy
    from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy

    served = queued_turn_runner_policy(SimpleNamespace(work_executor=None))
    return RunnerPolicy(root_is_idle=idle or (lambda root: True), on_settle=served.on_settle)


def run_queue(policy: Any = None, *, passes: int = 1) -> None:
    """Run *passes* passes of the REAL queued-send runner over the queue, waiting each pass's workers out."""

    from tests._downstream._seams import run_queued_sends_once

    policy = policy or request_policy()
    for _ in range(passes):
        run_queued_sends_once(policy)


def run_queue_in_background(policy: Any = None) -> threading.Thread:
    """:func:`run_queue` on a thread, for a turn that blocks (``StubTurn(block=True)``) until the test releases it."""

    worker = threading.Thread(target=run_queue, args=(policy,), daemon=True)
    worker.start()
    return worker


def the_sender_is(monkeypatch, sender_root: str, owner: tuple[str, str]) -> None:
    """The agent that owns *sender_root* (what the reply's address resolves to); every other root has none."""

    from agent_runtime.running_work.dispatch import delivery_turn

    monkeypatch.setattr(delivery_turn, "sender_persona", lambda root: owner if root == sender_root else None)


def requests_in_flight() -> list[Any]:
    """The requests waiting or running, off the queue (the queue is the whole truth)."""

    from agent_runtime.running_work.dispatch.agent_chat_dispatch import in_flight_requests

    return in_flight_requests()


def replies_on(sender_root: str) -> list[Any]:
    """The reply entries queued on *sender_root* (``dispatch-delivery-<id>``), oldest first."""

    from agent_runtime.chat_turn.engine import chat_root_send_queue as send_queue

    return [entry for entry in send_queue.entries(sender_root)
            if entry.client_message_id.startswith("dispatch-delivery-")]

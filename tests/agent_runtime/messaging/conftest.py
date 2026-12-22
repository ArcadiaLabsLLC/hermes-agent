"""The messaging tests write gateway runtime status without the upstream writer's thread.

``gateway/status.py`` keeps one module-level ``_RuntimeStatusWriter`` whose first ``submit`` starts the daemon
thread ``gateway-runtime-status-writer``; its loop has no stop, so any test here whose path writes runtime status
(the Telegram adapter's connect, the stand-in live check) left that thread for the test seal to report
(RT-TELEGRAM-STAND-IN-TESTS-LEAVE-THE-GATEWAY-STATUS-THREAD-RUNNING, review w1118a.51 D12). The fork route: a
writer that persists at once, through the module's own ``_merge_over_on_disk`` and ``_write_json_file``, so the
status file is written as upstream writes it and no thread starts. No edit to ``gateway/status.py``.
"""

from __future__ import annotations

import copy
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from gateway import status
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401


class SyncStatusWriter:
    """``_RuntimeStatusWriter``'s surface (``submit`` / ``wait`` / ``flush`` / ``settled``), written in the
    caller's thread. Callers already serialise on ``status._runtime_status_state_lock``."""

    def __init__(self) -> None:
        self._submitted = 0
        self._successful = 0
        self._last_error: BaseException | None = None

    def submit(self, path: Path, payload: dict[str, Any]) -> int:
        self._submitted += 1
        try:
            status._write_json_file(path, status._merge_over_on_disk(path, copy.deepcopy(payload)))
        except Exception as exc:  # the upstream writer records it and the next write retries
            self._last_error = exc
        else:
            self._successful, self._last_error = self._submitted, None
        return self._submitted

    def settled(self, generation: int) -> bool | None:
        if self._successful >= generation:
            return True
        return False if generation <= self._submitted else None

    def wait(self, generation: int, timeout: float | None = None) -> bool:
        state = self.settled(generation)
        if not state and timeout is None and self._last_error is not None:
            raise self._last_error
        return bool(state)

    def flush(self, timeout: float = 2.0) -> bool:
        return self._submitted == 0 or self.wait(self._submitted, timeout=timeout)


@pytest.fixture(autouse=True)
def sync_runtime_status_writer(monkeypatch: pytest.MonkeyPatch) -> SyncStatusWriter:
    """Every messaging test writes runtime status through :class:`SyncStatusWriter`. KILLING MUTATION: drop this
    fixture and ``test_live_telegram_check_on_the_stand_in.py`` leaves ``gateway-runtime-status-writer`` running
    (the seal's ``leftover`` line, and ``test_status_writes_leave_no_writer_thread``, red)."""

    writer = SyncStatusWriter()
    monkeypatch.setattr(status, "_runtime_status_writer", writer)
    return writer


@pytest.fixture
def desk(recorded_owner):  # noqa: F811
    """Alice and Bob on a recorded session owner and one allowed Telegram person, 42. ``bridge(transport)`` is a serve's
    bridge; ``sent()`` walks its messages and answers what the owner was sent, ``reply(text)`` has the owner answer the
    oldest one."""
    from agent_runtime.messaging import (Binding, BindingStore, MessagingBridge, Operator, OperatorStore, OwnerTurns,
                                         Platform)
    from agent_runtime.work import PersonaTurnExecutor
    from tests.agent_runtime.chat_seed import agent_with_profile

    at = ("rpc:stdio_owner", "2026-10-19T00:00:00+00:00")
    alice, bob = (agent_with_profile(name)[1].id for name in ("alice", "bob"))
    OperatorStore().allow(Operator(Platform.TELEGRAM, "42", "Max", *at))
    made = SimpleNamespace(owner=recorded_owner, alice=alice, bob=bob, turns=None)

    def bridge(transport):
        made.turns = OwnerTurns(transport, PersonaTurnExecutor(), recorded_owner, platform=Platform.TELEGRAM,
                                scope=nullcontext)
        made.turns.start = lambda: None  # no thread: ``sent`` walks
        return MessagingBridge(transport, made.turns)

    def sent():
        made.turns.step()
        return recorded_owner.sent

    def reply(text):
        [chat] = {each["session_id"] for each in sent()}
        recorded_owner.take(chat, sent()[0]["home"])
        recorded_owner.end(chat, reply=text)
        made.turns.step()

    made.bridge, made.sent, made.reply = bridge, sent, reply
    made.bind = lambda chat, thread=None: BindingStore().set(Binding(Platform.TELEGRAM, chat, thread, alice, *at))
    return made

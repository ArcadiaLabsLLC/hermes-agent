"""A person's Allow, Deny or Stop, through a real serve whose shared workers are all stuck, and while an earlier Stop
still waits on the chat process."""

from __future__ import annotations

import io
import json
import threading

import pytest

from agent_runtime.serve_process import serve_loop

CONVERSATION = "runtime.operator.conversation."
WORKERS = 4
ANSWER_WITHIN = 5
pytestmark = pytest.mark.timeout(30)


class _Out(io.StringIO):
    """What the serve wrote, and an event per answered request id."""

    def __init__(self, *ids: str) -> None:
        super().__init__()
        self.answered = {rid: threading.Event() for rid in ids}

    def write(self, text: str) -> int:
        size = super().write(text)
        for line in text.splitlines():
            if line.strip() and (told := self.answered.get(json.loads(line).get("id"))):
                told.set()
        return size


def test_an_answer_and_a_stop_wait_for_nobodys_work(monkeypatch):
    from agent_runtime import running_work

    held, stopping, parked = threading.Event(), threading.Event(), threading.Semaphore(0)

    def slow_stop(work_id, **_kwargs):  # the chat process is slow to answer
        stopping.set()
        held.wait(20)
        return {"status": "cancelled", "work_id": work_id}

    def dispatch(_argv):
        parked.release()
        held.wait(20)
        return 0

    monkeypatch.setattr(running_work, "stop_running", slow_stop)
    # Each refused by its own rule: that answer is enough, it came from the request's own code.
    presses = {
        "answer": (CONVERSATION + "approval.respond", {"approval_id": "", "choice": "deny"}),
        "waiting": (CONVERSATION + "approvals", {"scope": "install"}),
        "follow": (CONVERSATION + "approvals.subscribe", {}),
        "move": ("runtime.work.background.promote", {}),
        "running": ("runtime.work.running.list", {}),
    }
    out, late = _Out("stop", *presses), []

    def call(rid, method, params):
        return json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n"

    def requests():
        try:
            for number in range(WORKERS):
                yield json.dumps({"id": f"r{number}", "argv": ["harness", "status", "--json"]}) + "\n"
            for _ in range(WORKERS):
                assert parked.acquire(timeout=10)
            yield call("stop", "runtime.work.cancel", {"work_id": "chat_turn:one"})
            if not stopping.wait(ANSWER_WITHIN):
                late.append("stop")
            for rid, (method, params) in presses.items():
                yield call(rid, method, params)
            # MUTATION: answer either by ``defer_or_inline`` and it is named here; run Stop inline and all are.
            late.extend(rid for rid in presses if not out.answered[rid].wait(ANSWER_WITHIN if not late else 0.2))
            assert not out.answered["stop"].is_set()
        finally:
            held.set()
        assert out.answered["stop"].wait(ANSWER_WITHIN)
        yield json.dumps({"op": "shutdown"}) + "\n"

    assert serve_loop(requests(), out, pool_size=WORKERS, dispatch=dispatch) == 0
    assert late == [], f"waited behind somebody else's work: {late}"

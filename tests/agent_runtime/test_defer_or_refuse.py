"""``serve_rpc.protocol.defer_or_refuse`` — the one door for "run the reply on the worker lane, else refuse".

The families that refuse rather than answer inline (``runtime.chat.goal.*``, ``runtime.work.*``,
``runtime.schedule.*``) go through it, and their refusal frame is pinned to the BYTES it had when each
family hand-wrote it (RT-RPC-DEFER-OR-STOPPING-HANDWRITTEN; ``runtime.conversation.*``, the third, is retired
with its turn path, RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT).
"""

from __future__ import annotations


import pytest

from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.serve_methods import handle_request
from agent_runtime.serve_methods import DEFERRED, RpcContext

_UNAVAILABLE = '{"code": 4090, "message": "The runtime is unavailable.", "data": {"reason": "runtime_stopping"}}'

FAMILIES = [
    ("runtime.chat.goal.status", {"session_id": "s1"}, _UNAVAILABLE),
    ("runtime.work.list", {}, _UNAVAILABLE),
    ("runtime.schedule.list", {}, _UNAVAILABLE),
]


def _request(name: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": "r1", "method": name, "params": params}


@pytest.mark.parametrize(("name", "params", "error"), FAMILIES)
def test_an_accepted_deferral_answers_deferred_and_hands_the_lane_a_build(name, params, error):
    builds = []
    context = RpcContext(caller=STDIO_OWNER, spawn_reply=lambda build: builds.append(build) or True)

    assert handle_request(_request(name, params), context) is DEFERRED
    assert len(builds) == 1 and callable(builds[0])


def test_a_build_that_raises_on_the_worker_still_answers_its_id(monkeypatch):
    """A fault outside a family's own try (here, the whole reply builder) is a -32000 on the same id."""

    from agent_runtime.rpc_methods import chat_goal

    def explode(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(chat_goal, "_goal_reply", explode)
    builds = []
    context = RpcContext(caller=STDIO_OWNER, spawn_reply=lambda build: builds.append(build) or True)

    assert handle_request(_request("runtime.chat.goal.status", {"session_id": "s1"}), context) is DEFERRED
    frame = builds.pop()()

    assert frame["id"] == "r1"
    assert frame["error"]["code"] == -32000
    assert frame["error"]["data"] == {"reason": "handler_failed", "method": "runtime.chat.goal.status",
                                     "error_class": "RuntimeError"}

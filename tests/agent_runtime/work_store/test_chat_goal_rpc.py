"""``runtime.chat.goal.*`` over upstream's ``GoalManager`` (B3).

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §5, §6.
The RPC tests drive the registered handlers with the REAL ``GoalManager`` on this test's isolated home
(SessionDB ``state_meta``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.serve_methods import _METHODS, _METHOD_TIERS

from tests.agent_runtime._serve_rpc_manifest import expected_manifest
from agent_runtime.serve_methods.serve_rpc import method_tier

SESSION = "persona_chat_root_rpc"
VERBS = ("set", "status", "pause", "resume", "clear")


@pytest.fixture(autouse=True)
def _saved_chat(monkeypatch):
    """The chat the verbs name is saved: a goal on a chat no store holds is refused."""
    from hermes_constants import get_hermes_home

    from tests._downstream.state_db_scope import seed_chat_message

    monkeypatch.setenv("HERMES_HEAD_HOME", str(get_hermes_home()))
    seed_chat_message(SESSION, "hello")


def _call(verb, **params):
    replies: list = []
    context = SimpleNamespace(spawn_reply=lambda reply: replies.append(reply()) or True, caller=None)
    assert _METHODS[f"runtime.chat.goal.{verb}"](7, params, context) == {"deferred": True}
    [reply] = replies
    return reply


def test_the_five_verbs_are_console_methods_in_the_manifest():
    manifest = expected_manifest()
    for verb in VERBS:
        name = f"runtime.chat.goal.{verb}"
        assert _METHOD_TIERS[name] == "console" and name in manifest["methods"]
        assert method_tier(name) == "console"


def test_set_status_pause_resume_clear_round_trip_through_goal_manager():
    reply = _call("set", session_id=SESSION, goal="Ship the widget", max_turns=5,
                  contract={"outcome": "widget ships"}, gates=["python -c 0"])
    goal = reply["result"]["goal"]
    assert goal["status"] == "active" and goal["goal"] == "Ship the widget" and goal["max_turns"] == 5
    assert goal["contract"]["outcome"] == "widget ships"
    assert [g["command"] for g in goal["gates"]] == ["python -c 0"]
    assert _call("status", session_id=SESSION)["result"]["goal"]["status"] == "active"
    paused = _call("pause", session_id=SESSION, reason="lunch")["result"]["goal"]
    assert paused["status"] == "paused" and paused["paused_reason"] == "lunch"
    assert _call("resume", session_id=SESSION)["result"]["goal"]["status"] == "active"
    assert _call("clear", session_id=SESSION)["result"]["goal"]["status"] == "cleared"


@pytest.mark.parametrize(("verb", "params", "code", "reason"), [
    ("status", {}, -32602, "invalid_request"),
    ("set", {"session_id": SESSION, "goal": ""}, -32602, "invalid_request"),
    ("set", {"session_id": SESSION, "goal": "x", "gates": "not a list"}, -32602, "invalid_request"),
    ("pause", {"session_id": SESSION}, 4001, "no_goal"),
    ("set", {"session_id": "persona_chat_root_none", "goal": "x"}, 4001, "session_not_found"),
])
def test_refusals_are_typed(verb, params, code, reason):
    reply = _call(verb, **params)
    assert reply["error"]["code"] == code and reply["error"]["data"]["reason"] == reason

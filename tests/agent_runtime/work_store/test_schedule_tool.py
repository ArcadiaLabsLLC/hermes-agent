"""``runtime.schedule.arm | disarm | list`` and the ``schedule_manage`` tool (dispatcher plan §2.3, §4, B4).

Both drive ``work_schedules.schedule_ops`` over this test's isolated ``store/schedules/``; the machine id is
the test home's own gateway install id.

Killing mutation: register ``schedule_manage`` into ``harness_core``'s ``agent_chat`` toolset instead of
the opt-in ``schedule`` toolset → ``test_the_tool_is_opt_in_never_harness_core`` red.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.serve_methods import _METHODS, _METHOD_TIERS, refused_frame
from agent_runtime.vocabulary import LOCAL_CONSOLE, PersonaInstance, Refusal
from agent_runtime.work_schedules import schedule_store, schedule_tool
from agent_runtime.work_schedules import handle_schedule_manage

from tests.agent_runtime._serve_rpc_manifest import expected_manifest
from tests.agent_runtime.job_chats import every_job_has_a_chat

PLUGIN = Path(__file__).resolve().parents[3] / "plugins" / "eternia-harness" / "__init__.py"
VERBS = ("arm", "disarm", "list", "pause", "resume", "move")
PROMPT_ACTION = {"type": "persona_prompt", "persona_instance_id": "inst-1", "prompt": "Say what is READY."}


@pytest.fixture(autouse=True)
def turn_of(monkeypatch):
    """The agent whose turn calls the tool; ``turn_of(other)`` changes it."""

    def of(agent):
        monkeypatch.setattr(schedule_tool, "_calling_agent", lambda: agent)
    of("inst-1")
    # No chat of these tests is saved: whose schedules a chat may know of is test_a_story_stays_a_story's.
    monkeypatch.setattr(schedule_tool, "_told_schedules", lambda records, _chat: {record.key: True for record in records})
    every_job_has_a_chat(monkeypatch)
    return of


def _tool(action, **args):
    return json.loads(handle_schedule_manage({"action": action, **args}))


def _frame(build):
    try:
        return build()
    except Refusal as refusal:
        return refused_frame(7, "runtime.schedule", refusal)


def _call(verb, **params):
    replies: list = []
    context = SimpleNamespace(spawn_reply=lambda reply: replies.append(_frame(reply)) or True, caller=LOCAL_CONSOLE)
    assert _METHODS[f"runtime.schedule.{verb}"](7, params, context) == {"deferred": True}
    [reply] = replies
    return reply


def test_the_verbs_are_console_methods_in_the_manifest():
    manifest = expected_manifest()
    for verb in VERBS:
        name = f"runtime.schedule.{verb}"
        assert _METHOD_TIERS[name] == "console" and name in manifest["methods"]


def test_arm_list_disarm_round_trip():
    reply = _call("arm", key="morning", trigger={"kind": "every", "minutes": 30}, action=PROMPT_ACTION)
    schedule = reply["result"]["schedule"]
    assert schedule["key"] == "morning" and schedule["action"] == PROMPT_ACTION
    assert schedule["trigger"]["kind"] == "every" and schedule["next_fire"] and schedule["armed_by"] == "operator"
    assert [s["key"] for s in _call("list")["result"]["schedules"]] == ["morning"]
    assert _call("disarm", key="morning")["result"] == {"key": "morning", "disarmed": True}
    assert _call("list")["result"]["schedules"] == []


def test_refusals_carry_their_reason():
    bad = _call("arm", key="x", trigger={"kind": "every", "minutes": 0}, action=PROMPT_ACTION)
    assert bad["error"]["code"] == -32602 and bad["error"]["data"]["reason"] == "schedule_invalid"
    assert _call("arm", key="", trigger={}, action={})["error"]["data"]["reason"] == "invalid_request"


def test_the_tool_arms_only_a_persona_prompt():
    out = json.loads(handle_schedule_manage({"action": "arm", "key": "t1", "persona_instance_id": "inst-1",
                                             "prompt": "ping", "trigger": {"kind": "at",
                                                                           "at": "2026-10-19T08:00:00+00:00"}},
                                            task_id="sess-1"))
    assert out["schedule"]["action"]["type"] == "persona_prompt"
    assert out["schedule"]["armed_by"] == "tool:schedule_manage:inst-1"
    assert [r.key for r in schedule_store.load_all()] == ["t1"]
    refused = json.loads(handle_schedule_manage({"action": "arm", "key": "t2", "trigger": {"kind": "every",
                                                                                         "minutes": 5}}))
    assert refused["error"] == "schedule_invalid"
    assert json.loads(handle_schedule_manage({"action": "list"}))["schedules"][0]["key"] == "t1"


# ── RT-SCHEDULE-RUN-TASK-REPEATS: a schedule runs a board task; an agent can arm one too ──

TASK_ACTION = {"type": "run_task", "workspace_id": "ws-1", "slot": "repo", "task_id": "RT-N", "note": "queue.md",
               "persona_instance_id": "inst-1", "goal_mode": "until_done"}
EVERY_HOUR = {"kind": "every", "minutes": 60}


def test_arm_echoes_a_run_task_action_and_list_says_it_serves_one():
    """Killing mutation: drop ``run_task`` from ``schedule_store._ACTION_FROM_WIRE`` → the arm refuses, red."""

    schedule = _call("arm", key="nightly", trigger=EVERY_HOUR, action=TASK_ACTION)["result"]["schedule"]
    assert schedule["action"] == TASK_ACTION
    listed = _call("list")["result"]
    assert "run_task" in listed["supports"] and "replace" in listed["supports"]
    assert listed["schedules"][0]["action"] == TASK_ACTION
    short = _call("arm", key="bad", trigger=EVERY_HOUR, action={**TASK_ACTION, "task_id": ""})
    assert short["error"]["data"]["reason"] == "schedule_invalid"
    blank = _call("arm", key="blank", trigger=EVERY_HOUR, action={**TASK_ACTION, "note": "  "})
    assert blank["error"]["data"]["reason"] == "schedule_invalid"
    odd = _call("arm", key="odd", trigger=EVERY_HOUR, action={**TASK_ACTION, "goal_mode": "forever"})
    assert odd["error"]["data"]["reason"] == "schedule_invalid"


def test_arm_with_replace_overwrites_and_without_it_joins():
    _call("arm", key="k", trigger=EVERY_HOUR, action=TASK_ACTION)
    joined = _call("arm", key="k", trigger={"kind": "every", "minutes": 5}, action=PROMPT_ACTION)
    assert joined["result"]["schedule"]["action"] == TASK_ACTION
    edited = _call("arm", key="k", trigger={"kind": "every", "minutes": 5}, action=PROMPT_ACTION, replace=True)
    assert edited["result"]["schedule"]["action"] == PROMPT_ACTION
    assert edited["result"]["schedule"]["trigger"]["minutes"] == 5
    assert [s["action"] for s in _call("list")["result"]["schedules"]] == [PROMPT_ACTION]


def test_the_tool_arms_a_run_task_as_the_same_record_the_rpc_stores():
    """The owner's "agents should also be able to schedule it for you": one record, whoever armed it.
    Killing mutation: ``_arm_action`` ignores ``run_task`` (arms the prompt) → the actions differ, red."""

    task = {key: value for key, value in TASK_ACTION.items() if key != "type"}
    by_rpc = _call("arm", key="by-rpc", chat_id="chat-2", trigger=EVERY_HOUR, action=TASK_ACTION)["result"]["schedule"]
    by_tool = json.loads(handle_schedule_manage({"action": "arm", "key": "by-tool", "trigger": EVERY_HOUR,
                                                 "run_task": task}, task_id="sess-1"))["schedule"]
    who = {"key", "armed_by", "armed_at", "next_fire", "chat_id"}
    assert {k: v for k, v in by_tool.items() if k not in who} == {k: v for k, v in by_rpc.items() if k not in who}
    assert by_tool["action"] == TASK_ACTION and by_tool["armed_by"] == "tool:schedule_manage:inst-1"
    again = json.loads(handle_schedule_manage({"action": "arm", "key": "by-tool", "trigger": EVERY_HOUR,
                                               "persona_instance_id": "inst-1", "prompt": "ping", "replace": True}))
    assert again["schedule"]["action"]["type"] == "persona_prompt"


# ── RT-SCHEDULE-PAUSE-END-AND-LAST-RESULT ──


def test_pause_and_resume_flip_enabled_and_an_unknown_key_is_not_found():
    """Killing mutation: ``_pause`` calls ``set_enabled(key, True)`` → the paused record reads enabled, red."""

    _call("arm", key="k", trigger=EVERY_HOUR, action=TASK_ACTION)
    paused = _call("pause", key="k")["result"]["schedule"]
    assert paused["key"] == "k" and paused["enabled"] is False
    assert _call("list")["result"]["schedules"][0]["enabled"] is False
    resumed = _call("resume", key="k")["result"]["schedule"]
    assert resumed["enabled"] is True and resumed["next_fire"]
    missing = _call("pause", key="nope")
    assert missing["error"]["code"] == 4001 and missing["error"]["data"]["reason"] == "schedule_not_found"
    assert _call("resume", key="")["error"]["data"]["reason"] == "invalid_request"


def test_arm_echoes_ends_and_skip_while_running_and_list_names_what_it_serves():
    ends = {"after_fires": 3, "until": "2026-12-01T00:00:00+00:00"}
    task = _call("arm", key="t", trigger=EVERY_HOUR, action=TASK_ACTION, ends=ends)["result"]["schedule"]
    assert task["ends"] == ends and task["fires"] == 0 and task["last_result"] is None
    assert task["skip_while_running"] is True, "on by default for a run_task"
    off = _call("arm", key="t2", chat_id="chat-2", trigger=EVERY_HOUR, action=TASK_ACTION, skip_while_running=False)
    assert off["result"]["schedule"]["skip_while_running"] is False
    prompt = _call("arm", key="p", trigger=EVERY_HOUR, action=PROMPT_ACTION)["result"]["schedule"]
    assert prompt["ends"] == {"after_fires": None, "until": None} and prompt["skip_while_running"] is False
    supports = _call("list")["result"]["supports"]
    assert {"pause", "ends", "skip_while_running", "last_result"} <= set(supports)
    for bad in ({"after_fires": 0}, {"after_fires": True}, {"after_fires": "3"}, {"until": "2026-12-01T00:00:00"},
                {"until": "soon"}, "never"):
        refused = _call("arm", key="bad", trigger=EVERY_HOUR, action=TASK_ACTION, ends=bad)
        assert refused["error"]["data"]["reason"] == "schedule_invalid", bad
    odd = _call("arm", key="bad", trigger=EVERY_HOUR, action=TASK_ACTION, skip_while_running="yes")
    assert odd["error"]["data"]["reason"] == "schedule_invalid"


def test_the_tool_pauses_resumes_and_arms_with_an_end():
    task = {key: value for key, value in TASK_ACTION.items() if key != "type"}
    armed = json.loads(handle_schedule_manage({"action": "arm", "key": "tool-k", "trigger": EVERY_HOUR,
                                               "run_task": task, "ends": {"after_fires": 2}}))["schedule"]
    assert armed["ends"] == {"after_fires": 2, "until": None}
    assert json.loads(handle_schedule_manage({"action": "pause", "key": "tool-k"}))["schedule"]["enabled"] is False
    assert json.loads(handle_schedule_manage({"action": "resume", "key": "tool-k"}))["schedule"]["enabled"] is True
    assert json.loads(handle_schedule_manage({"action": "pause", "key": "none"}))["error"] == "schedule_not_found"


def test_an_agent_changes_the_schedules_it_armed_and_lists_the_others(turn_of):
    """Beside its own: the person's, another agent copy's, and one of before, which names the chat it was armed in."""

    prompt = {"persona_instance_id": "inst-1", "prompt": "ping", "trigger": EVERY_HOUR, "where": "here"}
    _call("arm", key="person", trigger=EVERY_HOUR, action=PROMPT_ACTION)
    _call("arm", key="older", trigger=EVERY_HOUR, action=PROMPT_ACTION)
    schedule_store.save(schedule_store.load_one("older").evolve(armed_by="tool:schedule_manage:persona_chat_inst-1_0a"))
    for agent in ("inst-2", "inst-1"):
        turn_of(agent)
        assert _tool("arm", key=agent, **prompt)["schedule"]["armed_by"] == f"tool:schedule_manage:{agent}"
    before = _tool("list")["schedules"]
    assert [row["key"] for row in before] == ["inst-1", "inst-2", "older", "person"]

    for key in ("person", "inst-2", "older"):
        for action, args in (("pause", {}), ("resume", {}), ("disarm", {}), ("arm", {**prompt, "replace": True})):
            # A resume of one that runs changes nothing, and is no more the agent's to ask.
            assert _tool(action, key=key, **args)["error"] == "scope_denied", (key, action)
    turn_of(None)  # no agent's turn: nobody's schedule is its own
    assert {_tool(action, key=key, **prompt)["error"] for action in ("arm", "pause", "disarm")
            for key in ("new", "inst-1")} == {"scope_denied"}
    assert _tool("list")["schedules"] == before

    turn_of("inst-1")
    assert _tool("pause", key="inst-1")["schedule"]["enabled"] is False
    assert _tool("arm", key="inst-1", **{**prompt, "prompt": "pong"}, replace=True)["schedule"]["action"]["prompt"] == "pong"
    assert _tool("disarm", key="inst-1")["disarmed"] is True
    for key in ("person", "inst-2", "older"):  # the person changes every one
        assert _call("pause", key=key)["result"]["schedule"]["enabled"] is False
        assert _call("disarm", key=key)["result"]["disarmed"] is True


def test_the_tool_asks_before_a_second_job_goes_into_a_chat(monkeypatch):
    """Nothing is armed until the agent says where; another copy is one without a schedule, as ``agent_add_instance`` finds it."""
    from agent_runtime import agent_requests

    asked = []

    def adds(agent, workspace, count, *, requested_by_session, seated):
        asked.append((agent, workspace, count, requested_by_session, sorted(seated("install"))))
        return json.dumps(answers.pop(0))
    answers = [{"instances": [{"default_chat_session_id": "chat-2"}]}, {"error": "over your budget"}]
    monkeypatch.setattr(agent_requests, "agent_add_instance", adds)
    store = PersonaInstanceStore()
    for name, chat in (("inst-1", "chat-1"), ("inst-3", "chat-3")):
        store.write(PersonaInstance(id=name, persona_id="neko", role="agent", display_name=name, workspace_id="ws1",
                                    runtime_root="", default_chat_session_id=chat))
    prompt = {"persona_instance_id": "inst-1", "prompt": "ping", "trigger": EVERY_HOUR}
    assert _tool("arm", key="first", title="Morning", **prompt)["schedule"]["chat_id"] == "chat-1"
    question = _tool("arm", key="second", **prompt)
    assert question["needs_choice"] == ["here", "new_instance"] and "Nothing was armed" in question["warning"]
    assert question["schedules"] == [{"key": "first", "title": "Morning"}] and schedule_store.load_one("second") is None
    assert _tool("arm", key="second", where="here", **prompt)["schedule"]["chat_id"] == "chat-1"
    assert _tool("arm", key="second", **prompt, replace=True)["schedule"]["chat_id"] == "chat-1"  # its own edit
    assert _tool("arm", key="bad", where="new_instance", **{**prompt, "trigger": {"kind": "every"}})["error"] and asked == []
    assert _tool("arm", key="third", where="new_instance", **prompt)["schedule"]["chat_id"] == "chat-2"
    assert asked == [("inst-1", "ws1", 1, None, ["inst-1"])]
    assert "over your budget" in _tool("arm", key="fourth", where="new_instance", **prompt)["detail"]
    assert schedule_store.load_one("fourth") is None
    assert _tool("move", key="first", chat_id="chat-3")["error"] == "schedule_invalid"  # a chat it may not read


def _plugin_tools() -> dict[str, str]:
    """The plugin's real ``register`` against a recording context: tool name -> toolset."""

    spec = importlib.util.spec_from_file_location("_eternia_harness_schedule_under_test", PLUGIN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tools: dict[str, str] = {}

    class RecordingCtx:
        def register_tool(self, name, toolset, **_kwargs):
            tools[name] = toolset

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    module.register(RecordingCtx())
    return tools


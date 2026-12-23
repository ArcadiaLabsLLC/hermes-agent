"""A helper's background job keeps running after its turn, and the agent that asked is told so.

RT-FU-A-HELPERS-BACKGROUND-JOB-DIES-WHEN-ITS-TURN-ENDS (seen 2026-11-21 07:21Z: a helper's background ``git bisect``
died with the child Hermes its turn ran in, about two hours short). On the session owner the job belongs to the owner's
process: it outlives the turn, not the owner. The reply to a request names the jobs its turn left running.
"""

from __future__ import annotations

import json

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_messages_on_the_session_owner import MINE, OTHER, _send, _serve, two  # noqa: F401 (a fixture)
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401 (the fixture)
from tests.agent_runtime.test_how_a_request_ended import _Endings

pytestmark = pytest.mark.timeout(240)


def _job(command, **args):
    return {"tool": "terminal", "args": {"command": command, "background": True, **args}}


def test_the_asker_is_told_a_background_job_goes_on_and_what_ends_it(start_owner, two):  # noqa: F811
    """Mika's older job in the same chat, one that ended meanwhile and one of another chat are not this request's to tell."""
    from agent_runtime.agent_requests.ending import still_running
    from agent_runtime.agent_requests.on_owner import _admitted_words
    from agent_runtime.running_work import build_running_work

    def jobs():
        return {row["command"]: row["work_id"].partition(":")[2] for row in build_running_work()["rows"]
                if row["kind"] == "terminal" and row["status"] == "running" and not row.get("finished_at")}

    owner = start_owner()
    script, chat, tell, _homes = two
    script = _Endings(script.model, {})
    hers, asker, stranger = chat("mika", MINE), chat("neko", MINE), chat("neko", OTHER)
    for at, (root, command) in enumerate(((hers, "sleep 901"), (chat("mika", OTHER), "sleep 900"))):
        script.turns[f"serve page {at}"] = [_job(command), {"text": "Serving."}]
        tell("mika", root, f"serve page {at}", f"page-{at}")
        wait_for(lambda: command in jobs(), 60, interval=0.3)

    # A command that only prints what a started job looks like starts none, and neither does a look at the list.
    shown = json.dumps({"session_id": jobs()["sleep 901"], "pid": 1, "notify_on_complete": True})
    script.turns["bisect the red test"] = [
        _job("sleep 902"), _job("sleep 903", notify=False), _job("true"),
        {"tool": "terminal", "args": {"command": f"echo '{shown}'"}},
        {"tool": "process_manage", "args": {"action": "list"}}, {"sleep": 3, "text": "Started them."}]
    script.on("ask Mika", **_send(message="bisect the red test", session_id=hers))
    tell("neko", asker, "ask Mika")
    [told] = _serve(lambda: script.heard("BACKGROUND DISPATCH COMPLETE"), script, 90)
    told = told["messages"][-1]["content"]
    assert "Status: completed" in told and "Started them." in told
    assert "Still running after their turn ended (2):" in told, told
    assert "sleep 902" in told and "sleep 903" in told and "sleep 90" not in told.replace("sleep 902", "").replace("sleep 903", "")
    assert ": true" not in told
    assert "Mika gets its result as a new message in their own thread" in told
    [silent] = [line for line in told.splitlines() if "sleep 903" in line]
    assert "nobody is told when it ends" in silent and told.count("nobody is told when it ends") == 1

    # MUTATION: go by the id alone and a job of her other account's chat is named to whoever holds its id.
    other = {jobs()["sleep 900"]: True, jobs()["sleep 902"]: True}
    assert [job["command"] for job in still_running(other, {hers}, build_running_work)] == ["sleep 902"]

    script.turns["just run it"] = [_job("true"), {"sleep": 3, "text": "Ran it."}]
    script.on("ask Mika again", **_send(message="just run it", session_id=hers))
    tell("neko", asker, "ask Mika again", "again")
    [over] = _serve(lambda: [body["messages"][-1]["content"] for body in script.heard("Ran it.")], script, 90)
    assert "Status: completed" in over and "Still running" not in over

    # What it says of a stop is so: an owner that ends takes its jobs with it.
    assert "If Hermes stops or restarts first, it is stopped too" in told
    owner.terminate()
    owner.wait()
    assert jobs() == {}

    # MUTATION: pass jobs on without a reply and an account that may not read Mika's chat reads her commands.
    left = {"state": "completed", "reply": "", "target_session_id": hers, "background_jobs": [{"command": "sleep 902"}]}
    assert _admitted_words({"sender_root": asker}, left) == left
    assert "background_jobs" not in _admitted_words({"sender_root": stranger}, left)


def test_what_the_terminal_says_makes_a_command_a_background_one():
    """The shapes ``tools.terminal_tool`` and ``process_manage`` answer with."""
    from agent_runtime.turn_requests import started_in_background

    def turn(*calls, **more):
        rows = []
        for at, (tool, args, said) in enumerate(calls):
            rows += [{"role": "assistant", "content": "", "tool_calls": [
                          {"id": f"c{at}", "function": {"name": tool, "arguments": json.dumps(args)}}]},
                     {"role": "tool", "name": tool, "tool_call_id": f"c{at}", "content": json.dumps(said)}]
        return {"messages": rows, "_messages_are_turn_suffix": True, **more}

    def ran(args, sid="proc_1", **said):
        return "terminal", args, {"output": "", "session_id": sid, **said}

    asked = ran({"background": True})
    assert started_in_background(turn(asked)) == {"proc_1": False}
    assert started_in_background(turn(ran({"background": True}, notify_on_complete=True))) == {"proc_1": True}
    assert started_in_background(turn(ran({}, notify_on_complete=True))) == {}
    for handed in ({"promoted_from_foreground": "note"}, {"auto_backgrounded": "note"}, {"status": "yielded_to_background"}):
        assert started_in_background(turn(ran({}, notify_on_complete=True, **handed))) == {"proc_1": True}
    # Asked to wait for it, a silent one reports after all; an older one it only looked at is not this turn's.
    looked = ("process_manage", {"action": "poll"}, {"session_id": "proc_1", "notify_on_complete": True})
    assert started_in_background(turn(asked, looked)) == {"proc_1": True} and started_in_background(turn(looked)) == {}
    # MUTATION: read a compressed chat's earlier turns too and their old jobs are this turn's.
    older = turn(ran({"background": True}, "proc_0"))["messages"] + [{"role": "user", "content": "go"}]
    compressed = turn(asked, _messages_are_turn_suffix=False)
    assert started_in_background({**compressed, "messages": older + compressed["messages"]}) == {"proc_1": False}

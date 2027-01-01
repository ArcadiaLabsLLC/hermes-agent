"""Work an agent left running tells its chat once when it ends, on the session authority, with no window open on the
chat: a background command, a helper, a long tool call and an MCP server's job (real authority turns)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
import time
import types

import pytest

from tests._downstream.load_wait import async_wait_for, wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)


async def _asked_and_left(authority, chat, text):
    """One turn of ``chat``, and the window is closed."""
    rpc, _ = await authority.client()
    opened = await rpc("session.resume", session_id=chat)
    sent = await rpc("prompt.submit", session_id=chat, text=text, submission_id=text)
    while (await rpc("prompt.receipt", session_id=chat, admission_id=sent["admission_id"]))["status"] != "terminal":
        await asyncio.sleep(0.05)
    await rpc("session.detach", session_id=chat, subscription_id=opened["subscription_id"], end_reason="closed")


def _heard(model, words):
    return [body for body in model.requests if words in json.dumps(body["messages"][-1], ensure_ascii=False)]


def _told(model, words):
    wait_for(lambda: _heard(model, words), 40)


def _told_once(model, *words):
    """A turn began with each of ``words``, and none did twice."""
    for each in words:
        _told(model, each)
    time.sleep(3)  # the queue is read every 2 s: a second telling would be here
    assert {each: len(_heard(model, each)) for each in words} == dict.fromkeys(words, 1)


def _unanswered(authority, chat):
    """The status and the words of each message of ``chat`` whose turn is not over."""
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(authority.home) as db:
        return [(row.status, str(row.payload)) for row in db.admissions.list(session_id=chat)]


@pytest.mark.timeout(210)  # a real gateway start, twelve turns
def test_each_kind_of_background_work_tells_a_closed_chat_once(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.long_tool_calls import long_tool_calls, mcp_job_wake
    from tools.registry import registry

    authority, model, _persona = persona_turns
    chat = authority.turn("hello").session_id
    read, config = registry.get_entry("read_file"), str(authority.home / "config.yaml")

    def asks(text, tool, **args):
        model.script = [{"tool": tool, "args": args}, {"text": "I will wait"}, {"text": f"{text} answered"},
                        {"text": f"{text} answered"}]
        authority.run(_asked_and_left(authority, chat, text))

    asks("command", "terminal", command="sleep 2; echo the-command", background=True, notify_on_complete=True)
    # Should Hermes crash now, the next one takes the command over by this note.
    # MUTATION: leave ``note_who_waits_for_a_command`` out and the note says nobody waits for its end.
    noted = [row for row in json.loads((authority.home / "processes.json").read_text(encoding="utf-8")) if "the-command" in row["command"]]
    assert [(row["notify_on_complete"], row["watcher_interval"] > 0) for row in noted] == [(True, True)]
    _told(model, "Output:\\nthe-command")
    asks("helper", "delegate_task", goal="look around", context="x", background=True)
    _told(model, "ASYNC DELEGATION")

    monkeypatch.setattr(long_tool_calls, "THRESHOLD_S", 0.5)
    monkeypatch.setattr(read, "handler", lambda *_a, **_k: time.sleep(2) or "the-slow-file")
    asks("long call", "read_file", path=config)
    _told(model, "Its result:\\nthe-slow-file")

    def starts_a_job(*_args, **kwargs):  # as ``tools/mcp/handlers.py`` does around a server's answer
        answer = json.dumps({"job": {"job_id": job, "status": "running"}})
        mcp_job_wake.observe_call_result(
            "builder", types.SimpleNamespace(content=[types.SimpleNamespace(text=answer)]), mcp_job_wake.routing_for_call(kwargs))
        return answer

    def ends(words):
        assert mcp_job_wake.on_log_notification("builder", types.SimpleNamespace(logger="", data={
            "event": "job_finished", "job_id": job, "message": words}))

    monkeypatch.setattr(read, "handler", starts_a_job)
    job = "7"
    asks("job", "read_file", path=config)
    ends("the-job is built")
    _told(model, "the-job is built")

    job = "8"  # both again, ending while the chat answers something else
    asks("second job", "read_file", path=config)
    release, read_it = threading.Event(), threading.Event()
    monkeypatch.setattr(read, "handler", lambda *_a, **_k: read_it.wait(60) and "a-busy-file")
    asks("second call", "read_file", path=config)
    asked, model.script = len(model.requests), [{"text": "a long answer", "held": release}]
    busy = threading.Thread(target=authority.turn, args=("tell me",), kwargs={"session_id": chat})
    busy.start()
    wait_for(lambda: len(model.requests) > asked, 30)
    read_it.set()
    ends("a-busy-job")
    for words in ("a-busy-file", "a-busy-job"):
        wait_for(lambda: any(status == "queued" and words in text for status, text in _unanswered(authority, chat)), 30)
    release.set()
    _told_once(model, "Output:\\nthe-command", "ASYNC DELEGATION", "Its result:\\nthe-slow-file", "the-job is built",
               "a-busy-file", "a-busy-job")
    busy.join(30)

    async def opened():
        rpc, _ = await authority.client()
        facts = await rpc("plugin.eternia-harness.turn_facts", session_id=chat)
        return (await rpc("session.resume", session_id=chat))["messages"], facts["facts"]

    rows, facts = authority.run(opened())
    said = {row["message_id"]: row["content"] for row in rows if row["role"] == "user"}
    idle = ("Output:\nthe-command", "ASYNC DELEGATION", "the-slow-file", "the-job is built")
    told = "".join(said.values())  # a result that waited beside the person's message is told inside their turn
    assert all(told.count(words) == 1 for words in (*idle, "a-busy-file", "a-busy-job")), told
    automatic = "".join(said[line["submission_id"]] for line in facts if line["origin"]["kind"] == "automatic")
    assert all(words in automatic for words in idle), automatic
    assert not [row for path in (long_tool_calls.CHECKPOINT_FILENAME, mcp_job_wake.CHECKPOINT_FILENAME)
                for row in json.loads((authority.home / path).read_text(encoding="utf-8"))]  # nothing left to tell


@pytest.mark.timeout(120)  # a real gateway start and three turns
def test_a_command_whose_end_a_crash_hid_tells_its_chat_so(persona_turns):  # noqa: F811
    """One ended before the next Hermes was there, one after; whoever did not wait for its end hears nothing."""
    from agent_runtime.install_roots import process_checkpoint_path, process_home_scope
    from gateway.status import get_process_start_time
    from terminal_backends.process_registry import process_registry

    authority, model, _persona = persona_turns
    chat = authority.turn("hello").session_id
    lives = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    noted = {"session_key": authority.held["authority"].sessions[chat].route, "parent_session_id": chat, "task_id": chat,
             "started_at": time.time() - 60, "pid_scope": "host", "watcher_interval": 0, "notify_on_complete": True,
             "pid": 4194303 + 78, "host_start_time": 1}  # a pid no host hands out
    with process_home_scope(authority.home):
        process_checkpoint_path().write_text(json.dumps([
            {**noted, "session_id": "proc_before", "command": "ended-before"},
            {**noted, "session_id": "proc_unheard", "command": "nobody-waits", "notify_on_complete": False},
            {**noted, "session_id": "proc_after", "command": "ends-after", "pid": lives.pid,
             "host_start_time": get_process_start_time(lives.pid)}]), encoding="utf-8")
        process_registry.recover_from_checkpoint()
        # MUTATION: leave ``tell_of_commands_a_crash_hid`` out and neither is ever told.
        _told(model, "ended-before")
        assert not _heard(model, "ends-after")
        lives.communicate(b"\n", 10)
        process_registry.get("proc_after")  # as its watcher looks every few seconds
    _told_once(model, "ended-before", "ends-after")
    assert not _heard(model, "nobody-waits")


@pytest.mark.timeout(180)  # a real gateway start and three turns
def test_work_lost_with_its_process_tells_its_chat_when_the_gateway_takes_over(persona_turns):  # noqa: F811
    from agent.subagents.background import restore_undelivered_completions
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.long_tool_calls import long_tool_calls, mcp_job_wake
    from terminal_backends.process_registry import process_registry

    authority, model, _persona = persona_turns
    chat = authority.turn("hello").session_id
    route = authority.held["authority"].sessions[chat].route
    lost = {"status": "running", "session_key": route, "parent_session_id": chat, "started_at": time.time() - 60,
            "expires_at": 4102444800, "pid": 4194303 + 77, "host_start_time": 1}  # a pid no host hands out
    lost_words = "Background tool call slow (bg:1) finished (lost)", "MCP server builder job 7 finished (lost)"
    for _again in range(2):  # the second time, as if the process had died between telling the chat and clearing the row
        for filename, row in ((long_tool_calls.CHECKPOINT_FILENAME, {"handle": "bg:1", "tool_name": "slow"}),
                              # MUTATION: take over running rows alone and a job that had ended is never told.
                              (mcp_job_wake.CHECKPOINT_FILENAME, {"server": "builder", "job_id": "7", "status": "ready"})):
            (authority.home / filename).write_text(json.dumps([{**lost, **row}]), encoding="utf-8")
        with process_home_scope(authority.home):  # what a starting gateway asks for each profile it serves
            restore_undelivered_completions(process_registry.completion_queue)

        # MUTATION: drop the sweep in agent/subagents/background.py and neither is ever told.
        for words in lost_words:
            _told(model, words)
    _told_once(model, *lost_words)


@pytest.mark.timeout(180)  # a real gateway start and four turns
def test_a_result_beside_the_persons_message_is_not_shown_as_their_words(persona_turns):  # noqa: F811
    from agent_runtime.chat_history.thread_reader import stored_messages
    from agent_runtime.serve_process.gateway_view import device_result
    from agent_runtime.shared_chats.workspace_chat_export import pending_lines
    from persistence_assembly import open_persistence_reader

    authority, model, _persona = persona_turns
    model.script = [{"tool": "terminal", "args": {"command": "sleep 2; echo the-result", "background": True,
                                                  "notify_on_complete": True}}, {"text": "started"}]
    chat = authority.turn("start it").session_id
    first, both = threading.Event(), threading.Event()
    model.script = [{"text": "a long answer", "held": first}, {"text": "both", "held": both}]
    typed = "and @image:/tmp/x.png\n\n[User message]\nis what I typed"

    async def both_wait():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=chat)
        await rpc("prompt.submit", session_id=chat, text="first", submission_id="first")
        await async_wait_for(lambda: any(status == "queued" and "the-result" in text
                                         for status, text in _unanswered(authority, chat)), 30)
        await rpc("prompt.submit", session_id=chat, text=typed, submission_id="second")
        first.set()

    async def opened():
        rpc, _ = await authority.client()
        return await rpc("session.resume", session_id=chat)

    authority.run(both_wait())
    _told_once(model, "the-result")
    for _when in ("while it runs", "after"):
        answer = authority.run(opened())
        [row] = [row for row in answer["messages"] if (row.get("display_metadata") or {}).get("submission_id") == "second"]
        assert "the-result" in row["content"] and row["display_metadata"]["display_text"] == typed
        phone = json.dumps([row for row in device_result("session.resume", answer)["messages"] if row["role"] == "user"])
        assert "is what I typed" in phone and "the-result" not in phone
        both.set()
        wait_for(lambda: not _unanswered(authority, chat), 30)
    with open_persistence_reader(authority.home) as db:
        for read in (stored_messages(db, chat), pending_lines(db, chat, {})[0]):  # the history and its search; shared
            said = json.dumps([row["content"] for row in read if row["role"] == "user"])
            assert "is what I typed" in said and "the-result" not in said

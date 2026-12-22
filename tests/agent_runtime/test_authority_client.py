"""A sender's turn through ``AuthorityClient`` on a real session authority: in the gateway's own process, and in an
owner process that upstream's client dials and the test kills."""

from __future__ import annotations

import asyncio
import contextvars
import os
import subprocess
import sys
import sqlite3
import time
import types

import pytest

from agent_runtime.chat_turn import AuthorityClient
from gateway.owner_identity import host_owner_subject
from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError
from tests.agent_runtime import test_authority_turn_policy as policy
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401 (the fixture)
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(180)  # each test cold-starts a real gateway

WORK = {"id": "work:row", "name": "Row", "is_bot": True}
DAILY = {"id": "schedule:daily", "name": "Daily", "is_bot": True}


def _answered(call):
    """``call()``, repeated while a starting owner is too busy to take the connection (any call here is repeatable)."""
    for _ in range(20):
        try:
            return call()
        except GatewayRPCError:
            raise
        except GatewayClientError:
            time.sleep(1)
    return call()


def _wait(client, home, session_id, admission_id, *statuses):
    for _ in range(600):
        receipt = _answered(lambda: client.receipt(home, session_id, admission_id, include_result=True))
        if receipt["status"] in statuses:
            return receipt
        time.sleep(0.1)
    raise AssertionError(f"still {receipt['status']}")


def test_each_sender_gets_its_own_turn_once_and_only_the_owners_reach_is_local(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.chat_turn.engine import authority_policy
    from agent_runtime.vocabulary import LOCAL_CONSOLE, UNKNOWN_CALLER

    authority, model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    session_id = authority.turn("hello").session_id
    reach, requester = [], authority_policy._turn_requester
    monkeypatch.setattr(authority_policy, "_turn_requester", lambda owner: reach.append(requester(owner)) or reach[-1])
    model.script = [{"sleep": 2, "text": "first"}]

    def submit(n, author=WORK, text=None, subject=host_owner_subject()):
        return client.submit(home, session_id, text or f"task {n}", subject=subject, submission_id=f"msg:{n}",
                             turn_author=author)

    running, queued = submit(1), submit(2)
    other = submit(3, DAILY, subject='auth:v1:["eternia-test","ns","daily"]')
    assert submit(2)["admission_id"] == queued["admission_id"]  # a repeat is the same admission
    with pytest.raises(GatewayRPCError, match="admission_conflict"):
        submit(2, text="something else")
    with pytest.raises(ValueError, match="acts for"):
        submit(4, subject="another-install")  # a bare name never passes as anyone

    assert _wait(client, home, session_id, running["admission_id"], "terminal")["result"]["final_response"] == "first"
    assert _wait(client, home, session_id, other["admission_id"], "terminal")["outcome"] == "completed"
    asked = [[m["content"] for m in body["messages"] if m["role"] == "user"][-1] for body in model.requests]
    assert asked == ["hello", "task 1", "task 2", "task 3"]  # two senders waiting together: never one turn
    assert reach == [LOCAL_CONSOLE, LOCAL_CONSOLE, UNKNOWN_CALLER]


@pytest.fixture
def start_owner(tmp_path, monkeypatch):
    """``start_owner()`` runs the test root's gateway in a disposable child of its own (its Hermes home and its HOME
    are both under ``tmp_path``) and returns it once it answers; the child is killed at the end."""
    from hermes_cli.gateway_runtime import attachable, discover_gateway_endpoint
    from hermes_constants import get_hermes_home

    monkeypatch.setattr(policy, "_Authority", lambda home: types.SimpleNamespace(home=home, close=lambda: None))
    children = []

    def start():
        (tmp_path / "home").mkdir(exist_ok=True)
        with (tmp_path / "owner.log").open("ab") as log:
            children.append(subprocess.Popen([sys.executable, "-m", "gateway.run"], stdout=log, stderr=log,
                                             env={**os.environ, "HOME": str(tmp_path / "home")}))
        for _ in range(600):
            if attachable(discover_gateway_endpoint(get_hermes_home())):
                return children[-1]
            assert children[-1].poll() is None, (tmp_path / "owner.log").read_text(encoding="utf-8")[-3000:]
            time.sleep(0.1)
        raise AssertionError("the owner never answered")

    yield start
    for child in children:
        child.kill()
        child.wait()


def test_a_killed_owners_turn_is_unknown_and_never_run_again(start_owner, persona_turns):  # noqa: F811
    from hermes_cli.gateway_client import connect_gateway
    from hermes_constants import set_hermes_home_override

    held, model, _persona = persona_turns
    client, home, owner = AuthorityClient(), held.home, start_owner()

    async def new_chat():
        set_hermes_home_override(home)
        async with connect_gateway() as viewer:
            return (await viewer.rpc("session.create", request_id="chat", cwd=str(home), source="gui"))["session_id"]

    session_id = _answered(lambda: contextvars.copy_context().run(asyncio.run, new_chat()))
    model.script = [{"sleep": 30, "text": "late"}]

    def submit():
        return client.submit(home, session_id, "task", subject=host_owner_subject(), submission_id="msg:1",
                             turn_author=WORK)

    sent = _answered(submit)
    for _ in range(300):
        if model.requests:
            break
        time.sleep(0.1)
    owner.kill()
    owner.wait()
    start_owner()

    lost = _wait(client, home, session_id, sent["admission_id"], "unknown", "terminal")
    assert lost["status"] == "unknown"
    again = _answered(submit)
    assert (again["admission_id"], again["status"]) == (sent["admission_id"], "unknown")
    settled = client.resolve_unknown(home, session_id, sent["admission_id"], lost["execution_generation"])
    assert settled["status"] == "terminal" and settled["outcome"] != "completed"
    time.sleep(1)
    assert len(model.requests) == 1  # asked once, before the kill, whatever was sent again


def test_a_lent_run_gets_its_folder_and_skills_once_and_a_refused_one_leaves_no_record(persona_turns, tmp_path):  # noqa: F811
    from agent_runtime.chat_turn import lent_skills_prompt, submit_lent_run
    from agent_runtime.install_roots import roots

    authority, model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    session_id = authority.turn("hello").session_id
    records = roots.store_root() / "run_records"
    skill = home / "skills" / "greeter"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: greeter\ndescription: greets\n---\nBow before you speak.\n",
                                    encoding="utf-8")
    (tmp_path / "wd").mkdir()
    (tmp_path / "wd" / "marker.txt").write_text("in the lent folder", encoding="utf-8")
    model.script = [{"tool": "read_file", "args": {"path": "marker.txt"}}, {"text": "done"}]

    def lend(session, submission_id):
        return submit_lent_run(client, home, session, "Tidy up.", subject=host_owner_subject(),
                               submission_id=submission_id, turn_author=WORK, workdir=str(tmp_path / "wd"),
                               skill_prompt=lent_skills_prompt(home, session, ["greeter"]))

    sent = lend(session_id, "work:row:1")
    assert _wait(client, home, session_id, sent["admission_id"], "terminal")["outcome"] == "completed"
    asked = [m["content"] for m in model.requests[1]["messages"] if m["role"] == "user"][-1]
    assert asked.startswith("Tidy up.") and "Bow before you speak." in asked
    assert "in the lent folder" in model.tool_results()[-1]
    assert lend(session_id, "work:row:1")["status"] == "terminal"  # sent again after it ended: nothing runs
    with pytest.raises(GatewayRPCError):
        lend("no-such-chat", "work:row:2")
    with pytest.raises(ValueError, match="not loadable"):
        lent_skills_prompt(home, session_id, ["no-such-skill"])
    assert list(records.iterdir()) == [] and len(model.requests) == 3


def test_a_row_and_a_schedule_each_run_once_and_an_until_done_row_is_continued_by_the_owner(
        persona_turns, tmp_path, monkeypatch):  # noqa: F811
    from agent_runtime.chats.sessions.authority_chat_owner import STAMP_KEYS
    from agent_runtime.work import PersonaTurnExecutor, Reason, RowRef, WorkRefused
    from agent_runtime.work.boards.work_store.executor import Assignment, GoalMode
    from agent_runtime.work.boards.work_store.models import Brief
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance

    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")  # Eternia's own owner: a prompt is words, never a command
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority, model, persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    agent, turns, finished = mint_instance(persona).id, PersonaTurnExecutor(), tmp_path / "finished"

    def asked():
        return [[m["content"] for m in body["messages"] if m["role"] == "user"][-1] for body in model.requests]

    def until(done):
        for _ in range(600):
            if done():
                return
            time.sleep(0.1)
        raise AssertionError(asked())

    def fire():
        return turns.submit_message(client, agent, "/yolo water the plants", key="Daily", fire_id="daily:1", origin={})

    def claim(request_id, title):
        brief = Brief(title=title, objective=title, tests=(f"test -f {finished}",))
        return turns.submit_from(client, Assignment((RowRef("repo", "q.md", "RT-1"),), agent, brief, request_id,
                                                    goal_mode=GoalMode.UNTIL_DONE), {})

    run = fire()  # an agent that never chatted: its home chat is made first
    session_id = run.root_session_id
    with open_persistence(profile_scope(home=home)) as db:
        assert {db.sessions.get(session_id).model_config.get(key) for key in STAMP_KEYS} >= {
            session_id, persona.id, agent}
    until(lambda: len(model.requests) == 1)
    assert fire() == run
    assert claim("row-1", "Finish it").run_id == f"{session_id}/work:row-1"
    with pytest.raises(WorkRefused) as busy:
        claim("row-2", "Another")
    assert busy.value.reason is Reason.EXECUTOR_BUSY
    until(lambda: len(model.requests) >= 3)  # nobody holds the chat open: its owner judged the turn and went on
    client.clear_goal(home, session_id)
    assert asked()[0] == "/yolo water the plants" and "Work assignment: Finish it" in asked()[1]
    assert str(finished) in asked()[2]


@pytest.mark.parametrize("lies_in", ["the chat head's store", "its agent's own store"])
def test_an_older_home_chat_is_taken_over_only_for_a_run_on_the_session_authority(persona_turns, older, lies_in, monkeypatch):  # noqa: F811
    """Until the cut-over a row and a schedule go the old way and leave the chat as today's engine runs it; after it,
    a run that comes before anyone opened the chat takes it over and is not lost."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import persona_chat_root_lease
    from agent_runtime.work import PersonaTurnExecutor, Reason, RowRef, WorkRefused
    from agent_runtime.work.boards.work_store.executor import Assignment
    from agent_runtime.work.boards.work_store.models import Brief
    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, open_persistence_reader, profile_scope

    authority, model, _persona = persona_turns
    head, (chat, _retired) = older
    if lies_in == "its agent's own store":
        with (open_persistence(profile_scope(home=authority.home)) as own, open_persistence(profile_scope(home=head)) as db):
            adopt_session_lineage(own, db, chat)
    agent = chat.removeprefix("persona_chat_").removesuffix("_0123456789ab")
    store, turns = PersonaInstanceStore(), PersonaTurnExecutor()
    seat = store.get(agent)
    seat.default_chat_session_id = chat
    store.write(seat)

    def stored():
        found = []
        for home in (head, authority.home):
            with open_persistence_reader(home) as db:
                row = db.sessions.get(chat)
                found.append(None if row is None else (row.end_reason, "old_engine_settled" in row.model_config))
        return found

    before = stored()
    monkeypatch.delenv("HERMES_SESSION_OWNER_CHATS")
    turns.queue_message(agent, "water the plants", request_id="daily:0", origin={}, cmid_prefix="schedule-",
                        requested_by="schedule:daily:0")
    turns.start_from(Assignment((RowRef("repo", "q.md", "RT-1"),), agent, Brief(title="Row", objective="Row"), "row-0"), {})
    assert stored() == before and not any(row and row[1] for row in before)

    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    client = AuthorityClient(authority.held["runner"], authority.loop)
    with persona_chat_root_lease(chat), pytest.MonkeyPatch.context() as patch, pytest.raises(WorkRefused) as busy:
        patch.setattr("agent_runtime.chats.sessions.legacy_adoption._WAIT_S", 0.0)
        turns.submit_message(client, agent, "water the plants", key="Daily", fire_id="daily:1", origin={})
    assert busy.value.reason is Reason.UNAVAILABLE and stored() == before  # the fire stays due
    run = turns.submit_message(client, agent, "water the plants", key="Daily", fire_id="daily:1", origin={})
    assert run.run_id == f"{chat}/sched:daily:1" and stored()[1] == (None, True)
    for _ in range(600):
        if model.requests:
            break
        time.sleep(0.1)
    said = [m["content"] for m in model.requests[0]["messages"] if m["role"] == "user"]
    assert "remember the lighthouse" in said[0] and "water the plants" in said[-1]


def test_the_switch_alone_sends_a_row_and_a_schedule_to_the_chats_owner(persona_turns, tmp_path, monkeypatch):  # noqa: F811
    """On: nothing enters the old queue, and a run reads as live while its owner holds it or its goal goes on."""
    from datetime import UTC, datetime

    from agent_runtime.chat_turn import chat_root_send_queue, lent_runs
    from agent_runtime.work import PersonaPrompt, PersonaTurnExecutor, RowRef, Trigger
    from agent_runtime.work.boards.work_store.executor import (
        REPEATS_ORIGIN_KEY, WORKSPACE_ORIGIN_KEY, Assignment, GoalMode)
    from agent_runtime.work.boards.work_store.models import Brief
    from agent_runtime.work.boards.work_store.persona_turn import live_runs
    from agent_runtime.work_schedules import ServeTickScheduler
    from tests.agent_runtime.persona_instance_mint import mint_instance

    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority, model, persona = persona_turns
    client, agent = AuthorityClient(authority.held["runner"], authority.loop), mint_instance(persona).id
    monkeypatch.setattr("agent_runtime.chat_turn.AuthorityClient", lambda: client)
    turns, at, ref = PersonaTurnExecutor(), datetime(2026, 10, 18, 12, tzinfo=UTC), RowRef("repo", "q.md", "RT-1")

    def until(done):
        for _ in range(600):
            if done():
                return
            time.sleep(0.1)
        raise AssertionError(len(model.requests))

    model.script = [{"sleep": 2, "text": "watered"}]
    scheduler = ServeTickScheduler(executor=turns, machine=lambda: "machine-a", clock=lambda: at)
    scheduler.arm("daily", Trigger.at_utc(at), PersonaPrompt(agent, "water the plants"))
    [fire] = scheduler.tick(at)
    assert fire["refused"] is None and [run.run_id for run in lent_runs("schedule")] == [fire["run_id"]]
    until(lambda: not lent_runs("schedule"))

    brief = Brief(title="Finish it", objective="Finish it", tests=(f"test -f {tmp_path / 'finished'}",))
    model.script = [{"text": "working"}, {"sleep": 4, "text": "still working"}]
    run = turns.start_from(Assignment((ref,), agent, brief, "row-1", goal_mode=GoalMode.UNTIL_DONE),
                           {WORKSPACE_ORIGIN_KEY: "ws", REPEATS_ORIGIN_KEY: True})
    until(lambda: len(model.requests) >= 3)  # the first turn is over: its goal sent the next
    [live] = live_runs()
    assert (live.run_id, live.rows, live.repeats, live.workspace_id) == (run.run_id, (ref,), True, "ws")
    client.clear_goal(authority.home, run.root_session_id)
    until(lambda: not live_runs())
    queue = chat_root_send_queue.chat_root_send_queue_dir()
    assert not queue.is_dir() or not [entry for entry in queue.rglob("*") if entry.is_file()]


def test_a_run_lost_with_its_owner_is_settled_by_the_chats_next_run(persona_turns, monkeypatch):  # noqa: F811
    """Nobody watches a scheduled chat: a turn left ``unknown`` would hold every later run of it."""
    from types import SimpleNamespace

    from agent_runtime.chat_turn import lent_runs, submit_lent_run

    authority, _model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    session_id = authority.turn("hello").session_id
    settled = []

    def lend(submission_id, **patches):
        fake = SimpleNamespace(submit=client.submit, resolve_unknown=lambda *row: settled.append(row), **patches)
        return submit_lent_run(fake, home, session_id, "Tidy up.", subject=host_owner_subject(), origin={"schedule": "daily"},
                               submission_id=submission_id, turn_author=WORK)

    sent = lend("sched:daily:1")
    _wait(client, home, session_id, sent["admission_id"], "terminal")
    with sqlite3.connect(home / "state.db") as db:
        db.execute("UPDATE session_admissions SET status='unknown', outcome=NULL, generation=7 WHERE admission_id=?",
                   (sent["admission_id"],))
    assert lent_runs("schedule") == []
    lend("sched:daily:1")
    assert settled == []  # the same run sent again is answered, never settled or run
    lend("sched:daily:2")
    assert settled == [(home, session_id, sent["admission_id"], 7)]

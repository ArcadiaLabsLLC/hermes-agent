"""A sender's turn through ``AuthorityClient`` on a real session authority: in the gateway's own process, and in an
owner process that upstream's client dials and the test kills."""

from __future__ import annotations

import signal
import threading
import time
import types

import pytest

from agent_runtime.turn_requests import AuthorityClient
from agent_runtime.vocabulary import extract_runtime_context_envelope
from gateway.owner_identity import host_owner_subject
from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError
from tests._downstream.load_wait import wait_for
from tests.agent_runtime import session_owner as policy
from tests.agent_runtime.one_owner import owner_process, persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(120)  # a real gateway starts, or an owner process, twice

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
    for _ in range(300):
        receipt = _answered(lambda: client.receipt(home, session_id, admission_id, include_result=True))
        if receipt["status"] in statuses:
            return receipt
        time.sleep(0.2)  # each look takes some of the process the turn runs in
    raise AssertionError(f"still {receipt['status']}")


def _asked(model):
    """The words each request to the model ended with, without the situation its turn was given."""
    return [extract_runtime_context_envelope([m["content"] for m in body["messages"] if m["role"] == "user"][-1])[0]
            for body in model.requests]


def test_each_sender_gets_its_own_turn_once_and_only_the_owners_reach_is_local(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.turn_run import authority_policy
    from agent_runtime.vocabulary import LOCAL_CONSOLE, UNKNOWN_CALLER

    authority, model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    session_id = authority.turn("hello").session_id
    reach, requester = [], authority_policy._turn_requester
    monkeypatch.setattr(authority_policy, "_turn_requester", lambda owner: reach.append(requester(owner)) or reach[-1])
    release = threading.Event()
    model.script = [{"held": release, "text": "first"}]

    def submit(n, author=WORK, text=None, subject=host_owner_subject()):
        return client.submit(home, session_id, text or f"task {n}", subject=subject, submission_id=f"test:{n}",
                             turn_author=author)

    running, queued = submit(1), submit(2)
    other = submit(3, DAILY, subject='auth:v1:["eternia-test","ns","daily"]')
    assert submit(2)["admission_id"] == queued["admission_id"]  # a repeat is the same admission
    with pytest.raises(GatewayRPCError, match="admission_conflict"):
        submit(2, text="something else")
    with pytest.raises(ValueError, match="acts for"):
        submit(4, subject="another-install")  # a bare name never passes as anyone
    release.set()

    assert _wait(client, home, session_id, running["admission_id"], "terminal")["result"]["final_response"] == "first"
    assert _wait(client, home, session_id, other["admission_id"], "terminal")["outcome"] == "completed"
    assert _asked(model) == ["hello", "task 1", "task 2", "task 3"]  # two senders waiting together: never one turn
    assert reach == [LOCAL_CONSOLE, LOCAL_CONSOLE, UNKNOWN_CALLER]


@pytest.fixture
def start_owner(tmp_path, monkeypatch):
    """``start_owner()`` runs :func:`owner_process` for this test; the child is killed at the end."""
    # A serve beside it runs no chats of its own.
    monkeypatch.setattr("agent_runtime.serve_process.background_workers.BackgroundWorkers._start_session_owner", lambda _serve: None)
    monkeypatch.setattr(policy, "_Authority", lambda home: types.SimpleNamespace(home=home, close=lambda: None))
    children = []

    def start():
        children.append(owner_process(tmp_path))
        return children[-1]

    yield start
    for child in children:
        child.kill()
        child.wait()


def test_a_killed_owners_turn_is_never_run_again_and_only_a_persons_is_asked_about(
        start_owner, persona_turns, monkeypatch):  # noqa: F811
    """An owner in a process of its own, stopped in the middle of three replies, then killed, then started again."""
    from agent_runtime.chats import add_chat_activity_listener
    from agent_runtime.serve.socket import owner_activity
    from agent_runtime.store import OwnerWork, owner_work, session_owner
    from tests.agent_runtime.persona_instance_mint import mint_instance

    held, model, _persona = persona_turns
    agent, client, home, owner = mint_instance("neko").id, AuthorityClient(), held.home, start_owner()
    mine, device, over = host_owner_subject(), 'auth:v1:["eternia-device","ns","phone"]', threading.Event()

    def submit(chat, submission_id, subject):
        return _answered(lambda: client.submit(home, chat, submission_id, subject=subject, submission_id=submission_id,
                                               turn_author=WORK))

    model.script = [{"held": over, "text": "late"}] * 3
    # An agent's message; a person's; and a paired device's, which it named as automation is named.
    sent = {}
    for name, subject in (("delivery:1", mine), ("typed", mine), ("delivery:x", device)):
        chat = _answered(lambda: client.create_chat(home, agent, title=name, request_id=name, client_scope=None))
        sent[name] = (chat, submit(chat, name, subject)["admission_id"], subject)
    behind = submit(sent["delivery:1"][0], "delivery:2", mine)["admission_id"]
    chats = {chat for chat, _admission, _subject in sent.values()}
    wait_for(lambda: len(model.requests) == 3, 60)

    monkeypatch.setattr(owner_activity, "LOOK_SECONDS", 0.0)
    told, follower = [], owner_activity.OwnerActivity()
    add_chat_activity_listener(lambda sid, change, about: told.append((sid, str(change), about)))
    follower.settle()  # it finds the replies running
    owner.send_signal(signal.SIGSTOP)  # alive, and as slow as can be: however long it is asked, it does not answer
    with monkeypatch.context() as asked:
        asked.setattr(session_owner, "_ANSWER_WITHIN_S", 0.3)
        # MUTATION: read an owner that does not answer as one that runs nothing and a reply ends while it goes on.
        assert not owner_work().answered
        for _ in range(3):
            follower.settle()
    assert told == []
    owner.send_signal(signal.SIGCONT)
    assert {at.session_id for at in wait_for(lambda: owner_work().chats, 30)} == chats
    owner.kill()
    owner.wait()
    assert wait_for(lambda: (work := owner_work()).answered and work, 30) == OwnerWork()  # none runs, not "no answer"
    for _ in range(2):
        follower.settle()
    assert sorted(told) == sorted((chat, "turn_ended", agent) for chat in chats)
    start_owner()

    ended = _wait(client, home, sent["delivery:1"][0], sent["delivery:1"][1], "unknown", "terminal")
    assert (ended["status"], ended["outcome"]) == ("terminal", "interrupted")
    assert _wait(client, home, sent["delivery:1"][0], behind, "terminal")["outcome"] == "completed"  # its chat goes on
    for name in ("typed", "delivery:x"):
        chat, admission_id, subject = sent[name]
        lost = _wait(client, home, chat, admission_id, "unknown", "terminal")
        assert lost["status"] == "unknown", name
        again = submit(chat, name, subject)
        assert (again["admission_id"], again["status"]) == (admission_id, "unknown")
        settled = client.resolve_unknown(home, chat, admission_id, lost["execution_generation"])
        assert settled["status"] == "terminal" and settled["outcome"] != "completed"
    time.sleep(1)
    over.set()
    assert len(model.requests) == 4  # each lost turn was asked once, before the kill, whatever was sent again


def test_agents_are_asked_where_another_hermes_runs_the_chats(start_owner, persona_turns):  # noqa: F811
    """A terminal's ``hermes`` had the folder first: Eternia's service runs no chats until the person stops it."""
    from agent_runtime.store import owner_runs_here, owner_work
    from hermes_cli.gateway_client import GatewayUnavailableError
    from tests.agent_runtime.persona_instance_mint import mint_instance

    def refused():
        raise GatewayUnavailableError("another Hermes runs these chats", "inaccessible", "owner_not_ours")

    held, model, _persona = persona_turns
    agent, home, answer = mint_instance("neko").id, held.home, threading.Event()
    model.script = [{"held": answer, "text": "forty-two"}]
    start_owner()
    owner_runs_here(types.SimpleNamespace(phone_account_scope=None, running=lambda: None, start=refused))
    try:
        client = AuthorityClient()
        chat = _answered(lambda: client.create_chat(home, agent, title="t", request_id="one", client_scope=None))
        sent = _answered(lambda: client.submit(home, chat, "How many?", subject=host_owner_subject(), submission_id="test:1",
                                               turn_author=WORK))
        wait_for(lambda: model.requests, 60)
        assert [at.session_id for at in owner_work().chats] == [chat]
        answer.set()
        assert _wait(client, home, chat, sent["admission_id"], "terminal")["result"]["final_response"] == "forty-two"
    finally:
        owner_runs_here(None)


@pytest.mark.parametrize("it_ends", ["before it is reached", "with the message half said"])
def test_a_message_sent_as_the_other_hermes_ends_is_taken_here_once(persona_turns, monkeypatch, it_ends):  # noqa: F811
    """The service was told that another Hermes runs the chats, and that one ends before it answers."""
    from contextlib import asynccontextmanager

    from agent_runtime.store import owner_runs_here
    from hermes_cli import gateway_client, gateway_runtime

    authority, model, _persona = persona_turns
    home, chat = authority.home, authority.turn("hello").session_id
    there, asked = [True], []

    def start():
        if there.pop() if there else False:
            raise gateway_client.GatewayUnavailableError("another Hermes runs these chats", "inaccessible", "owner_not_ours")
        return authority.held["runner"], authority.loop

    @asynccontextmanager
    async def connected(_endpoint, subject=None):
        async def rpc(method, **_params):
            asked.append(method)
            raise gateway_client.GatewayClientError(gateway_client.DISCONNECTED)

        yield types.SimpleNamespace(rpc=rpc, events=None)

    if it_ends == "with the message half said":
        monkeypatch.setattr(gateway_runtime, "discover_gateway_endpoint", lambda *_a, **_k: types.SimpleNamespace(endpoint=None))
        monkeypatch.setattr(gateway_runtime, "attachable", lambda _found: True)
        monkeypatch.setattr(gateway_client, "connect_gateway", connected)
    owner_runs_here(types.SimpleNamespace(phone_account_scope=None, running=lambda: None, start=start))
    try:
        client = AuthorityClient()
        sent = client.submit(home, chat, "How many?", subject=host_owner_subject(), submission_id="test:1", turn_author=WORK)
        assert _wait(client, home, chat, sent["admission_id"], "terminal")["outcome"] == "completed"
        assert _asked(model) == ["hello", "How many?"] and bool(asked) == (it_ends == "with the message half said")
        if asked:  # a room's member stays on its turn's line: what it said may not be said twice
            there.append(True)
            with pytest.raises(GatewayClientError, match="outcome is unknown"):
                client.converse(home, lambda rpc, _next: rpc("session.create"))
    finally:
        owner_runs_here(None)


def test_a_lent_run_gets_its_folder_and_skills_once_and_a_refused_one_leaves_no_record(persona_turns, tmp_path):  # noqa: F811
    from agent_runtime.turn_requests import lent_skills_prompt, submit_lent_run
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


def test_a_run_nobody_watches_is_cut_at_the_default_time_and_a_persons_turn_is_not(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime import runtime_config
    from agent_runtime.turn_requests import submit_lent_run

    authority, model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    monkeypatch.setattr(runtime_config, "mission_chat_default_max_seconds", lambda: 1.0)
    slow = {"sleep": 3, "text": "late"}
    model.script = [slow]
    person = authority.turn("take your time")
    # MUTATION: fall to the default in ``_policy_from_persona`` for a turn nobody lent and the person's is cut too.
    assert person.outcome == "completed"
    model.script = [slow]
    sent = submit_lent_run(client, home, person.session_id, "Tidy up.", subject=host_owner_subject(),
                           submission_id="work:row:9", turn_author=WORK)
    # MUTATION: ``max_wall_seconds or 0`` in ``submit_lent_run`` and the run goes on for as long as it likes.
    assert _wait(client, home, person.session_id, sent["admission_id"], "terminal")["outcome"] == "failed"


def test_a_row_and_a_schedule_each_run_once_and_an_until_done_row_is_continued_by_the_owner(
        persona_turns, tmp_path, monkeypatch):  # noqa: F811
    from agent_runtime.chat_binding.authority_chat_owner import STAMP_KEYS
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
        return _asked(model)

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
    judges = authority.held["authority"].viewer_automation  # the connections that go on with a chat's goal themselves
    judges.clear()
    with pytest.raises(WorkRefused) as busy:
        claim("row-2", "Another")
    assert busy.value.reason is Reason.EXECUTOR_BUSY and not judges
    until(lambda: len(model.requests) >= 3)  # nobody holds the chat open: its owner judged the turn and went on
    client.clear_goal(home, session_id)
    assert asked()[0] == "/yolo water the plants" and "Work assignment: Finish it" in asked()[1]
    assert str(finished) in asked()[2]


@pytest.fixture(params=["the chat head's store", "its agent's own store"])
def older_home_chat(persona_turns, older, request):  # noqa: F811
    """``(chat, its agent with it as home chat, stored())``: an older chat that lies in either store; ``stored()`` is how
    each store has it."""
    from agent_runtime.agents import PersonaInstanceStore
    from lineage_adoption import adopt_session_lineage
    from persistence_assembly import open_persistence, open_persistence_reader, profile_scope

    own_home, (head, (chat, _retired)) = persona_turns[0].home, older
    if request.param == "its agent's own store":
        with (open_persistence(profile_scope(home=own_home)) as own, open_persistence(profile_scope(home=head)) as db):
            adopt_session_lineage(own, db, chat)

    def stored():
        found = []
        for home in (head, own_home):
            with open_persistence_reader(home) as db:
                row = db.sessions.get(chat)
                found.append(None if row is None else (row.end_reason, "old_engine_settled" in row.model_config))
        return found

    store = PersonaInstanceStore()
    seat = store.get(chat.removeprefix("persona_chat_").rpartition("_")[0])
    seat.default_chat_session_id = chat
    store.write(seat)
    return chat, seat.id, stored


def test_an_older_home_chat_is_taken_over_only_for_a_run_on_the_session_authority(persona_turns, older_home_chat, monkeypatch):  # noqa: F811
    """A run that comes before anyone opened the chat takes it over and is not lost."""
    from agent_runtime.chats import persona_chat_root_lease
    from agent_runtime.work import PersonaTurnExecutor, Reason, WorkRefused

    authority, model, _persona = persona_turns
    (chat, agent, stored), turns = older_home_chat, PersonaTurnExecutor()
    before = stored()
    assert not any(row and row[1] for row in before)
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    client = AuthorityClient(authority.held["runner"], authority.loop)
    with persona_chat_root_lease(chat), pytest.MonkeyPatch.context() as patch, pytest.raises(WorkRefused) as busy:
        patch.setattr("agent_runtime.old_chats.legacy_adoption._WAIT_S", 0.0)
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
    """A run reads as live while its owner holds it or its goal goes on."""
    from datetime import UTC, datetime

    from agent_runtime.turn_requests import lent_runs
    from agent_runtime.running_work import KIND_SCHEDULED_TURN, build_running_work
    from agent_runtime.work import PersonaTurnExecutor, RowRef
    from agent_runtime.work_schedules.scheduler import PersonaPrompt, Trigger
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
    monkeypatch.setattr("agent_runtime.turn_requests.AuthorityClient", lambda: client)
    turns, at, ref = PersonaTurnExecutor(), datetime(2026, 10, 18, 12, tzinfo=UTC), RowRef("repo", "q.md", "RT-1")

    def until(done):
        for _ in range(600):
            if done():
                return
            time.sleep(0.1)
        raise AssertionError(len(model.requests))

    watered, worked = threading.Event(), threading.Event()
    model.script = [{"held": watered, "text": "watered"}]
    scheduler = ServeTickScheduler(executor=turns, machine=lambda: "machine-a", clock=lambda: at)
    scheduler.arm("daily", Trigger.at_utc(at), PersonaPrompt(agent, "water the plants"))
    [fire] = scheduler.tick(at)
    assert fire["refused"] is None and [run.run_id for run in lent_runs("schedule")] == [fire["run_id"]]

    def fires():
        return [(row["owner"]["session_id"], row["schedule_key"], row["phase"]) for row in build_running_work()["rows"]
                if row["kind"] == KIND_SCHEDULED_TURN]

    until(lambda: fires() == [(fire["run_id"].partition("/")[0], "daily", "running")])
    watered.set()
    until(lambda: not lent_runs("schedule"))
    assert not fires()

    brief = Brief(title="Finish it", objective="Finish it", tests=(f"test -f {tmp_path / 'finished'}",))
    model.script = [{"text": "working"}, {"held": worked, "text": "still working"}]
    run = turns.start_from(Assignment((ref,), agent, brief, "row-1", goal_mode=GoalMode.UNTIL_DONE),
                           {WORKSPACE_ORIGIN_KEY: "ws", REPEATS_ORIGIN_KEY: True})
    until(lambda: len(model.requests) >= 3)  # the first turn is over: its goal sent the next
    [live] = live_runs()
    assert (live.run_id, live.rows, live.repeats, live.workspace_id) == (run.run_id, (ref,), True, "ws")
    client.clear_goal(authority.home, run.root_session_id)
    worked.set()
    until(lambda: not live_runs())


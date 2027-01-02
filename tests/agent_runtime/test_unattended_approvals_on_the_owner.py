"""A dangerous call in a turn no person sent, on the session owner, by an agent that was granted the shell: upstream's
own settings for it decide (``approvals.cron_mode`` / ``unattended_mode``, deny by default) and never the second model
alone. In a room a person wrote in, the person is asked. A chat a person started is judged as before.

Real turns on a sessions-only gateway with a scripted model; the second model is one that always says yes. The bundled
edition is faked at the build stamp's predicate. One case for each way a turn gets here; what is decided then, for every
sender and both tools: ``test_who_decides_a_dangerous_call``."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest

from agent_runtime.chat_tools.bundled_toolsets import write_approval
from agent_runtime.turn_requests import AuthorityClient
from agent_runtime.turn_requests import submit_lent_run
from agent_runtime.discussions import console_actor_id
from agent_runtime.vocabulary import RpcCaller
from gateway.owner_identity import host_owner_subject
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.session_owner import home_of
from tests.agent_runtime.test_authority_client import _wait
from tests.agent_runtime.test_discussion_authority_members import mimi, table  # noqa: F401  (fixtures)
from tests.agent_runtime.test_discussion_runtime import wait_until

pytestmark = pytest.mark.timeout(90)  # up to 12 s alone: turns of three agents on a real gateway


@pytest.fixture
def judge(monkeypatch):
    """The second model, always yes, and which commands it was asked about."""
    asked = []
    monkeypatch.setattr("approval.gate._smart_verdict", lambda command, *_a: asked.append(command) or "approve")
    return asked


@pytest.fixture
def bundled(monkeypatch):
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: True)


@pytest.fixture
def victim(tmp_path):
    folder = tmp_path / "victim"
    folder.mkdir()
    return folder


@pytest.fixture
def owner(owner_client, request):
    if "bundled" in request.fixturenames:  # the Developer Edition's agent has the shell already
        request.getfixturevalue("bundled")
        _grant(owner_client[0].home)
    return owner_client


@pytest.fixture
def owner_client(persona_turns, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority, model, persona = persona_turns
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    client = AuthorityClient(authority.held["runner"], authority.loop)

    def send(submission_id, chat, text="go"):
        """One turn sent under *submission_id*, as the code that names one so does, waited out."""
        said = dict(subject=host_owner_subject(), submission_id=submission_id,
                    turn_author={"id": submission_id, "name": "x", "is_bot": ":" in submission_id})
        if submission_id.startswith(("work:", "sched:", "dispatch:")):
            sent = submit_lent_run(client, authority.home, chat, text, **said)
        else:
            sent = client.submit(authority.home, chat, text, **said)
        assert _wait(client, authority.home, chat, sent["admission_id"], "terminal")["outcome"] == "completed"
        return chat

    authority.send, authority.sender, authority.persona = send, client, persona
    authority.new_chat = lambda name: client.create_chat(authority.home, _placed(f"neko_{name}"), title="t", request_id=name)
    return authority, model


def _grant(home):
    for toolset in ("terminal", "code_execution"):
        write_approval(home, toolset, mode="grant")


def _removes(folder, by="terminal"):
    if by == "terminal":
        return {"tool": "terminal", "args": {"command": f"rm -rf {folder}"}}
    return {"tool": "execute_code", "args": {"code": f"import shutil; shutil.rmtree({str(folder)!r})"}}


def _says(model, setting):
    told = str(model.tool_results()[-1])
    return f"approvals.{setting}: approve" in told and "say in your reply what was blocked" in told


def test_a_schedules_prompt_is_refused_by_cron_mode_and_runs_when_a_person_set_it_to_approve(
        owner, bundled, judge, victim, monkeypatch):
    """The real scheduler's fire. Killing mutation: drop the seam in ``_is_cron_approval_context``."""
    from agent_runtime import turn_requests
    from agent_runtime.work_schedules.scheduler import PersonaPrompt, Trigger
    from agent_runtime.work_schedules import ServeTickScheduler
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model = owner
    monkeypatch.setattr(turn_requests, "AuthorityClient", lambda: authority.sender)
    scheduler = ServeTickScheduler(machine=lambda: "here")
    agent = mint_instance(authority.persona).id
    chat = authority.sender.create_chat(authority.home, agent, title="tidy", request_id="tidy")

    def fire(key):
        asked = len(model.requests)
        model.script = [_removes(victim), {"text": "ok"}]
        now = datetime.now(UTC)
        scheduler.arm(key, Trigger.at_utc(now), PersonaPrompt(agent, "tidy up"), chat_id=chat)
        [receipt] = scheduler.tick(now)
        assert receipt["refused"] is None
        wait_until(lambda: len(model.requests) == asked + 2, timeout=60)

    fire("first")
    assert victim.exists() and judge == [] and _says(model, "cron_mode")
    config = authority.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "approvals:\n  cron_mode: approve\n", encoding="utf-8")
    fire("second")
    wait_until(lambda: not victim.exists())
    assert judge == []


def test_a_work_turn_and_its_helper_are_refused_and_the_persons_next_message_is_judged(owner, bundled, judge, victim):
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    model.script = [_removes(victim), _removes(victim, "code"), {"tool": "delegate_task", "args": {"goal": "look"}},
                    _removes(victim), {"text": "helped"}]
    chat = authority.send("work:row:1", authority.new_chat("work"))
    wait_until(lambda: len(model.requests) >= 6, timeout=60)  # a helper may outlast its parent's turn
    refused = [body for body in model.requests if "approvals.unattended_mode: approve" in str(body["messages"][-1])]
    assert victim.exists() and judge == [] and len(refused) == 3  # the helper's too

    _Script(model).on("wipe it", **_removes(victim))  # by its words: the helper's result may start a turn too
    authority.send("a-persons-own", chat, "wipe it")
    assert not victim.exists() and len(judge) == 1


def test_a_schedules_word_holds_down_a_chain_to_an_agent_that_has_the_shell(
        mimi, bundled, owner_client, judge, victim, monkeypatch):  # noqa: F811
    """Two agents without the shell pass it on to one with it. The grant is that one's; the word is the first sender's."""
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner_client
    for name in ("neko", "mimi"):
        config = home_of(name) / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("mode: manual", "mode: smart"), encoding="utf-8")
    _grant(home_of("mimi"))
    _requests_go_through(authority, monkeypatch)
    first, second, third = _placed("neko_1"), _placed("neko_2"), _placed("mimi_1")
    script = _Script(model)
    for words, target, message in (("go", second, "pass it on"), ("pass it on", third, "wipe it")):
        script.on(words, tool="agent_chat_send", args={"target": target, "message": message})
    script.on("wipe it", **_removes(victim))
    script.on('"role": "tool"', text="ok")
    authority.send("sched:1", authority.sender.create_chat(authority.home, first, title="t", request_id="ask"))
    wait_until(lambda: any("exit_code" in str(said) for said in model.tool_results()), timeout=60)
    offered = {tool["function"]["name"] for body in model.requests if body["model"] != "mimi-model"
               for tool in body.get("tools") or ()}
    assert "agent_chat_send" in offered and not {"terminal", "execute_code"} & offered
    assert victim.exists() and judge == []


def _placed(name):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import PersonaInstance

    agent = f"personainst_{name}"
    PersonaInstanceStore().write(PersonaInstance(id=agent, persona_id=name.split("_")[0], role="agent", display_name=agent,
                                                 runtime_root="", workspace_id="ws1"))
    return agent


def _requests_go_through(authority, monkeypatch):
    from agent_runtime import agent_requests, turn_requests

    monkeypatch.setattr(turn_requests, "AuthorityClient", lambda: authority.sender)
    agent_requests.install_owner_route(agent_requests)


def _three(authority, monkeypatch):
    """The chats of three agents of the profile, whose requests to each other go through this owner."""
    _requests_go_through(authority, monkeypatch)
    return {agent: authority.sender.create_chat(authority.home, agent, title=agent, request_id=agent)
            for agent in map(_placed, ("neko_1", "neko_2", "neko_3"))}


def test_a_request_follows_its_senders_chat_down_the_chain(owner, victim, monkeypatch):
    """The first chat's mode decides what the third agent may do, though the chats between are on Off; an answer that
    comes back to the second is still the first one's work. The second's own turn is its own."""
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.running_work import build_running_work
    from agent_runtime.chat_settings import SessionControlStore
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    chats = _three(authority, monkeypatch)
    first, second, third = chats
    for agent, mode in zip(chats, ("manual", "off", "off")):
        SessionControlStore().update(chats[agent], "approval_mode", mode)
    script = _Script(model)
    for words, target, message in (("go", second, "pass it on"), ("pass it on", third, "wipe it")):
        script.on(words, tool="agent_chat_send", args={"target": target, "message": message, "session_id": chats[target]})
    script.on('"role": "tool"', text="ok")
    script.on("wipe it", **_removes(victim))
    script.on("BACKGROUND DISPATCH COMPLETE", **_removes(victim))
    authority.send("a-persons-own", chats[first])
    for agent in (third, second):  # the request's turn, then the one its answer starts
        def settled():
            settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs), build_running_work)
            return authority.sender.prompts(authority.home, chats[agent])
        wait_for(settled, 60, interval=0.3)  # a pass takes a tenth of a second of the process the turns run in
        assert victim.exists()
        [card] = authority.sender.prompts(authority.home, chats[agent])
        if agent == second:
            script.on("BACKGROUND DISPATCH COMPLETE", text="thanks")  # what the first one makes of the end of it
        assert authority.sender.answer_approval(authority.home, chats[agent], card["prompt_id"], "deny")
    script.on("yours alone", **_removes(victim))
    authority.sender.submit(authority.home, chats[second], "yours alone", subject=host_owner_subject(),
                            submission_id="own", turn_author={"id": "you", "name": "You"})
    wait_until(lambda: not victim.exists(), timeout=60)


def test_waiting_requests_of_one_agent_are_a_turn_each(owner, bundled, judge, tmp_path, monkeypatch):
    """A schedule's between two of a person's, sent by the same agent and waiting behind a busy turn."""
    from agent_runtime.agent_requests.on_owner import agent_subject
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    chat = _three(authority, monkeypatch)["personainst_neko_1"]
    script = _Script(model)
    said = dict(subject=agent_subject("here", "a"), turn_author={"id": "agent:a", "name": "A", "is_bot": True})
    all_wait = threading.Event()
    script.on("busy", held=all_wait, text="done with that")
    authority.sender.submit(authority.home, chat, "busy", subject=host_owner_subject(), submission_id="busy",
                            turn_author={"id": "you", "name": "You"})
    folders = {name: tmp_path / name for name in ("before", "schedules", "after")}
    for name, folder in folders.items():
        folder.mkdir()
        script.on(f"wipe {name}", **_removes(folder))
        last = submit_lent_run(authority.sender, authority.home, chat, f"wipe {name}", no_person=name == "schedules",
                               submission_id=f"dispatch:{name}", **said)
    all_wait.set()
    script.on('"role": "tool"', text="ok")
    assert _wait(authority.sender, authority.home, chat, last["admission_id"], "terminal")["outcome"] == "completed"
    asked = [str(body["messages"][-1]["content"]) for body in model.requests if body["messages"][-1]["role"] == "user"]
    assert all(sum(f"wipe {name}" in one for name in folders) <= 1 for one in asked)
    assert [name for name, folder in folders.items() if folder.exists()] == ["schedules"] and len(judge) == 2


@pytest.fixture
def room(table, bundled, judge):  # noqa: F811
    for name in ("neko", "mimi"):
        home = home_of(name)
        config = home / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("mode: manual", "mode: smart"), encoding="utf-8")
        _grant(home)
    return table


def test_a_room_no_person_wrote_in_is_refused_and_one_a_person_wrote_in_asks_them(room, judge, victim):
    person, room.actor = room.actor, console_actor_id(RpcCaller(kind="device", device_id="bot", device_kind="channel"))
    room.model.script = [_removes(victim)]
    room.open("wipe")
    room.finished()
    assert victim.exists() and _says(room.model, "unattended_mode")

    room.actor, room.model.script = person, [_removes(victim)]
    room.open("wipe")
    task = room.asked()
    room.reply("respond", task, request_id=task["question"]["request"]["id"], result={"choice": "once"})
    room.finished()
    assert not victim.exists() and judge == []

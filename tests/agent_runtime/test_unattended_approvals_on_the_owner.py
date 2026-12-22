"""A dangerous call in a turn no person sent, on the session owner, by an agent that was granted the shell: upstream's
own settings for it decide (``approvals.cron_mode`` / ``unattended_mode``, deny by default) and never the second model
alone. In a room a person wrote in, the person is asked. A chat a person started is judged as before.

Real turns on a sessions-only gateway with a scripted model; the second model is one that always says yes. The bundled
edition is faked at the build stamp's predicate."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from agent_runtime.chat_tools.bundled_toolsets import write_approval
from agent_runtime.chat_turn import AuthorityClient, submit_lent_run
from agent_runtime.discussions import console_actor_id
from agent_runtime.vocabulary import RpcCaller
from gateway.owner_identity import host_owner_subject
from tests.agent_runtime.test_authority_client import _wait
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_discussion_authority_members import mimi, table  # noqa: F401  (fixtures)
from tests.agent_runtime.test_discussion_runtime import wait_until

pytestmark = pytest.mark.timeout(300)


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

    def send(submission_id, chat=None):
        """One turn sent under *submission_id*, as the code that names one so does, waited out."""
        chat = chat or authority.turn("hello").session_id
        said = dict(subject=host_owner_subject(), submission_id=submission_id,
                    turn_author={"id": submission_id, "name": "x", "is_bot": ":" in submission_id})
        if submission_id.startswith(("work:", "sched:", "dispatch:")):
            sent = submit_lent_run(client, authority.home, chat, "go", **said)
        else:
            sent = client.submit(authority.home, chat, "go", **said)
        assert _wait(client, authority.home, chat, sent["admission_id"], "terminal")["outcome"] == "completed"
        return chat

    authority.send, authority.sender, authority.persona = send, client, persona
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


@pytest.mark.parametrize("by", ["terminal", "code"])
def test_a_schedules_prompt_is_refused_by_cron_mode_and_runs_when_a_person_set_it_to_approve(
        owner, bundled, judge, victim, by, monkeypatch):
    """The real scheduler's fire. Killing mutation: drop the seam in ``_is_cron_approval_context``."""
    from agent_runtime import chat_turn
    from agent_runtime.work import PersonaPrompt, Trigger
    from agent_runtime.work_schedules import ServeTickScheduler
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model = owner
    monkeypatch.setattr(chat_turn, "AuthorityClient", lambda: authority.sender)
    scheduler = ServeTickScheduler(machine=lambda: "here")
    agent = mint_instance(authority.persona).id

    def fire(key):
        asked = len(model.requests)
        model.script = [_removes(victim, by), {"text": "ok"}]
        now = datetime.now(UTC)
        scheduler.arm(key, Trigger.at_utc(now), PersonaPrompt(agent, "tidy up"))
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


@pytest.mark.parametrize("sent_as", ["work:row:1", "dispatch:d1", "delivery:d1"])
def test_a_turn_no_person_sent_is_refused_by_unattended_mode_and_so_is_its_helper(owner, bundled, judge, victim, sent_as):
    authority, model = owner
    model.script = [{"text": "hi"}, _removes(victim), _removes(victim, "code"),
                    {"tool": "delegate_task", "args": {"goal": "look"}}, _removes(victim), {"text": "helped"}]
    authority.send(sent_as)
    wait_until(lambda: len(model.requests) >= 7, timeout=60)  # a helper may outlast its parent's turn
    refused = [body for body in model.requests if "approvals.unattended_mode: approve" in str(body["messages"][-1])]
    assert victim.exists() and judge == [] and len(refused) == 3  # the helper's too


def test_a_work_tasks_next_round_is_the_work_tasks(owner, bundled, monkeypatch):
    """What the owner queues itself after a Work run carries no name of its own."""
    from agent_runtime.chat_turn.engine import authority_policy, turn_attendance
    from agent_runtime.chat_turn.engine.run_context import turn_authority_scope
    from agent_runtime.vocabulary import LOCAL_CONSOLE
    from gateway.session_persistence import authority_persistence

    authority, _model = owner
    chat = authority.send("work:row:1")
    live = authority.held["authority"]
    last = authority_persistence(live).admissions.list(session_id=chat, pending_only=False)[-1]
    assert last.request_id == "work:row:1"
    # The round itself is the row after it: an automation's.
    admissions = authority_persistence(live).admissions
    listed = list(admissions.list(session_id=chat, pending_only=False))
    after = replace(last, seq=last.seq + 1, admission_id="round", request_id="r", principal_id="automation:x")
    live.sessions[chat].event_stream.execution = {"admission_id": "round"}
    monkeypatch.setattr(type(admissions), "list", lambda self, **_: [*listed, after])
    with turn_authority_scope(LOCAL_CONSOLE, ""), authority_policy._attendance((live, chat, 1), None, {}):
        assert turn_attendance.turn_starter() == "a Work task"


@pytest.mark.parametrize("named, by_a_person, starter", [
    ("agent-chat-send-1", True, None), ("0b7c1a", True, None), ("msg:telegram:1", False, None),
    ("newkind:1", True, "something"), ("0b7c1a", False, "something"), (None, True, "something"),
    ("work:1", True, "a Work task"), ("discussion:1", True, None), ("discussion:1", False, "a group chat")])
def test_a_kind_nobody_named_counts_as_sent_by_no_person(named, by_a_person, starter):
    from agent_runtime.chat_turn.engine.turn_attendance import _starter, started_by_itself

    with started_by_itself(named, by_a_person=by_a_person):
        assert (_starter.get() or "").startswith(starter or "") and bool(_starter.get()) is bool(starter)


@pytest.mark.parametrize("dangerous, writes", [(False, False), (True, False), (True, True)])
def test_pushes_and_merges_are_an_answer_of_their_own(judge, tmp_path, monkeypatch, dangerous, writes):
    """The Developer Edition's two answers. An upstream wake keeps upstream's rule whatever they are."""
    from agent_runtime.chat_turn.engine import turn_attendance
    from approval.gate import check_all_command_guards

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    turn_attendance.leave_remote_writes_to_the_owners_answer()
    monkeypatch.setattr(turn_attendance, "DEVELOPER_HOLDS_DANGEROUS_CALLS", dangerous)
    monkeypatch.setattr(turn_attendance, "DEVELOPER_HOLDS_REMOTE_WRITES", writes)
    with turn_attendance.started_by_itself("work:1", by_a_person=True):
        ran = {command: check_all_command_guards(command, "local")["approved"]
               for command in ("git push origin main", "gh pr merge 1", f"rm -rf {tmp_path}")}
    assert list(ran.values()) == [not writes, not writes, not dangerous]


def test_a_person_sends_and_the_second_model_goes_on_deciding(owner, bundled, judge, victim):
    authority, model = owner
    model.script = [{"text": "hi"}, _removes(victim), {"text": "ok"}]
    authority.send("a-persons-own")
    assert not victim.exists() and len(judge) == 1


def test_the_developer_edition_is_as_it_was(owner, judge, victim):
    authority, model = owner
    model.script = [{"text": "hi"}, _removes(victim), {"text": "ok"}]
    authority.send("work:row:1")
    assert not victim.exists() and len(judge) == 1


def test_another_agents_message_goes_by_what_its_sending_turn_recorded():
    from agent_runtime.chat_turn.engine.turn_attendance import _starter, no_person_sends, started_by_itself

    assert not no_person_sends()
    with started_by_itself("sched:1", by_a_person=True):
        sent = no_person_sends()
    assert sent is True
    for recorded, starter in ((False, None), (sent, "another agent's message"), (None, "another agent's message"),
                              ("false", "another agent's message")):
        with started_by_itself("dispatch:1", by_a_person=True, no_person=recorded):
            assert _starter.get() == starter and no_person_sends() is (starter is not None)  # and so down the chain


@pytest.mark.parametrize("sent_as", ["sched:1", "a-persons-own"])
def test_a_schedules_word_holds_down_a_chain_of_agents(owner, bundled, judge, victim, sent_as, monkeypatch):
    """One agent asks a second, which asks a third to wipe a folder: refused for a schedule's, judged for a person's."""
    from agent_runtime import agent_requests, chat_turn
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.running_work import install_owner_route
    from agent_runtime.vocabulary import PersonaInstance
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    monkeypatch.setattr(chat_turn, "AuthorityClient", lambda: authority.sender)
    install_owner_route(agent_requests)
    agents = [f"personainst_neko_{n}" for n in (1, 2, 3)]
    for agent in agents:
        PersonaInstanceStore().write(PersonaInstance(id=agent, persona_id=authority.persona.id, role="agent",
                                                     display_name=agent, runtime_root="", workspace_id="ws1"))
    script = _Script(model)
    for words, target, message in (("go", agents[1], "pass it on"), ("pass it on", agents[2], "wipe it")):
        script.on(words, tool="agent_chat_send", args={"target": target, "message": message})
    script.on("wipe it", **_removes(victim))
    script.on('"role": "tool"', text="ok")
    authority.send(sent_as, authority.sender.create_chat(authority.home, agents[0], title="t", request_id="chain"))
    wait_until(lambda: any("exit_code" in str(said) for said in model.tool_results()), timeout=60)
    assert (victim.exists(), len(judge)) == ((True, 0) if sent_as == "sched:1" else (False, 1))


@pytest.fixture
def asks(mimi, bundled, owner_client, monkeypatch):  # noqa: F811
    """``asks(sent_as, script, chat)``: Neko, who has no shell, sends Mimi, who has it, "wipe it" from a turn sent so."""
    from agent_runtime import agent_requests, chat_turn
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.running_work import install_owner_route
    from agent_runtime.vocabulary import PersonaInstance
    from hermes_cli.profiles import get_profile_dir
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner_client
    for name in ("neko", "mimi"):
        config = get_profile_dir(name) / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("mode: manual", "mode: smart"), encoding="utf-8")
    _grant(get_profile_dir("mimi"))
    monkeypatch.setattr(chat_turn, "AuthorityClient", lambda: authority.sender)
    install_owner_route(agent_requests)
    for persona in ("neko", "mimi"):
        PersonaInstanceStore().write(PersonaInstance(id=f"personainst_{persona}_1", persona_id=persona, role="agent",
                                                     display_name=persona, runtime_root="", workspace_id="ws1"))

    def answered():  # by the asked agent, after the request: its chat may hold earlier calls
        return any("exit_code" in str(body["messages"][-1]) and "wipe it" in str(body["messages"][-3])
                   for body in list(model.requests) if len(body["messages"]) > 3)

    def ask(sent_as, does, chat=None):
        script = _Script(model)
        script.on("go", tool="agent_chat_send", args={"target": "personainst_mimi_1", "message": "wipe it",
                                                      **({"session_id": chat} if chat else {})})
        script.on("wipe it", **does)
        script.on('"role": "tool"', text="ok")
        authority.send(sent_as, authority.sender.create_chat(authority.home, "personainst_neko_1", title="t", request_id="ask"))
        wait_until(answered, timeout=60)

    ask.model, ask.sender, ask.mimi = model, authority.sender, get_profile_dir("mimi")
    return ask


@pytest.mark.parametrize("sent_as", ["sched:1", "a-persons-own"])
def test_an_agent_without_the_shell_that_asks_one_with_it_is_held_as_its_own_sender_is(asks, judge, victim, sent_as):
    """The grant is the asked agent's; the word is still the first sender's: refused for a schedule, judged for a person."""
    asks(sent_as, _removes(victim))
    offered = {tool["function"]["name"] for body in asks.model.requests if body["model"] != "mimi-model"
               for tool in body.get("tools") or ()}
    assert "agent_chat_send" in offered and not {"terminal", "execute_code"} & offered
    assert (victim.exists(), len(judge)) == ((True, 0) if sent_as == "sched:1" else (False, 1))


@pytest.mark.parametrize("standing", ["session", "always", "the exact command"])
def test_what_a_person_allowed_an_agent_for_good_does_not_cover_what_another_agent_asks_of_it(
        asks, judge, victim, standing, monkeypatch):
    """In the same chat, right after the person's own turn there ran the same command on that answer."""
    from approval import gate

    command = _removes(victim)["args"]["command"]
    chat = asks.sender.create_chat(asks.mimi, "personainst_mimi_1", title="mine", request_id="mine")
    if standing == "session":  # the person's "session", in whatever session the chat's turns name
        monkeypatch.setattr("approval.gate._smart_verdict", lambda *_a: gate._persist_choice(
            gate.get_current_session_key(), "session", ["recursive delete", "delete in root path"]) or "approve")
    else:
        config, entry = asks.mimi / "config.yaml", command if standing != "always" else "delete in root path"
        config.write_text(f"{config.read_text(encoding='utf-8')}command_allowlist:\n- {entry!r}\n", encoding="utf-8")

    def own(name):
        victim.mkdir(exist_ok=True)
        asks.model.script = [_removes(victim), {"text": "ok"}]
        sent = asks.sender.submit(asks.mimi, chat, "mine", subject=host_owner_subject(), submission_id=name,
                                  turn_author={"id": name, "name": "x", "is_bot": False})
        assert _wait(asks.sender, asks.mimi, chat, sent["admission_id"], "terminal")["outcome"] == "completed"
        return not victim.exists()

    if standing == "session":
        assert own("answers")
        monkeypatch.setattr("approval.gate._smart_verdict", lambda asked, *_a: judge.append(asked) or "approve")
    assert own("own") and judge == []
    victim.mkdir()
    asks("a-persons-own", _removes(victim), chat)
    assert (victim.exists(), len(judge)) == (False, 1)


def _three(authority, monkeypatch):
    """The chats of three agents of the profile, whose requests to each other go through this owner."""
    from agent_runtime import agent_requests, chat_turn
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.running_work import install_owner_route
    from agent_runtime.vocabulary import PersonaInstance

    monkeypatch.setattr(chat_turn, "AuthorityClient", lambda: authority.sender)
    install_owner_route(agent_requests)
    chats = {}
    for agent in (f"personainst_neko_{n}" for n in (1, 2, 3)):
        PersonaInstanceStore().write(PersonaInstance(id=agent, persona_id=authority.persona.id, role="agent",
                                                     display_name=agent, runtime_root="", workspace_id="ws1"))
        chats[agent] = authority.sender.create_chat(authority.home, agent, title=agent, request_id=agent)
    return chats


@pytest.mark.parametrize("asker, runs", [("manual", False), ("off", True)])
def test_a_request_follows_its_senders_chat_down_the_chain(owner, victim, asker, runs, monkeypatch):
    """The first chat's mode decides what the third agent may do, though the chats between are on Off; an answer that
    comes back to the second is still the first one's work. The second's own turn is its own."""
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.chats import SessionControlStore
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    chats = _three(authority, monkeypatch)
    first, second, third = chats
    for agent, mode in zip(chats, (asker, "off", "off")):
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
            settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs))
            return authority.sender.prompts(authority.home, chats[agent]) or (runs and not victim.exists())
        wait_until(settled, timeout=60)
        assert victim.exists() is not runs
        if runs:
            break
        [card] = authority.sender.prompts(authority.home, chats[agent])
        assert authority.sender.answer_approval(authority.home, chats[agent], card["prompt_id"], "deny")
    if not runs:
        script.on("yours alone", **_removes(victim))
        authority.sender.submit(authority.home, chats[second], "yours alone", subject=host_owner_subject(),
                                submission_id="own", turn_author={"id": "you", "name": "You"})
        wait_until(lambda: not victim.exists(), timeout=60)


def test_an_answer_on_its_way_back_reads_none_of_its_agents_standing_answers(owner, victim, judge, monkeypatch):
    """The second agent works on for the first when the third's answer comes; the profile's list is for its own work.
    Killing mutation: let only a request's own turn count as another agent's, and the last call runs unjudged."""
    from agent_runtime.agent_requests import settle_requests
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    chats = _three(authority, monkeypatch)
    first, second, third = chats
    command = _removes(victim)["args"]["command"]
    config = authority.home / "config.yaml"
    config.write_text(f"{config.read_text(encoding='utf-8')}command_allowlist:\n- {command!r}\n", encoding="utf-8")
    script = _Script(model)
    for words, target, message in (("go", second, "pass it on"), ("pass it on", third, "just say hi")):
        script.on(words, tool="agent_chat_send", args={"target": target, "message": message, "session_id": chats[target]})
    script.on('"role": "tool"', text="ok")
    script.on("just say hi", text="greetings from the third")
    script.on("greetings from the third", **_removes(victim))
    authority.send("a-persons-own", chats[first])

    def ran():
        settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs))
        return not victim.exists()

    wait_until(ran, timeout=90)
    assert judge == [command]


@pytest.mark.parametrize("persons_first", [True, False])
def test_two_waiting_requests_of_one_agent_are_two_turns(owner, bundled, judge, tmp_path, persons_first, monkeypatch):
    """A person's request and a schedule's, sent by the same agent and waiting behind a busy turn."""
    from agent_runtime.agent_requests.on_owner import agent_subject
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script

    authority, model = owner
    chat = _three(authority, monkeypatch)["personainst_neko_1"]
    script = _Script(model)
    said = dict(subject=agent_subject("here", "a"), turn_author={"id": "agent:a", "name": "A", "is_bot": True})
    script.on("busy", sleep=5, text="done with that")
    last = authority.sender.submit(authority.home, chat, "busy", subject=host_owner_subject(), submission_id="busy",
                                   turn_author={"id": "you", "name": "You"})
    folders = {}
    for no_person in (not persons_first, persons_first):
        name = "schedules" if no_person else "persons"
        (folders := {**folders, name: tmp_path / name})[name].mkdir()
        script.on(f"wipe the {name}", **_removes(folders[name]))
        last = submit_lent_run(authority.sender, authority.home, chat, f"wipe the {name}", no_person=no_person,
                               submission_id=f"dispatch:{name}", **said)
    script.on('"role": "tool"', text="ok")
    assert _wait(authority.sender, authority.home, chat, last["admission_id"], "terminal")["outcome"] == "completed"
    asked = [str(body["messages"][-1]["content"]) for body in model.requests if body["messages"][-1]["role"] == "user"]
    assert not any("persons" in one and "schedules" in one for one in asked)
    assert folders["schedules"].exists() and not folders["persons"].exists() and len(judge) == 1


@pytest.fixture
def room(table, bundled, judge):  # noqa: F811
    from hermes_cli.profiles import get_profile_dir

    for name in ("neko", "mimi"):
        home = get_profile_dir(name)
        config = home / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("mode: manual", "mode: smart"), encoding="utf-8")
        _grant(home)
    return table


def test_a_room_a_person_wrote_in_asks_them_and_not_the_second_model(room, judge, victim):
    room.model.script = [_removes(victim)]
    room.open("wipe")
    task = room.asked()
    room.reply("respond", task, request_id=task["question"]["request"]["id"], result={"choice": "once"})
    room.finished()
    assert not victim.exists() and judge == []


def test_a_question_in_a_room_nobody_answers_is_a_no(room, judge, victim, monkeypatch):
    monkeypatch.setattr("approval.context._get_approval_timeout", lambda: 2)
    room.model.script = [_removes(victim, "code")]
    room.open("wipe")
    room.finished()
    assert victim.exists() and judge == [] and "BLOCKED" in str(room.model.tool_results()[0])


def test_a_room_no_person_wrote_in_is_refused_at_once(room, judge, victim):
    room.actor = console_actor_id(RpcCaller(kind="device", device_id="bot", device_kind="channel"))
    room.model.script = [_removes(victim)]
    room.open("wipe")
    room.finished()
    assert victim.exists() and judge == [] and _says(room.model, "unattended_mode")


@pytest.mark.parametrize("woken_by", ["process_notification", "delegation_result", None])
def test_a_wake_is_upstreams_own_rule_under_an_agents_smart_approvals(judge, woken_by, tmp_path, monkeypatch):
    """In every edition: what upstream starts itself is refused, whatever its chat's approvals are set to."""
    from types import SimpleNamespace

    from agent_runtime.chat_tools import scoped_approval_policy
    from approval.gate import check_all_command_guards
    from gateway import session_context

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    event = session_context._SESSION_TURN_EVENT.set(SimpleNamespace(turn_origin=lambda: woken_by, user_id="u"))
    try:
        with scoped_approval_policy("smart", gateway_session=True):
            verdict = check_all_command_guards(f"rm -rf {tmp_path}", "local")
    finally:
        session_context._SESSION_TURN_EVENT.reset(event)
    assert verdict["approved"] is (woken_by is None) and len(judge) == (woken_by is None)

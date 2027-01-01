"""While an agent replies on upstream's session authority, Hermes counts it as working: it is not retired and no
checkpoint is restored under it (row RT-FRONT-DOOR-HERMES-KNOWS-WHICH-AGENTS-ARE-WORKING-ON-THE-NEW-ROUTE).

The turn is a real one on a sessions-only gateway; the guards ask that gateway over its control socket."""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_authority_turn_requester import _owner
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_workspace_chat_export import _lines, _published, team  # noqa: F401  (fixture)
from tests.agent_runtime.event_rows import newest_events

_HARNESS = "plugin.eternia-harness."


pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def two_nekos(persona_turns):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import PersonaInstance

    store = PersonaInstanceStore()
    for name in ("one", "two"):
        store.write(PersonaInstance(id=f"personainst_neko_{name}", persona_id="neko", role="agent", display_name=name,
                                    runtime_root="", workspace_id="ws1"))
    return (*persona_turns[:2], store)


def _name_the_chats_agent(authority, session_id, instance_id):
    import sqlite3

    with sqlite3.connect(authority.home / "state.db", timeout=20) as db:
        db.execute("UPDATE sessions SET model_config=json_object('persona_instance_id', ?1, "
                   "'mission_chat_root_id', id) WHERE id=?2", (instance_id, session_id))


def test_an_agent_replying_on_the_session_owner_is_guarded_as_working(two_nekos):
    from agent_runtime.agents import PersonaInstanceRetireError
    from agent_runtime.chat_undo import restore_operator_checkpoint
    from agent_runtime.chat_history import OperatorConversationRefused

    authority, model, store = two_nekos
    restore = {"operation_id": "op" * 10, "selected_paths": ["a.txt"]}

    def replying(instance_id):
        """A turn waiting on the model, in a chat that names ``instance_id`` (None: names no agent), and what ends it."""
        release = threading.Event()
        model.requests.clear()
        model.script = [{"held": release, "text": "late"}]
        name = (lambda sid: _name_the_chats_agent(authority, sid, instance_id)) if instance_id else None
        turn = threading.Thread(target=authority.turn, kwargs={"before": name})
        turn.start()
        while not model.requests:
            time.sleep(0.02)
        return turn, release

    turn, release = replying("personainst_neko_one")
    # MUTATION: answer OwnerWork() from store.owner_work and every refusal here goes through.
    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")
    with pytest.raises(OperatorConversationRefused, match="workspace_busy"):
        restore_operator_checkpoint(restore)
    assert store.retire("personainst_neko_two")["persona_instance_id"] == "personainst_neko_two"  # the other is idle
    release.set()
    turn.join(60)

    turn, release = replying(None)  # a chat that names no agent holds every instance of its profile's agent
    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")
    release.set()
    turn.join(60)

    assert store.retire("personainst_neko_one")["persona_instance_id"] == "personainst_neko_one"


def test_an_owner_that_does_not_answer_counts_as_working(two_nekos, monkeypatch):
    from agent_runtime.agents import PersonaInstanceRetireError

    _authority, _model, store = two_nekos
    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked", lambda *a, **k: (None, True))

    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")


def test_a_message_sent_while_files_are_restored_waits_or_is_refused(two_nekos, monkeypatch, caplog):
    from agent_runtime import store
    from agent_runtime.turn_run.profile_runner import workdir

    workspace_writer_lock, at_the_lock = store.workspace_writer_lock, threading.Event()
    authority, model, _store = two_nekos
    turn = threading.Thread(target=authority.turn)
    with workspace_writer_lock():  # as another process's restore holds it
        monkeypatch.setattr(store, "workspace_writer_lock",
                            lambda **how: at_the_lock.set() or workspace_writer_lock(**how))
        turn.start()
        assert at_the_lock.wait(30)
        time.sleep(0.3)
        assert model.requests == []  # the agent reads no half-restored file
    turn.join(60)
    assert len(model.requests) == 1  # and then answers

    monkeypatch.setattr(workdir, "WRITER_WAIT_SECONDS", 0.5)
    with workspace_writer_lock():
        assert authority.turn().outcome == "failed"
    assert len(model.requests) == 1 and "Eternia is changing files right now" in caplog.text


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 1\n"], indirect=True)
def test_the_serve_hears_an_owners_turn_and_its_approval(two_nekos, tmp_path, monkeypatch):
    """The agent's light, the chat's listeners, an approvals watcher and the agent-turn webhook follow the turn."""
    # A loaded computer's owner is no silent one, whose running chats are told once more when it answers.
    monkeypatch.setattr("agent_runtime.store.session_owner._SHOWN_WITHIN_S", 10)
    from agent_runtime.agents import PersonaInstanceStore, readied_persona_ids
    from agent_runtime.chat_tools import ChatToolPermissionStore
    from agent_runtime.chats import add_chat_activity_listener
    from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
    from agent_runtime.serve import list_changes
    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.store import EventLog, event_rotation

    authority, model, _store = two_nekos
    authority.identity = _owner()  # a person's own message: it may use the right for one reply
    heard, watched, chat = [], [], []
    add_chat_activity_listener(lambda sid, change, agent: heard.append((
        sid, str(change), agent, bool(PersonaInstanceStore.agents_in_turn(PersonaInstanceStore().list_all())))))

    def name(session_id):
        chat.append(session_id)
        _name_the_chats_agent(authority, session_id, "personainst_neko_one")
        assert CHAT_APPROVAL_SUBSCRIPTIONS.register("watcher", watched.append, session_id)
        list_changes.follow_list_moves()
        ChatToolPermissionStore().set(
            persona_id="neko", session_id=session_id, mode="unbounded", reason="for the next reply", turns_remaining=1)

    def events(**params):
        reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "1", "method": "runtime.events.after",
                                          "params": params})
        return reply["result"]

    cursor, before = events()["next_cursor"], event_rotation.log_end_offset()
    model.script = [{"tool": "terminal", "args": {"command": f"rm -rf {tmp_path / 'victim'}"}},
                    {"text": "refused, so I stopped"}]
    try:
        assert authority.turn(before=name).outcome == "completed"
        wait_for(lambda: len(heard) >= 4, 20)
    finally:
        CHAT_APPROVAL_SUBSCRIPTIONS.unwatch("watcher", chat[0])

    # MUTATION: tell an ended turn as it is heard (no OwnerActivity.settle) and the last one still reads working.
    assert {(sid, agent) for sid, _change, agent, _working in heard} == {(chat[0], "personainst_neko_one")}
    changes = [change for _sid, change, _agent, _working in heard]
    assert changes[0] == "turn_started"  # a timed-out approval's settle may be told after the turn's end
    assert sorted(changes) == ["approvals_changed", "approvals_changed", "turn_ended", "turn_started"]
    # the agent reads working at the start's notice, idle at the end's
    assert heard[0][3] and not heard[changes.index("turn_ended")][3]
    assert [frame["params"] for frame in watched] == [{"session_id": chat[0]}] * 2
    # The right for one reply: given, and spent by the owner's own turn.
    levels = [event.payload for _offset, event in EventLog().iter_from_offset(before)
              if event is not None and event.payload.get("change_kind") == "permission_changed"]
    assert [(row["root_chat_session_id"], row["persona_instance_id"]) for row in levels] == [
        (chat[0], "personainst_neko_one")] * 2
    [ended] = events(cursor=cursor, types=["persona_chat.turn_ended"])["events"]
    assert {key: ended["payload"][key] for key in ("persona_instance_id", "root_chat_session_id", "state")} == {
        "persona_instance_id": "personainst_neko_one", "root_chat_session_id": chat[0], "state": "projected"}
    assert "session_owner" not in ended["payload"]
    assert "neko" in readied_persona_ids()  # its list row is checked from now on


@pytest.mark.parametrize("submission_id", ["msg-1", "mail:one"])  # an app's message; an id that is no plain word
def test_an_owners_turn_is_told_under_its_running_rows_id(two_nekos, submission_id):
    """A program that reads ``persona_chat.turn_*`` finds the turn it saw running, and why the provider refused it."""
    from agent_runtime.running_work import owner_turns

    authority, model, _store = two_nekos
    release = threading.Event()
    model.script = [{"held": release, "status": 402, "text": "insufficient credits"}]
    turn = threading.Thread(target=authority.turn, kwargs={"submission_id": submission_id})
    turn.start()
    wait_for(lambda: model.requests, 60)
    ((row,), _answered) = owner_turns()
    release.set()
    turn.join(60)

    started, ended = (event.payload for event in newest_events(50) if event.type.startswith("persona_chat.turn_"))
    assert [(said["turn_id"], said["client_message_id"]) for said in (started, ended)] == [
        (row.turn_id, submission_id)] * 2
    # MUTATION: leave the failure out of owner_turn_ended and only the state says something went wrong.
    assert (ended["state"], ended["refusal_class"]) == ("provider_refused", "provider_refused")
    assert ended["provider_refusal"] == {"failure_reason": "billing", "model": "test-model"}


def _ends(chat):
    return [event.payload for event in newest_events(80) if event.type == "persona_chat.turn_ended"
            and event.payload["root_chat_session_id"] == chat]


def _raise_before_the_policy(_turn_runner):
    raise RuntimeError("made up: before the agent's rules")


@pytest.mark.parametrize("why, refused, says", [
    ("no provider", "provider_unavailable", "fakeco"),
    ("no record", "turn_failed", "Something went wrong"),
    ("before the policy", "turn_failed", "Something went wrong"),
])
def test_a_turn_that_never_reached_its_model_ends_for_every_listener(two_nekos, monkeypatch, why, refused, says):
    """MUTATION: take ``told_when_it_ends`` off the owner's run of a message and all three wait in vain for an end."""
    from agent_runtime.agents import PersonaInstanceStore, add_instance_change_listener
    from agent_runtime.chats import add_chat_activity_listener
    from agent_runtime.serve import list_changes
    from agent_runtime.serve.socket.serve_workspace_subscriptions import LIST_SUBSCRIPTIONS, LIST_WATCH_KEY

    authority, model, _store = two_nekos
    if why == "no provider":
        (authority.home / "config.yaml").write_text("model:\n  provider: fakeco\n  default: m\n", encoding="utf-8")
    elif why == "before the policy":
        monkeypatch.setattr("agent_runtime.turn_run.authority_turn", _raise_before_the_policy)
    heard, lit = [], []
    add_chat_activity_listener(lambda sid, change, agent: heard.append((
        sid, str(change), agent, bool(PersonaInstanceStore.agents_in_turn(PersonaInstanceStore().list_all())))))
    add_instance_change_listener(lit.append)

    def name(session_id):
        _name_the_chats_agent(authority, session_id, "personainst_neko_one")
        assert LIST_SUBSCRIPTIONS.register("watcher", lambda _frame: None, LIST_WATCH_KEY)
        list_changes.follow_list_moves()

    try:
        turn = authority.turn(before=name, submission_id="work:row:9" if why == "no record" else "msg-7")
        wait_for(lambda: heard and lit, 20)
    finally:
        LIST_SUBSCRIPTIONS.unwatch("watcher", LIST_WATCH_KEY)
    assert turn.outcome == "failed" and model.requests == []
    assert heard == [(turn.session_id, "turn_ended", "personainst_neko_one", False)]  # idle when it is told
    assert lit == ["personainst_neko_one"]
    [ended] = _ends(turn.session_id)
    assert (ended["state"], ended["refusal_class"]) == ("failed", refused)
    assert says in str(turn.events) and says not in str(ended)  # its chat says it in words, the event only as a code


def test_a_turn_that_reached_the_model_ends_once(two_nekos):
    """The hooks around the model told it; the end of the whole message adds none."""
    authority, model, _store = two_nekos
    model.script = [{"text": "fine"}]
    answered = authority.turn()
    model.script = [{"status": 402, "text": "insufficient credits"}]
    refused = authority.turn()

    assert (answered.outcome, refused.outcome) == ("completed", "failed")
    assert [end["state"] for turn in (answered, refused) for end in _ends(turn.session_id)] == [
        "projected", "provider_refused"]


def test_a_chat_whose_agent_asked_reads_as_waiting_until_answered(two_nekos, monkeypatch):
    """A question of before the switch waits for nobody."""
    from agent_runtime.turn_requests import open_clarify_tickets
    from agent_runtime.turn_requests import authority_client
    from agent_runtime.chat_history.live_chats import live_chats
    from tests.agent_runtime.chat_seed import ask

    authority, model, _store = two_nekos
    client = authority_client.AuthorityClient(authority.held["runner"], authority.loop)  # this owner opens no socket to dial
    monkeypatch.setattr(authority_client, "AuthorityClient", lambda: client)
    model.script = [{"tool": "clarify", "args": {"questions": [{"question": "Which?", "choices": ["a", "b"]}]}},
                    {"text": "ok"}]
    turn = threading.Thread(target=authority.turn, kwargs={
        "before": lambda sid: _name_the_chats_agent(authority, sid, "personainst_neko_one")})
    turn.start()
    waiting = wait_for(lambda: live_chats().waiting, 60)
    # MUTATION: leave _owner_tickets out of open_clarify_tickets and the chat never says it waits.
    [(chat, token)] = waiting.items()
    assert chat in live_chats().owner_running
    ask(chat, "An old one?", instance_id="personainst_neko_one")
    assert live_chats().waiting == {chat: token}

    async def answer():
        rpc, _transport = await authority.client()
        [prompt] = (await rpc("session.resume", session_id=chat))["prompts"]
        assert prompt["prompt_id"] == token
        await rpc("clarify.respond", session_id=chat, prompt_id=token, answer="a",
                  execution_generation=prompt["execution_generation"])

    authority.run(answer())
    assert not live_chats().waiting
    turn.join(60)

    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked", lambda *a, **k: (None, True))
    with pytest.raises(OSError):  # an owner that does not answer is not "no question open"
        open_clarify_tickets(strict=True)


def test_a_turn_whose_owner_died_ends_for_its_listeners(monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    from agent_runtime.chats import FROM_OWNER, add_chat_activity_listener
    from agent_runtime.running_work.running import owner_running
    from agent_runtime.serve.socket import owner_activity
    from agent_runtime.store import OwnerChat, OwnerWork

    def running(*chats):
        return OwnerWork(tuple(OwnerChat("neko", Path("/nowhere"), chat) for chat in chats))

    monkeypatch.setattr(owner_activity, "LOOK_SECONDS", 0.0)
    work, told = [running("before")], []
    monkeypatch.setattr(owner_running, "owner_work", lambda: work[0])
    add_chat_activity_listener(lambda sid, change, _agent: told.append((sid, str(change))))
    follower = owner_activity.OwnerActivity()

    def look(answer):
        work[0] = answer
        told.clear()
        follower.settle()
        return sorted(told)

    assert look(running("before")) == []  # it replied when this follower started
    follower.hear(SimpleNamespace(type="persona_chat.turn_started",
                                  payload={FROM_OWNER: True, "root_chat_session_id": "heard"}))
    assert look(running("before")) == []  # logged as begun, not named by the owner yet
    assert look(running("before", "heard")) == []
    assert look(OwnerWork(answered=False)) == look(OwnerWork(answered=False)) == []  # silent is not dead
    assert look(OwnerWork()) == []
    assert look(OwnerWork()) == [("before", "turn_ended"), ("heard", "turn_ended")]
    assert look(OwnerWork()) == []


def test_an_unattended_question_waits_until_the_person_moves_on(persona_turns, monkeypatch):  # noqa: F811
    """A schedule's or Work's turn asks nobody live: its chat waits like one whose agent asks now, until somebody writes
    in it or the person writes in the agent's current chat."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.turn_requests import authority_client
    from agent_runtime.turn_requests.run_record import run_record_path
    from agent_runtime.chat_history.live_chats import live_chats
    from tests.agent_runtime.test_authority_given import _chat, _seat

    authority, model, persona = persona_turns
    client = authority_client.AuthorityClient(authority.held["runner"], authority.loop)
    monkeypatch.setattr(authority_client, "AuthorityClient", lambda: client)
    agent = _seat(persona, None)
    asking, current = _chat(authority, agent), _chat(authority, agent)

    def ask(number):
        record = run_record_path(f"sched:{number}")
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"submission_id": f"sched:{number}", "unattended": True}), encoding="utf-8")
        model.script = [{"tool": "clarify", "args": {"questions": [{"question": "Which?", "choices": ["a", "b"]}]}},
                        {"text": "Which?"}]
        assert authority.turn(session_id=asking, submission_id=f"sched:{number}").outcome == "completed"
        assert live_chats().waiting == {asking: f"sched:{number}"}

    ask(1)
    authority.turn("b", session_id=asking)
    assert not live_chats().waiting
    ask(2)
    PersonaInstanceStore().patch_fields(agent, default_chat_session_id=current)
    assert live_chats().waiting
    authority.turn("something else", session_id=current)
    assert not live_chats().waiting


def test_an_unattended_question_can_be_skipped(persona_turns):  # noqa: F811
    """Its chat waits no more on any device, nothing is sent, and the agent's next turn is told not to wait for it."""
    from agent_runtime.chat_history.live_chats import live_chats
    from agent_runtime.turn_requests.run_record import run_record_path
    from tests.agent_runtime.test_authority_given import _chat, _seat

    authority, model, persona = persona_turns
    chat = _chat(authority, _seat(persona, None))
    record = run_record_path("sched:1")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"submission_id": "sched:1", "unattended": True}), encoding="utf-8")
    model.script = [{"tool": "clarify", "args": {"questions": [{"question": "Which?", "choices": ["a", "b"]}]}},
                    {"text": "Which?"}]
    authority.turn(session_id=chat, submission_id="sched:1")
    assert live_chats().waiting[chat] == "sched:1"
    asked = len(model.requests)

    async def skipped():
        rpc, viewer = await authority.client()
        await rpc("session.resume", session_id=chat)
        before = (await rpc(_HARNESS + "turn_facts", session_id=chat))["facts"]
        answers = [(await rpc(_HARNESS + "question.skip", session_id=chat, submission_id=named))["status"]
                   for named in ("sched:0", "sched:1", "sched:1")]
        after = (await rpc(_HARNESS + "turn_facts", session_id=chat))["facts"]
        told = [frame["params"]["payload"] for frame in viewer.events
                if frame.get("params", {}).get("type") == _HARNESS + "turn.facts"]
        return before, answers, after, told

    [before], answers, [after], told = authority.run(skipped())
    assert before["question_waits"] is True and before["clarify_request"]["question"] == "Which?"
    # MUTATION: write the skip each time it is asked and the third answer is "skipped" again.
    assert answers == ["already_resolved", "skipped", "already_resolved"]
    assert after == {**before, "question_waits": False} and told[-1] == after
    assert chat not in live_chats().waiting and len(model.requests) == asked  # no message, no turn
    assert [event.payload["question_id"] for event in newest_events(20)
            if event.type == "persona_chat.question_settled"] == ["sched:1"]  # the lists' own notice

    def says_so(body):
        return "skipped" in json.dumps([row for row in body["messages"] if row["role"] == "user"][-1])

    authority.turn("something else", session_id=chat)
    authority.turn("and then", session_id=chat)
    # MUTATION: leave ``skipped_question_note`` out of the turn and the first is not told; ask for it always, both are.
    assert [says_so(body) for body in model.requests[asked:]] == [True, False]


def test_a_shared_chat_goes_on_updating_the_workspace(two_nekos, team):  # noqa: F811
    from contextlib import closing

    from agent_runtime.shared_chats import workspace_chat_export as export
    from tests._downstream.state_db_scope import open_test_store

    authority, model, _store = two_nekos
    chat = authority.turn("first").session_id
    with closing(open_test_store(db_path=authority.home / "state.db")) as db:
        export.share_workspace_chat(team["ws"], chat, True, session_db=db)
    model.script = [{"text": "the second reply"}]
    authority.turn("second", session_id=chat)

    wait_for(lambda: (export.load_cursor(team["ws"], chat) or {}).get("seq", 0) >= 4, 30)
    folder = _published(team["remote"], team["tmp"], "peer").parent / chat
    assert [line["content"] for line in _lines(folder)] == ["first", "done", "second", "the second reply"]


@contextmanager
def _a_replying_chat(two_nekos, monkeypatch):
    """``(chat, its agent)`` while the chat's reply runs; the reply is over once this ends."""
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    authority, model, store = two_nekos
    holder, chat, release = store.get("personainst_neko_one"), [], threading.Event()

    def named(session_id):
        chat.append(session_id)
        _name_the_chats_agent(authority, session_id, holder.id)

    model.script = [{"held": release, "text": "late"}]
    turn = threading.Thread(target=authority.turn, kwargs={"before": named})
    turn.start()
    while not model.requests:
        time.sleep(0.02)
    yield chat[0], holder
    release.set()
    turn.join(60)


def test_a_chat_replying_on_the_session_owner_is_not_changed_under_its_reply(two_nekos, monkeypatch):
    from agent_runtime.chat_undo.operator_history import require_history_idle
    from agent_runtime.chat_verbs.operator_session_models import require_idle
    from agent_runtime.chat_history import OperatorConversationRefused

    with _a_replying_chat(two_nekos, monkeypatch) as (chat, holder):
        guards = (lambda: require_history_idle({"session_id": chat, "persona_id": "neko", "persona_instance_id": holder.id}),
                  lambda: require_idle(chat))
        # MUTATION: answer False from store.owner_runs_chat and both go through.
        for guard in guards:
            with pytest.raises(OperatorConversationRefused, match="conversation_busy"):
                guard()
    for guard in guards:
        guard()


def test_a_chat_replying_on_the_session_owner_is_not_moved_to_another_agent(two_nekos, monkeypatch):
    from contextlib import closing

    from agent_runtime.chats import PersonaChatBusyError
    from agent_runtime.chat_binding import move_chat
    from tests._downstream.state_db_scope import open_test_store

    def move():
        with closing(open_test_store(db_path=two_nekos[0].home / "state.db")) as db:
            return move_chat(session_db=db, session_id=chat, to_instance_id="personainst_neko_two").instance.id

    with _a_replying_chat(two_nekos, monkeypatch) as (chat, _holder):
        # MUTATION: answer False from store.owner_runs_chat and the chat lands on the other agent's instance.
        with pytest.raises(PersonaChatBusyError):
            move()
    from agent_runtime.agents.identity.persona_assignments import in_turn
    from agent_runtime.store import OwnerChat, OwnerWork

    _authority, _model, store = two_nekos
    monkeypatch.setattr(in_turn, "owner_work", lambda: OwnerWork((OwnerChat("default", two_nekos[0].home, chat),)))
    offered = lambda: [store.turn_in_flight(store.get(f"personainst_neko_{name}"), offered=True) for name in ("one", "two")]
    assert offered() == [True, False]
    assert move() == "personainst_neko_two"
    assert offered() == [False, True]


def test_what_the_old_engine_left_open_holds_nothing_on_the_session_owner(two_nekos, monkeypatch):
    """A turn it died in and a question it asked: only the chat's next turn of that engine closed either, and none comes
    any more."""
    from tests.agent_runtime.chat_seed import ask, old_turn
    from agent_runtime.chat_undo.operator_history import require_history_idle
    from agent_runtime.chat_verbs.operator_session_models import require_idle
    from agent_runtime.chat_history import OperatorConversationRefused

    _authority, _model, store = two_nekos
    agent, chat = store.get("personainst_neko_one"), "persona_chat_personainst_neko_one_0123456789ab"
    old_turn(f"{chat}cd", "died", state="executing", ended_at=None, persona_instance_id=agent.id, persona_id="neko")
    ask(chat, "Which?", instance_id=agent.id)

    def held():
        yield store.turn_in_flight(agent)
        yield agent.id in store.agents_in_turn([agent])
        for guard in (lambda: require_idle(chat), lambda: require_history_idle(
                {"session_id": chat, "persona_id": "neko", "persona_instance_id": agent.id})):
            try:
                guard()
                yield False
            except OperatorConversationRefused as refused:
                yield refused.reason == "conversation_busy"

    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    assert list(held()) == [False] * 4

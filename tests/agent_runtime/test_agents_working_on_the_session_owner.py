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
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_workspace_chat_export import _lines, _published, team  # noqa: F401  (fixture)


pytestmark = pytest.mark.timeout(240)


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
    from agent_runtime.chats import OperatorConversationRefused

    authority, model, store = two_nekos
    restore = {"operation_id": "op" * 10, "selected_paths": ["a.txt"]}

    def replying(instance_id):
        """A turn waiting on the model, in a chat that names ``instance_id`` (None: names no agent)."""
        model.requests.clear()
        model.script = [{"sleep": 4, "text": "late"}]
        name = (lambda sid: _name_the_chats_agent(authority, sid, instance_id)) if instance_id else None
        turn = threading.Thread(target=authority.turn, kwargs={"before": name})
        turn.start()
        while not model.requests:
            time.sleep(0.02)
        return turn

    turn = replying("personainst_neko_one")
    # MUTATION: answer OwnerWork() from store.owner_work and every refusal here goes through.
    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")
    with pytest.raises(OperatorConversationRefused, match="workspace_busy"):
        restore_operator_checkpoint(restore)
    assert store.retire("personainst_neko_two")["persona_instance_id"] == "personainst_neko_two"  # the other is idle
    turn.join(60)

    turn = replying(None)  # a chat that names no agent holds every instance of its profile's agent
    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")
    turn.join(60)

    assert store.retire("personainst_neko_one")["persona_instance_id"] == "personainst_neko_one"


def test_an_owner_that_does_not_answer_counts_as_working(two_nekos, monkeypatch):
    from agent_runtime.agents import PersonaInstanceRetireError

    _authority, _model, store = two_nekos
    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked", lambda *a, **k: (None, True))

    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")


def test_a_message_sent_while_files_are_restored_waits_or_is_refused(two_nekos, monkeypatch, caplog):
    from agent_runtime.chat_turn.engine.profile_runner import workdir
    from agent_runtime.store import workspace_writer_lock

    authority, model, _store = two_nekos
    turn = threading.Thread(target=authority.turn)
    with workspace_writer_lock():  # as another process's restore holds it
        turn.start()
        time.sleep(3)
        assert model.requests == []  # the agent reads no half-restored file
    turn.join(60)
    assert len(model.requests) == 1  # and then answers

    monkeypatch.setattr(workdir, "WRITER_WAIT_SECONDS", 0.5)
    with workspace_writer_lock():
        assert authority.turn().outcome == "failed"
    assert len(model.requests) == 1 and "Eternia is changing files right now" in caplog.text


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 1\n"], indirect=True)
def test_the_serve_hears_an_owners_turn_and_its_approval(two_nekos, tmp_path):
    """The agent's light, the chat's listeners, an approvals watcher and the agent-turn webhook follow the turn."""
    from agent_runtime.agents import PersonaInstanceStore, readied_persona_ids
    from agent_runtime.chats import add_chat_activity_listener
    from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
    from agent_runtime.serve import list_changes, serve_rpc

    authority, model, _store = two_nekos
    heard, watched, chat = [], [], []
    add_chat_activity_listener(lambda sid, change, agent: heard.append((
        sid, str(change), agent, bool(PersonaInstanceStore.agents_in_turn(PersonaInstanceStore().list_all())))))

    def name(session_id):
        chat.append(session_id)
        _name_the_chats_agent(authority, session_id, "personainst_neko_one")
        assert CHAT_APPROVAL_SUBSCRIPTIONS.register("watcher", watched.append, session_id)
        list_changes.follow_chat_moves()

    def events(**params):
        reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "1", "method": "runtime.events.after",
                                          "params": params})
        return reply["result"]

    cursor = events()["next_cursor"]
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
    [ended] = events(cursor=cursor, types=["persona_chat.turn_ended"])["events"]
    assert {key: ended["payload"][key] for key in ("persona_instance_id", "root_chat_session_id", "state")} == {
        "persona_instance_id": "personainst_neko_one", "root_chat_session_id": chat[0], "state": "projected"}
    assert "session_owner" not in ended["payload"]
    assert "neko" in readied_persona_ids()  # its list row is checked from now on


@pytest.mark.parametrize("submission_id", ["msg-1", "mail:one"])  # an app's message; an id that is no plain word
def test_an_owners_turn_is_told_under_its_running_rows_id(two_nekos, submission_id):
    """A program that reads ``persona_chat.turn_*`` finds the turn it saw running, and why the provider refused it."""
    from agent_runtime.running_work import owner_turns
    from agent_runtime.store import EventLog

    authority, model, _store = two_nekos
    model.script = [{"sleep": 4, "status": 402, "text": "insufficient credits"}]
    turn = threading.Thread(target=authority.turn, kwargs={"submission_id": submission_id})
    turn.start()
    wait_for(lambda: model.requests, 60)
    ((row,), _answered) = owner_turns()
    turn.join(60)

    started, ended = (event.payload for event in EventLog().tail(50) if event.type.startswith("persona_chat.turn_"))
    assert [(said["turn_id"], said["client_message_id"]) for said in (started, ended)] == [
        (row.turn_id, submission_id)] * 2
    # MUTATION: leave the failure out of owner_turn_ended and only the state says something went wrong.
    assert (ended["state"], ended["refusal_class"]) == ("provider_refused", "provider_refused")
    assert ended["provider_refusal"] == {"failure_reason": "billing", "model": "test-model"}
    assert "refused this turn (billing)" in ended["fix_hint"]


def test_a_chat_whose_agent_asked_reads_as_waiting_until_answered(two_nekos, monkeypatch):
    """And its workspace card, by the conversation's own read; a question of before the switch waits for nobody."""
    from agent_runtime.chat_turn import open_clarify_tickets
    from agent_runtime.chat_turn.engine import authority_client
    from agent_runtime.chats.sessions.persona_chat_history.summary import live_chats
    from agent_runtime.install_roots import ensure_install_identity, roots
    from tests.agent_runtime.chat_seed import ask, call

    install = ensure_install_identity(roots.store_root()).install_id

    def address(chat):
        return {"install_id": install, "workspace_id": "ws1", "persona_id": "neko",
                "persona_instance_id": "personainst_neko_one", "session_id": chat}

    def refusal(chat):
        return call("read", address(chat))["error"]["data"]["reason"]

    def card(chat):
        read = call("read", address(chat))["result"]
        return len(read["active_turns"]), read["clarify"]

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
    monkeypatch.delenv("HERMES_SESSION_OWNER_CHATS", raising=False)
    old = ask(chat, "An old one?", instance_id="personainst_neko_one")
    assert card(chat)[1]["clarify_token"] == old  # the old engine's own answers
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    assert live_chats().waiting == {chat: token}
    assert card(chat) == (1, {"clarify_token": token, "question": "Which?", "choices": ["a (Recommended)", "b"]})
    with monkeypatch.context() as unread:  # it says that a chat waits, and not what for
        unread.setattr(client, "prompts", lambda *_: (_ for _ in ()).throw(ConnectionError()))
        assert refusal(chat) == "session_owner_silent"

    async def answer():
        rpc, _transport = await authority.client()
        [prompt] = (await rpc("session.resume", session_id=chat))["prompts"]
        assert prompt["prompt_id"] == token
        await rpc("clarify.respond", session_id=chat, prompt_id=token, answer="a",
                  execution_generation=prompt["execution_generation"])

    authority.run(answer())
    assert not live_chats().waiting
    turn.join(60)
    wait_for(lambda: card(chat) == (0, None), 20)

    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked", lambda *a, **k: (None, True))
    with pytest.raises(OSError):  # an owner that does not answer is not "no question open"
        open_clarify_tickets(strict=True)
    from agent_runtime.chats.sessions.suggestion_context import suggestion_context

    assert refusal(chat) == "session_owner_silent"
    assert suggestion_context(address(chat))["reason"] == "context_unavailable"


def test_only_a_dead_owners_reply_ends(start_owner, persona_turns, monkeypatch):  # noqa: F811
    """An owner in a process of its own, stopped in the middle of a reply, then killed and never started again."""
    import signal
    import uuid

    from agent_runtime.chat_turn import AuthorityClient
    from agent_runtime.chats import add_chat_activity_listener
    from agent_runtime.serve.socket import owner_activity
    from agent_runtime.store import OwnerWork, owner_work
    from gateway.owner_identity import host_owner_subject
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.test_authority_client import WORK, _answered

    held, model, _persona = persona_turns
    agent, owner, client = mint_instance("neko").id, start_owner(), AuthorityClient()
    chat = _answered(lambda: client.create_chat(held.home, agent, title="t", request_id="t", client_scope=None))
    model.script = [{"sleep": 120, "text": "late"}]
    client.submit(held.home, chat, "go", subject=host_owner_subject(), submission_id=uuid.uuid4().hex, turn_author=WORK)
    wait_for(lambda: owner_work().chats, 60)
    monkeypatch.setattr(owner_activity, "LOOK_SECONDS", 0.0)
    told, follower = [], owner_activity.OwnerActivity()
    add_chat_activity_listener(lambda sid, change, about: told.append((sid, str(change), about)))
    follower.settle()  # it finds the reply running

    owner.send_signal(signal.SIGSTOP)  # alive, and as slow as can be
    # MUTATION: read an owner that does not answer as one that runs nothing and this reply ends while it goes on.
    assert not owner_work().answered
    for _ in range(3):
        follower.settle()
    assert told == []
    owner.send_signal(signal.SIGCONT)
    wait_for(lambda: owner_work().chats, 30)

    owner.kill()
    owner.wait()
    assert wait_for(lambda: (work := owner_work()).answered and work, 30) == OwnerWork()  # none runs, not "no answer"
    for _ in range(2):
        follower.settle()
    assert told == [(chat, "turn_ended", agent)]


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
    from agent_runtime.chat_turn.engine import authority_client
    from agent_runtime.chat_turn.engine.run_record import run_record_path
    from agent_runtime.chats.sessions.persona_chat_history.summary import live_chats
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
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority, model, store = two_nekos
    holder, chat = store.get("personainst_neko_one"), []

    def named(session_id):
        chat.append(session_id)
        _name_the_chats_agent(authority, session_id, holder.id)

    model.script = [{"sleep": 6, "text": "late"}]
    turn = threading.Thread(target=authority.turn, kwargs={"before": named})
    turn.start()
    while not model.requests:
        time.sleep(0.02)
    yield chat[0], holder
    turn.join(60)


def test_a_chat_replying_on_the_session_owner_is_not_changed_under_its_reply(two_nekos, monkeypatch):
    from agent_runtime.chat_undo.operator_history import require_history_idle
    from agent_runtime.chat_verbs.operator_session_models import _require_idle
    from agent_runtime.chats import OperatorConversationRefused

    with _a_replying_chat(two_nekos, monkeypatch) as (chat, holder):
        guards = (lambda: require_history_idle({"session_id": chat, "persona_id": "neko", "persona_instance_id": holder.id}),
                  lambda: _require_idle(chat))
        # MUTATION: answer False from store.owner_runs_chat and both go through.
        for guard in guards:
            with pytest.raises(OperatorConversationRefused, match="conversation_busy"):
                guard()
    for guard in guards:
        guard()


def test_a_chat_replying_on_the_session_owner_is_not_moved_to_another_agent(two_nekos, monkeypatch):
    from contextlib import closing
    from types import SimpleNamespace

    from agent_runtime.chats import PersonaChatBusyError, move_chat
    from agent_runtime.chats.sessions.open_chat import _move_off_a_busy_holder
    from tests._downstream.state_db_scope import open_test_store

    def move():
        with closing(open_test_store(db_path=two_nekos[0].home / "state.db")) as db:
            return move_chat(session_db=db, session_id=chat, to_instance_id="personainst_neko_two").instance.id

    with _a_replying_chat(two_nekos, monkeypatch) as (chat, holder):
        # MUTATION: answer False from store.owner_runs_chat and the open lands on the other agent's instance.
        assert _move_off_a_busy_holder(SimpleNamespace(session_id=chat, idempotency_key="open", client_scope=None),
                                       None, holder, "neko") is None
        with pytest.raises(PersonaChatBusyError):
            move()
    assert move() == "personainst_neko_two"


def test_what_the_old_engine_left_open_holds_nothing_on_the_session_owner(two_nekos, monkeypatch):
    """A turn it died in and a question it asked: only the chat's next turn of that engine closed either, and none comes
    any more."""
    from agent_runtime.chat_turn.engine.mission_chat_turns.journal import persist_mission_chat_turn
    from agent_runtime.chat_undo.operator_history import require_history_idle
    from agent_runtime.chat_verbs.operator_session_models import _require_idle
    from agent_runtime.chats import OperatorConversationRefused

    _authority, _model, store = two_nekos
    agent, chat = store.get("personainst_neko_one"), "persona_chat_personainst_neko_one_0123456789ab"
    record = dict(turn_id="t1", elements=[], write_ahead=True)
    names = {"persona_instance_id": agent.id, "persona_id": "neko"}
    persist_mission_chat_turn(session_id=f"{chat}cd", client_message_id="died", state="executing", metadata=names, **record)
    persist_mission_chat_turn(session_id=chat, client_message_id="asked", state="executing", metadata=names, **record)
    persist_mission_chat_turn(session_id=chat, client_message_id="asked", turn_id="t1", elements=[], state="projected",
                              metadata={**names, "auxiliary_result": {"clarify": {"question": "Which?", "choices": []}}})

    def held():
        yield store.turn_in_flight(agent)
        yield agent.id in store.agents_in_turn([agent])
        for guard in (lambda: _require_idle(chat), lambda: require_history_idle(
                {"session_id": chat, "persona_id": "neko", "persona_instance_id": agent.id})):
            try:
                guard()
                yield False
            except OperatorConversationRefused as refused:
                yield refused.reason == "conversation_busy"

    monkeypatch.delenv("HERMES_SESSION_OWNER_CHATS", raising=False)
    assert list(held()) == [True] * 4
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    assert list(held()) == [False] * 4

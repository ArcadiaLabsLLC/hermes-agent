"""The serve's own chat verbs on a chat made on upstream's session authority: its account is answered, another account
is refused on every read and write, another agent cannot address it, and a chat no store holds is refused to everyone.
A real authority makes and stamps the chat and runs its turn; the verbs are driven through ``serve_rpc.handle_request``.
"""

from __future__ import annotations

import dataclasses
import os
import threading
import uuid

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.upstream_doors import transcript_rows
from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import own_owner, persona_turns, shared_owner  # noqa: F401  (fixtures)

MINE, OTHER = "a" * 64, "b" * 64
CONVERSATION = "runtime.operator.conversation."
SPOKEN = "plugin.eternia-harness.spoken_sentence"


def _call(method, **params):
    late = []
    context = RpcContext(caller=LOCAL_CONSOLE, spawn_reply=lambda reply: late.append(reply()) or True)
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
    return late[0] if late else reply


def _reason(reply):
    return ((reply.get("error") or {}).get("data") or {}).get("reason")


@pytest.fixture
def chat(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """The operator verbs' address of a stamped new chat with one turn that declared a picture, account
    :data:`MINE`'s."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.install_roots import ensure_install_identity, roots
    from tests.agent_runtime.office_seed import seed_workspace_record
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    seed_workspace_record("ws")
    seat = mint_instance("neko")
    seat.workspace_id = "ws"
    PersonaInstanceStore().write(seat)
    picture = tmp_path / "shot.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 40)
    model.script = [{"text": f"Here it is.\nMEDIA:{picture}"}]

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=seat.id,
                  client_scope=MINE)

    session_id = authority.turn("hello there", before=stamp).session_id
    return {"install_id": ensure_install_identity(roots.store_root()).install_id, "workspace_id": "ws",
            "persona_id": "neko", "persona_instance_id": seat.id, "session_id": session_id}


@pytest.mark.timeout(90)  # a real gateway start and a turn
def test_a_new_chat_answers_its_account_and_refuses_every_other(persona_turns, chat, monkeypatch):  # noqa: F811
    from tests.agent_runtime.persona_instance_mint import mint_instance

    session = {"session_id": chat["session_id"]}
    verbs = [(CONVERSATION + "controls", chat), (CONVERSATION + "permissions", chat),
             (CONVERSATION + "approvals", chat), (CONVERSATION + "history.pending", chat),
             (CONVERSATION + "redo.available", chat), (CONVERSATION + "subagents.settings", chat),
             ("runtime.persona.chat.rule.set", {**session, "text": "Answer in French.", "expected_revision": 0}),
             ("runtime.chat.goal.set", {**session, "goal": "ship it"}), ("runtime.chat.goal.status", session),
             ("runtime.persona.chat.get", session)]
    for method, params in verbs:
        # MUTATION: skip ``ChatRecord.require_owner`` and every row here answers the other account.
        assert _reason(_call(method, **params, client_scope=OTHER)) in (
            "conversation_owner_changed", "session_not_found"), method
        assert "result" in (reply := _call(method, **params, client_scope=MINE)), (method, reply)
        gone = {**params, "session_id": "local-gone"}
        assert _reason(_call(method, **gone, client_scope=MINE)) in ("session_not_found", "not_found"), method

    # The rule and the goal were written where the chat is, so its reads and its missions find them.
    assert _call(CONVERSATION + "controls", **chat, client_scope=MINE)["result"]["standing_rule"]["text"] \
        == "Answer in French."
    lists = [("runtime.mission.list", {"install_id": chat["install_id"]}, "items"),
             (CONVERSATION + "list", {"install_id": chat["install_id"]}, "conversations"),
             ("runtime.media.index", {}, "artifacts")]
    for method, params, rows in lists:
        mine = _call(method, **params, client_scope=MINE)["result"][rows]
        assert len([row for row in mine if row.get("kind") != "context_file"]) == 1, method  # its agent's files open too
        assert _call(method, **params, client_scope=OTHER)["result"][rows] == [], method

    # MUTATION: skip the holder check in ``exact_operator_target`` and the other agent is answered.
    other = {**chat, "persona_instance_id": mint_instance("dev").id, "persona_id": "dev", "workspace_id": None}
    assert _reason(_call(CONVERSATION + "controls", **other, client_scope=MINE)) == "foreign_session"

    async def branch():
        rpc, _ = await persona_turns[0].client()
        at = await rpc("session.resume", session_id=chat["session_id"])
        return (await rpc("session.mutate", session_id=chat["session_id"], request_id=uuid.uuid4().hex, payload={},
                          operation="branch", expected_revision=at["revision"],
                          expected_generation=at["execution_generation"]))["branched_session_id"]

    # Upstream's branch records no owner of its own. MUTATION: read its row by ``session_record_row`` and it is lost.
    branched = persona_turns[0].run(branch())
    for method, params in ((CONVERSATION + "controls", {**chat, "session_id": branched}),
                           ("runtime.persona.chat.get", {"session_id": branched})):
        assert "result" in _call(method, **params, client_scope=MINE), method
        assert _reason(_call(method, **params, client_scope=OTHER)) in (
            "conversation_owner_changed", "session_not_found"), method


@pytest.mark.timeout(90)  # a real gateway start and three turns
@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 60\n"], indirect=True)
def test_a_turn_the_session_owner_runs_is_running_work_its_account_sees_and_stops(
        persona_turns, chat, monkeypatch, tmp_path):  # noqa: F811
    from agent_runtime import turn_requests
    from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, TIER_CONSOLE, RpcCaller
    from tests.agent_runtime.test_device_chat_link import _pair

    authority, model, _persona = persona_turns
    client = turn_requests.AuthorityClient(authority.held["runner"], authority.loop)  # no socket to dial here
    monkeypatch.setattr(turn_requests, "AuthorityClient", lambda: client, raising=False)
    callers = {scope: RpcCaller(kind=CALLER_DEVICE, device_id=_pair(scope).device_id, device_tier=TIER_CONSOLE,
                                device_kind=DEVICE_KIND_DEVICE, transport="gateway") for scope in (MINE, OTHER)}

    def ask(method, caller=LOCAL_CONSOLE, **params):
        late = []
        context = RpcContext(caller=caller, spawn_reply=lambda reply: late.append(reply()) or True)
        reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
        return late[0] if late else reply

    def rows(caller=LOCAL_CONSOLE, verb="list"):
        answer = ask("runtime.work.running." + verb, caller)["result"]
        shown = [row for row in answer["items" if verb == "list" else "rows"] if row["kind"] == "chat_turn"]
        assert answer["counts"]["total"] == len(shown) and answer["sources"]["chat_turn"]["status"] == "ok"
        assert verb != "list" or answer["completeness"]["considered"] == len(shown)
        return [row for row in shown if not row.get("finished_at")]  # a turn that ended stays listed for a while

    def running(script, until):
        model.requests.clear()
        model.script = script
        turn = threading.Thread(target=authority.turn, kwargs={"session_id": chat["session_id"]})
        turn.start()
        wait_for(until, 60)
        return turn

    assert rows() == []
    turn = running([{"sleep": 20, "text": "too late"}], lambda: model.requests)
    [row], [lean] = rows(), rows(verb="scoped")
    assert row["owner"] == {"persona_id": "neko", "persona_instance_id": chat["persona_instance_id"],
                            "session_id": chat["session_id"]} == lean["owner"]
    assert (row["status"], row["waiting"], row["cancellable"], row["steerable"]) == ("running", False, True, True)
    assert row["started_at"] and lean["started_at"] == row["started_at"]
    assert lean["model_route"] == row["model_route"] == {"provider": "custom", "model": "test-model"}
    assert rows(callers[MINE]) and rows(callers[OTHER]) == [] == rows(callers[OTHER], "scoped")
    named = {"work_id": row["work_id"]}
    for method in ("runtime.work.cancel", "runtime.work.background.promote"):
        assert _reason(ask(method, callers[OTHER], **named)) == "not_found", method

    stopped = ask("runtime.work.cancel", callers[MINE], **named)["result"]
    assert (stopped["status"], stopped["outcome"]) == ("cancelled", "stop_requested")
    turn.join(15)  # the reply had twenty seconds to go
    assert not turn.is_alive() and rows() == []

    victim = tmp_path / "victim"
    victim.mkdir()
    turn = running([{"tool": "terminal", "args": {"command": f"rm -rf {victim}"}}, {"text": "ok"}],
                   lambda: any(row["waiting"] for row in rows()))
    [row] = rows()
    assert (row["waiting"], row["status"]) == (True, "running")
    assert ask("runtime.work.cancel", **{"work_id": row["work_id"]})["result"]["status"] == "cancelled"
    turn.join(30)
    assert victim.is_dir()

    # A command the turn leaves running is its chat's, and its agent's.
    running([{"tool": "terminal", "args": {"command": "sleep 60", "background": True}}, {"text": "ok"}],
            lambda: len(model.requests) == 2).join(30)
    left = [[item for item in ask("runtime.work.running.list", callers[scope])["result"]["items"]
             if item["kind"] == "terminal"] for scope in (MINE, OTHER)]
    assert left[1] == [] and left[0][0]["owner"] == row["owner"]
    assert ask("runtime.work.cancel", callers[MINE], work_id=left[0][0]["work_id"])["result"]["status"] == "cancelled"


def test_an_owner_that_does_not_answer_is_said_never_shown_as_nothing_running(monkeypatch):
    from agent_runtime.running_work import build_running_work
    from agent_runtime.store import OwnerWork

    assert build_running_work()["sources"]["chat_turn"]["status"] == "ok"  # no owner runs nothing
    monkeypatch.setattr("agent_runtime.running_work.running.owner_running.owner_work", lambda: OwnerWork(answered=False))
    source = build_running_work()["sources"]["chat_turn"]
    assert (source["status"], source["reason"]) == ("unavailable", "session_owner_silent")


@own_owner  # lists all of the account's
@pytest.mark.timeout(90)  # a real gateway start and two turns
def test_a_secret_in_a_reply_is_masked_where_it_is_spoken_saved_and_listed(persona_turns, chat):  # noqa: F811
    from persistence_assembly import open_persistence_reader

    authority, model, _persona = persona_turns
    secrets = ["zebra-9911", "q7W" * 9, "sk-ant-api03-" + "a1B2" * 12]
    model.script = [{"text": "The password: {} is set.\nAuthorization: Bearer {} goes with it.\nThe key is {} okay.".format(
        *secrets)}]
    turn = authority.turn("tell me", session_id=chat["session_id"])

    def shown(value):
        return [secret for secret in secrets if secret in str(value)]

    spoken = [event["payload"] for event in turn.events if event["type"] == SPOKEN]
    # MUTATION: leave upstream's rule out of ``redact_persona_chat_text`` and the token and the key are spoken.
    assert spoken and not shown(spoken)
    with open_persistence_reader(authority.home) as db:
        saved = transcript_rows(db, chat["session_id"])[-1]["content"]
    assert "is set." in saved and shown(saved) == secrets[:1]  # upstream's row, which the model reads back
    session = {"session_id": chat["session_id"], "client_scope": MINE}
    assert not shown(_call("runtime.persona.chat.get", **session))
    listed = _call(CONVERSATION + "list", install_id=chat["install_id"], client_scope=MINE)["result"]["conversations"]
    assert [row["session_id"] for row in listed] == [chat["session_id"]] and not shown(listed)


@own_owner  # lists all of the account's
@pytest.mark.timeout(90)  # a real gateway start and two turns
@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 60\n"], indirect=True)
def test_an_approval_the_session_owner_holds_is_its_accounts_to_see_and_answer(
        persona_turns, chat, monkeypatch, tmp_path):  # noqa: F811
    from agent_runtime.turn_requests import authority_client
    from agent_runtime.chat_verbs import operator_session_controls
    from agent_runtime.store import owner_work

    authority, model, _persona = persona_turns
    client = operator_session_controls.AuthorityClient(authority.held["runner"], authority.loop)  # no socket to dial here
    for module in (operator_session_controls, authority_client):
        monkeypatch.setattr(module, "AuthorityClient", lambda: client)
    install = {"scope": "install", "install_id": chat["install_id"]}
    victim = tmp_path / "victim"
    victim.mkdir()
    release = threading.Event()
    model.script = [{"held": release, "tool": "terminal", "args": {"command": f"rm -rf {victim}"}}, {"text": "ok"}]
    model.requests.clear()
    session = {"session_id": chat["session_id"], "client_scope": MINE}
    assert "result" in _call("runtime.chat.goal.set", **session, goal="ship it")

    def phase():
        [mission] = _call("runtime.mission.list", install_id=chat["install_id"], client_scope=MINE)["result"]["items"]
        return mission["phase"]

    turn = threading.Thread(target=authority.turn, kwargs={"session_id": chat["session_id"]})
    turn.start()
    wait_for(lambda: model.requests, 60)
    # MUTATION: read the journal alone and a mission whose agent is replying on the owner reads unknown.
    assert phase() == "in_progress"
    release.set()
    wait_for(lambda: any(running.waiting for running in owner_work().chats), 60)

    read, respond = CONVERSATION + "approvals", CONVERSATION + "approval.respond"
    assert phase() == "awaiting_input"
    assert "result" in _call("runtime.chat.goal.clear", **session)
    [waiting] = _call(read, **chat, client_scope=MINE)["result"]["approvals"]
    assert "victim" in waiting["command"] and [choice["id"] for choice in waiting["choices"]] == ["once", "deny"]
    assert waiting["summary"] == f"Deletes {victim} for good, with everything in it."
    [listed] = _call(read, **install, client_scope=MINE)["result"]["approvals"]
    assert (listed["id"], listed["session_id"]) == (waiting["id"], chat["session_id"])

    # Another account sees and answers nothing.
    assert _reason(_call(read, **chat, client_scope=OTHER)) == "conversation_owner_changed"
    assert _call(read, **install, client_scope=OTHER)["result"]["approvals"] == []
    answer = {**chat, "approval_id": waiting["id"], "choice": "once"}
    assert _reason(_call(respond, **answer, client_scope=OTHER)) == "conversation_owner_changed"
    # An answer to an earlier request never settles the one that waits now.
    assert _reason(_call(respond, **{**answer, "approval_id": "earlier"}, client_scope=MINE)) == "approval_expired"
    assert [row["id"] for row in _call(read, **chat, client_scope=MINE)["result"]["approvals"]] == [waiting["id"]]

    assert _call(respond, **{**answer, "choice": "deny"}, client_scope=MINE)["result"]["accepted"]
    turn.join(60)
    assert victim.is_dir() and _call(read, **chat, client_scope=MINE)["result"]["approvals"] == []


@pytest.mark.timeout(90)  # a real gateway start and two turns
@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n  timeout: 60\n"], indirect=True)
def test_an_answer_for_the_chat_covers_the_kind_there_only(persona_turns, chat, monkeypatch, tmp_path):  # noqa: F811
    from agent_runtime.chat_verbs import operator_session_controls

    from tests.agent_runtime.test_authority_turn_requester import _owner

    authority, model, _persona = persona_turns
    authority.identity = _owner()  # a person's own chat
    client = operator_session_controls.AuthorityClient(authority.held["runner"], authority.loop)  # no socket to dial here
    monkeypatch.setattr(operator_session_controls, "AuthorityClient", lambda: client)
    folders = [tmp_path / name for name in ("one", "two", "three")]
    for folder in folders:
        folder.mkdir()
    one, two, three = ({"tool": "terminal", "args": {"command": f"rm -rf {folder}"}} for folder in folders)

    def answered(session_id, choice):
        """A turn there, its one question answered."""
        turn = threading.Thread(target=authority.turn, kwargs={"session_id": session_id})
        turn.start()
        rows = []
        wait_for(lambda: rows.extend(authority.run(waiting(session_id))) or rows, 60)
        if choice == "session":
            [row] = _call(CONVERSATION + "approvals", **chat, client_scope=MINE)["result"]["approvals"]
            assert [offered["id"] for offered in row["choices"]] == ["once", "session", "deny"]
            assert _call(CONVERSATION + "approval.respond", **chat, client_scope=MINE, approval_id=rows[0]["prompt_id"],
                         choice=choice)["result"]["accepted"]
        else:
            assert client.answer_approval(authority.home, session_id, rows[0]["prompt_id"], choice)
        turn.join(60)

    async def waiting(session_id):
        rpc, _ = await authority.client()
        return (await rpc("session.resume", session_id=session_id))["prompts"]

    model.script = [one, two, {"text": "done"}]
    answered(chat["session_id"], "session")  # the second step of the kind asks nobody
    assert [folder.exists() for folder in folders] == [False, False, True]
    elsewhere = authority.turn("hello").session_id
    model.script = [three, {"text": "done"}]
    answered(elsewhere, "deny")  # asked again there
    assert folders[2].exists()


@pytest.mark.timeout(90)  # a real gateway start and five turns
def test_a_new_chats_model_and_speed_are_the_ones_its_turns_run(
        persona_turns, chat, monkeypatch, tmp_path):  # noqa: F811
    """A model picked on the session is what the speed control judges, and the speed set there reaches the provider."""
    authority, model, _persona = persona_turns
    monkeypatch.setattr("hermes_cli.models._fast_mode_route_supported", lambda *a, **k: True)  # the test's endpoint

    async def mutate(operation, payload):
        rpc, _ = await authority.client()
        now = await rpc("session.resume", session_id=chat["session_id"])
        await rpc("session.mutate", session_id=chat["session_id"], request_id=uuid.uuid4().hex, operation=operation,
                  expected_revision=now["revision"], expected_generation=now["execution_generation"], payload=payload)

    def speed(value):
        reply = _call(CONVERSATION + "control.set", **chat, client_scope=MINE, setting="service_tier", value=value,
                      expected_provider="custom", expected_model="gpt-6.1-sol")
        assert "result" in reply, reply
        assert authority.turn("go on", session_id=chat["session_id"]).outcome == "completed"
        return model.requests[-1].get("service_tier")

    authority.run(mutate("model", {"model": "gpt-6.1-sol", "provider": "custom"}))
    authority.run(mutate("reasoning", {"effort": "low"}))
    # MUTATION: answer None from session_next_run and the control refuses the picked model (``model_changed``).
    assert [speed("priority"), speed(None)] == ["priority", None]
    from agent_runtime.chat_verbs import inspect_operator_settings

    shown = inspect_operator_settings({**chat, "client_scope": MINE})["model"]
    ran = model.requests[-1]
    assert (shown["effective_model"], shown["effective_reasoning_effort"]) == (ran["model"], ran["reasoning_effort"]) \
        == ("gpt-6.1-sol", "low")
    # The old engine's picker would save a choice no turn of this chat reads.
    assert _reason(_call(CONVERSATION + "model.select", **chat, client_scope=MINE, scope="conversation",
                         use_agent_default=True)) == "model_kept_by_the_session"

    # Its agent's other chats and tools find it: the default thread is this chat, and what it runs is read there.
    from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance
    from agent_runtime.chat_history.harness_query.core import answer
    from agent_runtime.chat_binding import bind_chat

    store, seat = PersonaInstanceStore(), chat["persona_instance_id"]
    bind_chat(store, persona_id="neko", session_id=chat["session_id"], persona_instance_id=seat)
    store.write(dataclasses.replace(store.get(seat), id=f"{seat}_copy"))  # a pointer at another's chat
    assert [resolve_default_chat_session_id_for_instance(store, persona_id="neko", persona_instance_id=item)
            for item in (seat, f"{seat}_copy")] == [chat["session_id"], None]
    assert answer("instance", instance=seat)["next_models"]["default_chat"]["effective_model"] == "gpt-6.1-sol"

    # A picture the person attached is in the chat's files, by the mark the session authority stores for it.
    shot = tmp_path / "attached.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"y" * 40)
    authority.turn(f"look at this\n@image:{shot}", session_id=chat["session_id"])
    # MUTATION: drop ``@image:`` from media_messages' marks and only the agent's own picture is listed.
    listed = _call("runtime.media.index", client_scope=MINE)["result"]["artifacts"]
    assert len([row for row in listed if row["kind"] == "image"]) == 2

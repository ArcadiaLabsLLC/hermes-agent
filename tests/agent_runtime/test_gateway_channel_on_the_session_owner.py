"""``runtime.channel.message`` on an install that chats on the session owner: a real turn there for each new message of
the owner's own external gateway, and the same answer however often it asks. Driven through ``serve_rpc``."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.devices.hello_address import hello_fields
from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code
from agent_runtime.install_roots import roots
from agent_runtime.messaging import gateway_channel
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_CHANNEL, TIER_CONSOLE, TRANSPORT_GATEWAY, RpcCaller
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401
from tests.agent_runtime.test_gateway_channel_switch_gate import NAMESPACE, _record, switch  # noqa: F401
from tests.agent_runtime.test_owner_running_calls import slow_tool  # noqa: F401
from tests.agent_runtime.test_serve_gateway_lane import _rpc, device_client, gateway_on, running_serve  # noqa: F401
from tests.waiting import wait_until

pytestmark = pytest.mark.timeout(90)  # the first test starts a real gateway, and one starts its own
ACCOUNT = "a" * 64
ASKING = "approvals:\n  mode: manual\n  timeout: 60\n"


def _until(done):
    return wait_until(done, timeout=60)


@pytest.fixture
def bots(persona_turns, monkeypatch):  # noqa: F811
    """Two gateways of the owner's, both bound to one agent, while access outside the launcher is on."""
    from agent_runtime import rpc_methods, turn_requests  # noqa: F401 - registers the methods
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr(gateway_channel, "external_access_on", lambda env=None: rig.access)
    client = turn_requests.AuthorityClient(authority.held["runner"], authority.loop)  # no socket to dial here
    monkeypatch.setattr(turn_requests, "AuthorityClient", lambda: client, raising=False)
    agent, root = mint_instance(persona).id, roots.store_root()

    def pair(name):
        code = mint_pairing_code(root, name=name, kind=DEVICE_KIND_CHANNEL, bound_instances=[agent], client_scope=ACCOUNT)
        return redeem_pairing_code(root, code.code, **hello_fields()).device_id

    def ask(text="hello", turn="1", bot=None, key="tg:42", **extra):
        caller = RpcCaller(kind=CALLER_DEVICE, transport=TRANSPORT_GATEWAY, device_id=bot or rig.bot,
                           device_tier=TIER_CONSOLE, device_kind=DEVICE_KIND_CHANNEL, bound_instances=(agent,))
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.channel.message", "params": {
            "channel_key": key, "text": text, "turn_request_id": turn, **extra}}, RpcContext(caller=caller))

    def send(*args, **kwargs):
        reply = ask(*args, **kwargs)
        return reply.get("result") or reply["error"]["data"]["reason"]

    rig = SimpleNamespace(access=True, model=model, home=authority.home, client=client, ask=ask, send=send, agent=agent)
    rig.bot, rig.other = pair("tg-bot"), pair("wa-bot")
    rig.ended = lambda *a, **k: _until(lambda: (told := send(*a, **k))["state"] in ("answered", "failed") and told)
    return rig


def _kept(home):
    with sqlite3.connect(home / "state.db") as db:
        return str(db.execute("SELECT payload_json FROM session_admissions").fetchall())


def test_one_message_is_one_turn_under_the_gateways_own_name(bots):
    """Mutations: submit as the machine's owner; key the chat or the turn without the device or the conversation; drop
    the check of another text; drop the redactor."""
    from agent_runtime.vocabulary import UNKNOWN_CALLER
    from agent_runtime.chat_history.history_rows import _channel_origin
    from agent_runtime.chat_turn.engine.admission_sender import principal_caller
    from persistence_assembly import open_persistence_reader

    bots.model.script = [{"tool": "terminal", "args": {"command": "echo [$HERMES_SESSION_TURN_AUTHORITY]"}},
                         {"sleep": 1, "text": "the password: hunter2hunter2"}, {"text": "with the key"},
                         {"text": "two"}, {"text": "three"}, {"text": "four"}]
    assert bots.send(sender="Ada")["state"] == "working"
    first = bots.ended(sender="Ada")
    assert first["reply"].endswith("[redacted]") and first["ask_again_after_ms"] is None
    assert bots.send(sender="Ada") == first and bots.send("other words") == "turn_request_conflict"
    # MUTATION: compare with the words as sent alone and a message whose key was masked is refused as another one.
    said = dict(text="use sk-ant-api03-" + "tY9P" * 12, turn="key", key="tg:key")
    told = bots.ended(**said)
    assert told["state"] == "answered" and _until(lambda: said["text"] not in _kept(bots.home)) and bots.send(**said) == told
    assert json.loads(bots.model.tool_results()[0])["output"].strip() == "[]"
    second, elsewhere, theirs = bots.ended("next", "2"), bots.ended("hi", key="tg:7"), bots.ended("hi", bot=bots.other)
    assert (second["reply"], elsewhere["reply"], theirs["reply"]) == ("two", "three", "four")
    assert second["session_id"] == first["session_id"]
    assert len({first["session_id"], elsewhere["session_id"], theirs["session_id"]}) == 3
    assert len(bots.model.requests) == 6

    with open_persistence_reader(bots.home) as db:
        rows = db.admissions.list(session_id=first["session_id"], pending_only=False)
        meta = db.sessions.get(first["session_id"]).model_config
    assert [principal_caller(row.principal_id) for row in rows] == [UNKNOWN_CALLER] * 2
    assert rows[0].payload["text"] == "Ada: hello"
    # MUTATION: leave the sender out of the stamp and the chat list cannot say who writes in a messaging chat.
    assert _channel_origin({"model_config": meta}) == {
        "channel_source": "channel:tg-bot", "channel_key": "tg:42", "channel_sender": "Ada"}
    assert {key: meta.get(key) for key in ("channel_source", "channel_key", "client_scope", "persona_instance_id")} == {
        "channel_source": "channel:tg-bot", "channel_key": "tg:42", "client_scope": ACCOUNT, "persona_instance_id": bots.agent}

    bots.access = False
    assert bots.send(sender="Ada") == "external_access_off"
    bots.access = True
    assert bots.send(persona_instance_id="personainst_other") == "channel_instance_not_bound"


def test_an_agent_without_a_profile_is_told_from_one_that_is_gone(bots):
    from dataclasses import replace

    from agent_runtime.agents import AgentStore, PersonaInstanceStore

    agents, instances = AgentStore(), PersonaInstanceStore()
    agents.save(replace(agents.get("neko"), hermes_profile=None))
    here = instances.get(bots.agent)
    instances.write(replace(here, id="personainst_other"))
    # MUTATION: answer persona_instance_not_found for both and this reason reddens.
    refused = bots.ask()["error"]
    assert refused["data"] == {"reason": "profile_missing", "retryable": False}
    assert "has no Hermes profile" in refused["message"] and "Choose one for it in Eternia" in refused["message"]
    assert bots.send(persona_instance_id="personainst_other") == "channel_instance_not_bound"  # as for any other agent
    instances.write(replace(here, runtime_root="/another/computer"))
    assert bots.send() == "persona_instance_not_found"
    assert not bots.model.requests


@pytest.mark.parametrize("persona_turns", [ASKING], indirect=True)
def test_a_dangerous_call_waits_for_the_owner_and_the_gateway_is_told(bots, monkeypatch):
    """Mutation: say ``working`` while a person is waited for."""
    from agent_runtime import store

    bots.model.script = [{"tool": "terminal", "args": {"command": "echo harness persona instance retire someone"}},
                         {"text": "refused"}]
    chat = bots.send("retire someone")["session_id"]
    [prompt] = _until(lambda: bots.client.prompts(bots.home, chat))
    # The test owner has no control socket to ask.
    monkeypatch.setattr(store, "owner_work", lambda: SimpleNamespace(chats=[SimpleNamespace(session_id=chat, waiting=True)]))
    assert bots.send("retire someone")["state"] == "waiting_for_approval" and not bots.model.tool_results()
    assert bots.client.answer_approval(bots.home, chat, prompt["prompt_id"], "deny")
    assert bots.ended("retire someone")["reply"] == "refused"


def test_what_a_long_call_finds_later_is_told_when_the_gateway_asks_again(bots, slow_tool, monkeypatch):  # noqa: F811
    """Mutation: answer with the turn's own words alone."""
    from agent_runtime.long_tool_calls import long_tool_calls

    monkeypatch.setattr(long_tool_calls, "THRESHOLD_S", 0.5)
    bots.model.script = [{"tool": "search_files", "args": {"pattern": "x"}}, {"text": "looking"}, {"text": "found it"}]
    first = bots.ended("search")
    assert (first["reply"], first["later"], first["later_expected"]) == ("looking", [], True)
    slow_tool.set()
    told = _until(lambda: (told := bots.send("search"))["later"] and told)
    assert (told["reply"], told["later"], told["later_expected"]) == ("looking", ["found it"], False)
    time.sleep(1)
    assert bots.send("search") == told and len(bots.model.requests) == 3


def test_a_deleted_conversation_starts_again_and_its_old_message_does_not(bots):
    """Mutations: send the old message again; stay with the deleted chat's key."""
    bots.model.script = [{"text": "one"}, {"text": "two"}]
    chat = bots.ended()["session_id"]

    async def delete(rpc):
        seen = await rpc("session.resume", session_id=chat)
        await rpc("session.mutate", session_id=chat, request_id="gone", payload={}, operation="delete",
                  expected_revision=seen["revision"], expected_generation=seen["execution_generation"])

    bots.client._run(bots.home, delete)
    assert bots.send() == "conversation_deleted"
    new = bots.ended("anyone there?", "2")
    assert new["reply"] == "two" and new["session_id"] != chat
    assert bots.send() == "conversation_deleted" and len(bots.model.requests) == 2


def test_over_the_real_listener_a_gateway_is_heard_while_paired_and_allowed(start_owner, persona_turns, gateway_on,  # noqa: F811
                                                                            switch, monkeypatch):  # noqa: F811
    """A paired gateway over TLS, a serve, and the owner it dials in another process; its credential is withdrawn while
    its turn runs and its connection stands."""
    from agent_runtime.devices import revoke_device
    from tests.agent_runtime.persona_instance_mint import mint_instance

    _held, model, persona = persona_turns
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    agent, root, name = mint_instance(persona).id, roots.store_root(), "runtime.channel.message"
    _record(switch, NAMESPACE)
    code = mint_pairing_code(root, name="tg-bot", kind=DEVICE_KIND_CHANNEL, bound_instances=[agent], client_scope=ACCOUNT)
    credential = redeem_pairing_code(root, code.code, **hello_fields())
    start_owner()

    with running_serve() as serve, device_client(serve, credential) as (line, hello):
        assert hello["event"] == "hello_ok"

        def send(text, turn, **extra):
            while True:
                reply = _rpc(line, name, {"channel_key": "tg:42", "text": text, "turn_request_id": turn, **extra})
                if "result" in reply:
                    return reply["result"]
                if not reply["error"]["data"].get("retryable"):  # an owner still starting is asked again
                    return reply["error"]["data"]["reason"]
                time.sleep(0.2)

        def ended(*asked):
            return _until(lambda: (told := send(*asked))["state"] == "answered" and told)

        model.script = [{"text": "over the wire"}, {"until": (revoked := threading.Event()), "text": "never fetched"}]
        first = ended("hello", "1")
        assert first["reply"] == "over the wire"
        assert send("hello", "2", persona_instance_id="personainst_other") == "channel_instance_not_bound"
        _record(switch, None)
        assert send("hello", "1") == "external_access_off"
        with device_client(serve, credential) as (_line, refused):
            assert (refused["event"], refused["reason"]) == ("hello_rejected", "external_access_off")
        _record(switch, NAMESPACE)
        assert send("hello", "1") == first

        assert send("a long one", "2")["state"] == "working"
        _until(lambda: len(model.requests) == 2)
        revoke_device(root, credential.device_id)
        assert send("a long one", "2") == "device_account_unbound" and send("one more", "3") == "device_account_unbound"
        revoked.set()
        time.sleep(1)  # its turn ends with an answer
        assert send("a long one", "2") == "device_account_unbound" and len(model.requests) == 2
        with device_client(serve, credential) as (_line, refused):
            assert (refused["event"], refused["reason"]) == ("hello_rejected", "bad_proof")


@pytest.mark.parametrize("said, told", [
    ("Operation interrupted: waiting for model response (2.2s elapsed).", "(no reply: the turn ended interrupted)"),
    ("Operation interrupted during retry (no reply, attempt 1/3).", "(no reply: the turn ended interrupted)"),
    ("Operation interrupted.", "(no reply: the turn ended interrupted)"),
    ("Twelve stars so far", "Twelve stars so far")])
def test_a_stopped_turn_sends_only_what_the_agent_wrote(said, told):
    from agent_runtime.turn_requests import reply_text

    ended = {"status": "terminal", "outcome": "interrupted"}
    assert reply_text({**ended, "result": {"interrupted": True, "final_response": said}}) == told

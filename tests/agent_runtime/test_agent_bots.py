"""An agent's own bot on a chat app, from Eternia's calls to its answer: a real session owner, upstream's real Telegram
adapter and a stand-in Bot API on loopback. What a person outside gets, and everything they do not."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from agent_runtime.serve_methods import LOCAL_CONSOLE_METHODS, RpcContext, handle_request
from agent_runtime.vocabulary import CALLER_DEVICE, STDIO_OWNER, TIER_CONSOLE, TRANSPORT_GATEWAY, RpcCaller
from tests.agent_runtime.telegram_extra import require_telegram_extra
from tests.agent_runtime.fake_bot_api_server import BOT_ID, FakeTelegram
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401
from tests.waiting import wait_until

require_telegram_extra()

pytestmark = pytest.mark.timeout(60)  # the first test starts the file's session owner
MINE, OTHERS = "a" * 64, "b" * 64
OWNER, GUEST, STRANGER = 42, 43, 99


def call(op, *, account=MINE, caller=STDIO_OWNER, **params):
    from agent_runtime.rpc_methods.lazy_families import ensure_messaging_methods

    ensure_messaging_methods()
    reply = handle_request({"jsonrpc": "2.0", "id": op, "method": f"runtime.messaging.{op}",
                            "params": {"client_scope": account, **params}}, RpcContext(caller=caller))
    return reply.get("result", reply.get("error"))


@pytest.fixture
def desk(persona_turns, monkeypatch):  # noqa: F811
    """Agent ``neko`` with a bot that answers, its owner 42 and a guest 43."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.install_roots import store_root
    from agent_runtime.vocabulary import PersonaInstance

    owner, model, persona = persona_turns
    token = f"{BOT_ID}:stand-in-{time.time_ns():026d}"
    app = FakeTelegram(token)
    monkeypatch.setenv("HERMES_TELEGRAM_DISABLE_FALLBACK_IPS", "1")  # it would look Telegram's addresses up
    monkeypatch.setenv("HERMES_TELEGRAM_TEXT_BATCH_DELAY_SECONDS", "0.05")
    config = owner.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "platforms:\n  telegram:\n    extra:\n"
                      f"      base_url: {app.base_url}\n      allow_from: ['*']\n", encoding="utf-8")
    monkeypatch.setattr("agent_runtime.serve.registry.serve_listing.another_serve_is_live", lambda _root: made.open)
    copy = PersonaInstance(id=f"personainst_{persona.id}_1", persona_id=persona.id, role="agent", display_name="Neko",
                           runtime_root=str(store_root()), workspace_id="ws1")
    PersonaInstanceStore().write(copy)
    agent = {"persona_instance_id": copy.id, "platform": "telegram"}
    made = SimpleNamespace(owner=owner, model=model, app=app, agent=agent, home=owner.home, open=True, token=token)
    made.runner = owner.held["runner"]
    made.look = lambda: owner.run(made.runner.reconcile_served_profiles(reason="control-socket"))
    made.connected = lambda: bool(made.runner._profile_adapters.get(owner.home.name))

    def texts():
        return [sent.get("text", "") for sent in app.sent]

    def says(push, *args, answers=True, **who):
        """What the bot answers to one message, or that it stays silent until a later one of the owner's is answered."""
        before = len(app.sent)
        push(*args, **who)
        if answers:
            wait_until(lambda: len(app.sent) > before, timeout=20)
        else:
            app.push_message("/help", user_id=OWNER)
            wait_until(lambda: any("/new starts" in text.replace("\\", "") for text in texts()[before:]), timeout=20)
            assert len(app.sent) == before + 1, texts()[before:]
        return texts()[before:]

    made.says, made.texts = says, texts
    call("bot.save", **agent, on=True)
    call("token.set", **agent, token=token)
    call("person.allow", **agent, user_id=str(OWNER), name="Max", owner=True)
    call("person.allow", **agent, user_id=str(GUEST), name="Ana")
    made.look()
    yield made
    call("bot.remove", **agent)
    made.look()
    app.close()


def test_each_person_has_a_chat_of_their_own_that_eternia_lists_and_no_one_else_gets_in(desk):
    from agent_runtime.chats import chat_in
    from gateway.session_persistence import authority_persistence
    from persistence.conversation.sessions import SessionQuery

    assert desk.connected() and call("bot.list")["bots"][0]["token"] == "present"
    desk.model.script += [{"text": "hello Max"}, {"text": "hello Ana"}]
    assert desk.says(desk.app.push_message, "hi", user_id=OWNER) == ["hello Max"]
    assert desk.says(desk.app.push_message, "secret words of Ana", user_id=GUEST, first_name="Ana") == ["hello Ana"]
    store = authority_persistence(desk.owner.held["authority"])
    ids = [row.session.session_id for row in store.sessions.list_sessions(SessionQuery()) if row.session.source == "telegram"]
    chats = [chat_in(store, one) for one in ids]
    assert len(chats) == 2 and {c.instance_id for c in chats} == {desk.agent["persona_instance_id"]}
    assert {c.require_owner(MINE) for c in chats} == {MINE}
    assert "Ana" not in str(desk.model.requests[0]) and "hello Max" not in str(desk.model.requests[1]["messages"])
    # A stranger, a group and a channel: nothing fetched, nothing answered, no model asked.
    asked, seen = len(desk.model.requests), len(desk.app.calls)
    desk.app.push_photo("look", user_id=STRANGER, first_name="Eve")
    desk.app.push_message("hi all", user_id=OWNER, chat_id=-100, chat_type="supergroup")
    desk.app.push_press("cl:1:0", message_id=1, user_id=STRANGER)
    desk.says(desk.app.push_message, "hello", user_id=STRANGER, first_name="Eve", answers=False)
    done = {method for method, _ in desk.app.calls[seen:]} - {"getUpdates", "sendMessage"}
    assert not done and len(desk.model.requests) == asked
    assert "setMyCommands" not in desk.app.methods()
    assert [row["user_id"] for row in call("bot.list")["bots"][0]["refused"]] == [str(STRANGER)]
    # Taken off, a person is out at their next message.
    call("person.revoke", **desk.agent, user_id=str(GUEST))
    desk.says(desk.app.push_message, "still there?", user_id=GUEST, answers=False)
    assert len(desk.model.requests) == asked
    logs = "".join(p.read_text(encoding="utf-8", errors="replace") for p in desk.home.parent.parent.rglob("*.log"))
    assert logs and not [word for word in (desk.token, desk.token.split(":")[1], "secret words", "Ana") if word in logs]


def test_an_outsiders_words_pull_nothing_in_and_only_named_files_of_hermes_go_out(desk):
    note = desk.home / "note.txt"
    note.write_text("the hidden line", encoding="utf-8")
    commands = ("/yolo", "/model x --global", "/restart", "/status", "/approve", "/plan something", "/help")
    for command in commands:
        desk.app.push_message(command)
    wait_until(lambda: sum("/new starts" in text.replace("\\", "") for text in desk.texts()) == len(commands), timeout=20)
    assert not desk.model.requests
    desk.model.script += [{"text": f"Here: {note} and MEDIA:{note}"}, {"text": "ok"}]
    seen = len(desk.app.calls)
    desk.says(desk.app.push_message, f"read @file:{note} and @url:http://127.0.0.1:1/x", user_id=GUEST)
    desk.says(desk.app.push_message, "restart gateway", user_id=GUEST)
    assert "the hidden line" not in json.dumps(desk.model.requests)
    assert not {"sendDocument", "sendPhoto", "sendMediaGroup"} & {method for method, _ in desk.app.calls[seen:]}


def test_only_the_owner_answers_an_approval_and_only_once(desk):
    def asks(user):
        victim = desk.home / f"victim{user}"
        victim.mkdir()
        desk.model.script[:] = [{"tool": "terminal", "args": {"command": f"rm -rf {victim}"}}, {"text": "done"}]
        return victim, desk.says(desk.app.push_message, "clean up", user_id=user)

    victim, (said,) = asks(GUEST)
    assert "OK from the owner" in said and str(victim) not in said
    assert "OK from the owner" in desk.says(desk.app.push_message, "yes", user_id=GUEST)[0]
    assert victim.exists()

    async def answers_in_eternia():
        rpc, _transport = await desk.owner.client()
        for session_id, live in list(desk.owner.held["authority"].sessions.items()):
            if live.controls.pending:
                await rpc("session.resume", session_id=session_id)
                (waiting,) = (await rpc("approval.pending", session_id=session_id))["approvals"]
                await rpc("approval.respond", session_id=session_id, prompt_id=waiting["request_id"], choice="once",
                          execution_generation=live.event_stream.execution["execution_generation"])

    desk.owner.run(answers_in_eternia())
    wait_until(lambda: not victim.exists() and desk.texts()[-1] == "done", timeout=20)
    victim, _said = asks(OWNER)
    card = wait_until(lambda: next((sent for sent in desk.app.sent if sent.get("reply_markup")), None), timeout=20)
    presses = [button["callback_data"] for row in card["reply_markup"]["inline_keyboard"] for button in row]
    assert {press.split(":")[1] for press in presses} == {"once", "deny"}
    once = next(press for press in presses if ":once:" in press)
    for data, who in ((once, GUEST), (once, STRANGER), (once.replace("once", "always"), OWNER)):
        desk.app.push_press(data, message_id=1, user_id=who, chat_id=OWNER)
    assert "Use the buttons" in desk.says(desk.app.push_message, "always", user_id=OWNER)[0]
    assert victim.exists()
    desk.app.push_press(once, message_id=1, user_id=OWNER)
    wait_until(lambda: not victim.exists(), timeout=20)


def test_a_bot_stops_with_eternia_unless_it_was_told_to_go_on(desk):
    desk.open = False
    desk.look()
    assert not desk.connected() and call("bot.list")["bots"][0]["state"] != "running"
    call("bot.save", **desk.agent, keep_answering=True)
    desk.look()
    assert desk.connected() and desk.runner._cron_thread is None  # its schedules stay the serve's


def test_no_bot_without_its_guard(desk, monkeypatch):
    from agent_runtime.messaging.platforms import guard

    call("bot.save", **desk.agent, on=False)
    desk.look()
    assert not desk.connected()
    polls = desk.app.methods().count("getMe")
    monkeypatch.setitem(guard.GATES, guard.Platform.TELEGRAM, lambda adapter, *_: setattr(adapter, "_register_handlers", None))
    monkeypatch.setattr(guard, "_guard", lambda *_: None)
    call("bot.save", **desk.agent, on=True)
    desk.look()
    assert not desk.connected() and desk.app.methods().count("getMe") == polls


def test_an_owner_whose_guard_does_not_fit_connects_nothing_and_says_so(monkeypatch):
    from agent_runtime.messaging.platforms import guard
    from gateway import run_sessions_only

    class Renamed:
        _create_adapter = lambda self: None  # noqa: E731

    before = run_sessions_only.runner_sessions_only
    monkeypatch.setattr(guard, "_problem", ["the guard was not put on"])
    monkeypatch.setattr("gateway.run.GatewayRunner", Renamed)
    guard.put_the_guard_on(lambda: True)
    assert "_connect_adapter_bounded" in guard.bots_here()["problem"]
    assert run_sessions_only.runner_sessions_only is before and before(SimpleNamespace(_sessions_only=True))


def test_a_bot_is_its_accounts_own_and_its_token_this_computers(desk, monkeypatch):
    assert call("bot.list", account=OTHERS)["bots"] == []
    for op, more in (("bot.save", {"on": False}), ("person.allow", {"user_id": "7"}), ("token.clear", {}), ("bot.remove", {})):
        assert call(op, account=OTHERS, **desk.agent, **more)["data"]["reason"] == "unknown_instance", op
    device = RpcCaller(kind=CALLER_DEVICE, transport=TRANSPORT_GATEWAY, device_id="dev_1", device_tier=TIER_CONSOLE)
    for op, more in (("bot.list", {}), ("person.allow", {"user_id": "7"}), ("token.set", {"token": desk.token})):
        assert "code" in call(op, caller=device, **desk.agent, **more), op
    assert {f"runtime.messaging.{op}" for op in ("token.set", "token.clear", "bot.remove")} <= LOCAL_CONSOLE_METHODS
    (bot,) = call("bot.list")["bots"]
    assert bot["on"] and bot["token"] == "present" and desk.token not in json.dumps(bot)
    assert {person["user_id"] for person in bot["people"]} == {str(OWNER), str(GUEST)}
    assert call("token.set", **desk.agent, token="nonsense")["data"]["reason"] == "token_invalid"

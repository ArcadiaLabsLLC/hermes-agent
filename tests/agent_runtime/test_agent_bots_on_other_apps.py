"""An agent's own bot on Discord and on Slack: upstream's real adapter, the app's own library and a stand-in of the app on
loopback. What the guard does is one thing for every app and is held in ``test_agent_bots``; here is each app's own gate."""

from __future__ import annotations

import os
import time
from types import SimpleNamespace

import pytest

from tests.agent_runtime.fake_chat_apps import FakeDiscord, FakeSlack
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401
from tests.waiting import wait_until

for package in ("discord", "slack_bolt"):
    if os.environ.get("HERMES_REQUIRE_CHAT_APP_EXTRAS") != "1":
        pytest.importorskip(package, reason="the `discord` and `slack` extras; these drive upstream's real adapters")

pytestmark = pytest.mark.timeout(60)
ACCOUNT = "a" * 64
OWNER, GUEST, STRANGER = "10000000000000042", "10000000000000043", "10000000000000099"


def call(op, **params):
    from agent_runtime.rpc_methods.lazy_families import ensure_messaging_methods
    from agent_runtime.serve_methods import RpcContext, handle_request
    from agent_runtime.vocabulary import STDIO_OWNER

    ensure_messaging_methods()
    reply = handle_request({"jsonrpc": "2.0", "id": op, "method": f"runtime.messaging.{op}",
                            "params": {"client_scope": ACCOUNT, **params}}, RpcContext(caller=STDIO_OWNER))
    return reply.get("result", reply.get("error"))


@pytest.fixture(params=[FakeDiscord, FakeSlack], ids=["discord", "slack"])
def desk(request, persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.install_roots import store_root
    from agent_runtime.vocabulary import PersonaInstance
    from tests.agent_runtime.office_seed import seed_workspace_record

    owner, model, persona = persona_turns
    app = request.param()
    app.point(monkeypatch)
    monkeypatch.setattr("agent_runtime.serve.registry.serve_listing.another_serve_is_live", lambda _root: True)
    copy = PersonaInstance(id=f"personainst_{persona.id}_1", persona_id=persona.id, role="agent", display_name="Neko",
                           runtime_root=str(store_root()), workspace_id="ws1")
    seed_workspace_record("ws1")
    PersonaInstanceStore().write(copy)
    agent = {"persona_instance_id": copy.id, "platform": app.name}
    runner = owner.held["runner"]
    made = SimpleNamespace(owner=owner, model=model, app=app, agent=agent, home=owner.home)
    made.look = lambda: owner.run(runner.reconcile_served_profiles(reason="control-socket"))
    made.bot = lambda: next(bot for bot in call("bot.list")["bots"] if bot["platform"] == app.name)

    def says(text, who, **how):
        before = len(app.sent)
        app.push(text, who, **how)
        wait_until(lambda: len(app.sent) > before, timeout=20)
        return app.said[before:]

    def silent(*pushes):
        """None of these is answered: the owner's next word is, and is the only one."""
        before = len(app.sent)
        for push in pushes:
            push()
        app.push("/help", OWNER)
        wait_until(lambda: len(app.sent) > before, timeout=20)
        assert len(app.sent) == before + 1 and "/new starts" in app.said[-1], app.said[before:]

    made.says, made.silent = says, silent
    call("bot.add", **agent)
    call("switch", on=True, keep_answering=False)
    for key, token in app.tokens.items():
        call("token.set", **agent, key=key, token=token)
    call("person.allow", **agent, user_id=OWNER, name="Max", owner=True)
    call("person.allow", **agent, user_id=GUEST, name="Ana")
    made.look()
    yield made
    call("bot.remove", **agent)
    made.look()
    app.close()


def test_it_answers_the_people_let_in_alone_and_a_guest_only_talks(desk):
    assert desk.bot()["state"] == "running", desk.bot()
    desk.model.script[:] = [{"text": "hello Max"}]
    assert desk.says("hi", OWNER) == ["hello Max"]
    desk.model.script[:] = [{"text": "hello Ana"}]
    assert desk.says("hi there", GUEST, name="Ana") == ["hello Ana"]
    # The guard's own turn for a guest: none of the agent's tools.
    asked = desk.model.requests[-1]
    assert {tool["function"]["name"] for tool in asked["tools"]} <= {"web_search"}
    turns = len(desk.model.requests)
    # MUTATION: let the picture through and it is fetched.
    assert "text here" in desk.says("look", GUEST, picture=True)[0]
    desk.silent(lambda: desk.app.push("hello", STRANGER, name="Eve"), lambda: desk.app.push("see", STRANGER, name="Eve", picture=True),
                lambda: desk.app.push("<@900000000000000001> hi all <@UBOT>", OWNER, group=True))
    assert len(desk.model.requests) == turns
    assert not [one for one in desk.app.calls if "files/" in one or "commands" in one], desk.app.calls
    assert [(one["user_id"], one["name"]) for one in desk.bot()["refused"]] == [(STRANGER, "Eve")]
    # Taken off, they are out at their next word.
    call("person.revoke", **desk.agent, user_id=GUEST)
    desk.silent(lambda: desk.app.push("still there?", GUEST, name="Ana"))


def test_a_chat_is_one_chat_and_new_begins_another(desk):
    from tests.agent_runtime.test_agent_bots import authority_persistence, SessionQuery

    def chats():
        rows = authority_persistence(desk.owner.held["authority"]).sessions.list_sessions(SessionQuery())
        return [row.session.session_id for row in rows if row.session.source == desk.app.name]

    desk.model.script[:] = [{"text": "one"}, {"text": "two"}, {"text": "three"}]
    assert (desk.says("a", OWNER), desk.says("b", OWNER)) == (["one"], ["two"])
    # MUTATION: leave ``dm_top_level_threads_as_sessions`` as Slack has it and each message is a chat of its own.
    assert len(chats()) == 1
    desk.says("/new", OWNER)
    assert desk.says("c", OWNER) == ["three"] and len(chats()) == 2


def test_only_the_owner_approves_once_or_not(desk):
    victim = desk.home / f"victim{time.monotonic_ns()}"
    victim.mkdir()
    desk.model.script[:] = [{"tool": "terminal", "args": {"command": f"rm -rf {victim.as_posix()}"}}, {"text": "done"}]
    desk.app.push("clean up", OWNER)
    buttons = wait_until(lambda: any(one.get("components") or "actions" in str(one.get("blocks")) for one in desk.app.sent)
                         and desk.app.buttons(), timeout=20)
    assert len(buttons) == 2, buttons
    once = next(button for label, button in buttons.items() if "nce" in label)
    for who in (GUEST, STRANGER):
        desk.app.press(once, who)
    call("person.allow", **desk.agent, user_id=OWNER, name="Max", owner=False)
    desk.app.press(once, OWNER)
    time.sleep(0.5)
    assert victim.exists()
    call("person.allow", **desk.agent, user_id=OWNER, name="Max", owner=True)
    desk.app.press(once, OWNER)
    wait_until(lambda: not victim.exists() and desk.app.said[-1] == "done", timeout=20)


def test_each_key_is_asked_for_and_a_refused_one_says_so(desk):
    (app,) = [app for app in call("bot.list")["apps"] if app["platform"] == desk.app.name]
    assert [key["key"] for key in app["keys"]] == list(desk.app.tokens) and all(key["url"] and key["label"] for key in app["keys"])
    assert desk.bot()["keys_held"] == list(desk.app.tokens)
    assert not [token for token in desk.app.tokens.values() if token in str(call("bot.list"))]
    assert call("token.set", **desk.agent, key=list(desk.app.tokens)[-1], token="nonsense")["data"]["reason"] == "token_invalid"
    assert call("token.set", **desk.agent, key="OPENAI_API_KEY", token="x" * 40)["data"]["reason"] == "invalid_request"
    call("token.clear", **desk.agent)
    assert desk.bot()["state"] == "token_absent" and desk.bot()["keys_held"] == []
    desk.app.takes_the_key = False
    for key, token in desk.app.tokens.items():
        assert desk.bot()["token"] == "absent"
        call("token.set", **desk.agent, key=key, token=token[:-1] + "z")
    desk.look()
    assert (desk.bot()["state"], desk.bot()["why"]) == ("not_connected", "token_rejected")


def test_an_edition_offers_the_apps_it_can_run(desk, monkeypatch):
    from agent_runtime.messaging.platforms import apps

    assert desk.app.name in call("bot.list")["platforms"]
    monkeypatch.setitem(apps.APPS, apps.Platform(desk.app.name), apps.App("X", "a_package_that_is_not_here", {}))
    assert desk.app.name not in call("bot.list")["platforms"]

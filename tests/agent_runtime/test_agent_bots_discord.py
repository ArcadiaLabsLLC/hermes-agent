"""An agent's own bot on Discord, as ``test_agent_bots`` has it on Telegram: the real session owner, upstream's real
adapter and discord.py, and upstream's own stand-in for Discord (``tests/fakes/platforms/discord_standin.py``)."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord", reason="discord.py is the `messaging` extra; these drive the real library")

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: E402, F401
from tests.agent_runtime.test_agent_bots import call  # noqa: E402
from tests.fakes.platforms.discord_standin import DiscordStandin  # noqa: E402
from tests.waiting import wait_until  # noqa: E402

pytestmark = pytest.mark.timeout(60)
OWNER, GUEST, STRANGER = "1300000000000000042", "1300000000000000043", "1300000000000000099"


@pytest.fixture
def desk(persona_turns, monkeypatch):  # noqa: F811
    """Agent ``neko`` with a Discord bot that answers, its owner and a guest."""
    import discord.gateway
    import discord.http
    import yarl

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.install_roots import store_root
    from agent_runtime.vocabulary import PersonaInstance

    owner, model, persona = persona_turns
    token = f"MTEwMDAwMDAwMDAwMDAwMDAwMQ.stand1.{time.time_ns():030d}"
    app = DiscordStandin(token)
    app.start()
    monkeypatch.setattr(discord.http.Route, "BASE", app.api_base)
    monkeypatch.setattr(discord.gateway.DiscordWebSocket, "DEFAULT_GATEWAY", yarl.URL(app.gateway_url))
    monkeypatch.setenv("HERMES_DISCORD_TEXT_BATCH_DELAY_SECONDS", "0.05")
    config = owner.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "platforms:\n  discord:\n    extra:\n      allow_from: ['*']\n",
                      encoding="utf-8")
    monkeypatch.setattr("agent_runtime.serve.registry.serve_listing.another_serve_is_live", lambda _root: True)
    copy = PersonaInstance(id=f"personainst_{persona.id}_1", persona_id=persona.id, role="agent", display_name="Neko",
                           runtime_root=str(store_root()), workspace_id="ws1")
    PersonaInstanceStore().write(copy)
    agent, runner = {"persona_instance_id": copy.id, "platform": "discord"}, owner.held["runner"]
    made = SimpleNamespace(model=model, app=app, agent=agent, home=owner.home)
    made.look = lambda: owner.run(runner.reconcile_served_profiles(reason="control-socket"))
    made.sent = lambda who: [seen.text for seen in app.visible(app.dm_channel(who)["id"])]

    def says(who, text, **more):
        before = len(made.sent(who))
        app.inbound_message(app.dm_channel(who)["id"], who, text, **more)
        wait_until(lambda: len(made.sent(who)) > before, timeout=20)
        return made.sent(who)[before:]

    made.says = says
    call("bot.add", **agent)
    call("switch", on=True, keep_answering=False)
    call("token.set", **agent, token=token)
    call("person.allow", **agent, user_id=OWNER, name="Max", owner=True)
    call("person.allow", **agent, user_id=GUEST, name="Ana")
    made.look()
    yield made
    call("bot.remove", **agent)
    made.look()
    app.stop()


def test_nobody_else_and_nothing_but_a_new_direct_message_is_read_at_all(desk):
    app = desk.app
    (hello,) = app.calls_of("gw_identify")
    # MUTATION: keep upstream's intents and Discord sends what happens on its servers, too.
    assert hello.params["intents"] == discord.Intents(dm_messages=True).value
    desk.model.script[:] = [{"text": "hello Max"}, {"text": "hello Ana"}]
    assert desk.says(OWNER, "hi") == ["hello Max"] and desk.says(GUEST, "secret words of Ana") == ["hello Ana"]
    picture = app.attachment("a.png", b"\x89PNG", "image/png")
    assert desk.says(GUEST, "look", attachments=[picture]) == ["I can only read text here."]
    asked, seen = len(desk.model.requests), len(app.calls)
    app.add_text_channel("1400000000000000001", "general")
    theirs = app.inbound_message(app.dm_channel(STRANGER)["id"], STRANGER, "secret words of Eve", attachments=[picture])
    app.inbound_message("1400000000000000001", OWNER, "hi all", mentions=["1100000000000000001"])
    app.dispatch("MESSAGE_UPDATE", {**theirs, "content": "edited words of Eve", "edited_timestamp": theirs["timestamp"]})
    app.dispatch("THREAD_CREATE", {"id": "1400000000000000002", "type": 11, "guild_id": "1200000000000000001",
                                   "parent_id": "1400000000000000001", "name": "plans", "owner_id": STRANGER})
    app.click(STRANGER, app.dm_channel(STRANGER)["id"], theirs["id"], "anything")
    # They are behind it on the one socket: once this is answered they were read, or never will be.
    desk.model.script[:] = [{"text": "still here"}]
    assert desk.says(OWNER, "and now?") == ["still here"] and len(desk.model.requests) == asked + 1
    done = {made.method for made in app.calls[seen:]} - {"gw_dispatch", "typing", "create_message", "get_channel"}
    assert not done, app.describe()
    assert not {"bulk_commands", "create_command", "history"} & {made.method for made in app.calls}
    assert [row["user_id"] for row in call("bot.list")["bots"][0]["refused"]] == [STRANGER]
    logs = "".join(p.read_text(encoding="utf-8", errors="replace") for p in desk.home.parent.parent.rglob("*.log"))
    assert logs and not [word for word in ("words of Eve", "words of Ana", "plans") if word in logs]


def test_only_the_owner_presses_and_what_came_while_it_was_away_stays_there(desk):
    app, victim = desk.app, desk.home / "victim"
    victim.mkdir()
    desk.model.script[:] = [{"tool": "terminal", "args": {"command": f"rm -rf {victim}"}}, {"text": "done"}]
    there = app.dm_channel(OWNER)["id"]
    app.inbound_message(there, OWNER, "clean up")
    buttons = wait_until(lambda: app.buttons(there), timeout=20)
    assert len(buttons) == 2  # once and deny
    once = buttons[0]
    app.click(GUEST, there, once["message_id"], once["custom_id"])
    # Missed on a broken line: upstream could look back at it, and must not.
    app.drop_sessions()
    app.inbound_message(app.dm_channel(STRANGER)["id"], STRANGER, "let me in", dispatch=False)
    wait_until(lambda: len(app.calls_of("gw_identify")) == 2 and app.sessions(), timeout=30)
    assert victim.exists() and not app.calls_of("history") and len(desk.model.requests) == 1
    app.click(OWNER, there, once["message_id"], once["custom_id"])
    wait_until(lambda: not victim.exists() and desk.sent(OWNER)[-1:] == ["done"], timeout=20)

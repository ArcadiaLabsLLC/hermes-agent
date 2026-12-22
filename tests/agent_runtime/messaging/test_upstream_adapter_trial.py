"""The fork's ``MessagingBridge`` on top of an UPSTREAM adapter, four adapters, no network
(RT-MESSAGING-UPSTREAM-ADAPTER-TRIAL; the generic shim of RT-MESSAGING-TELEGRAM-ON-UPSTREAM-ADAPTER-OPT-IN).

The bridge, the operator / binding / refused stores and the ``PersonaTurnExecutor`` are the real ones on this test's
isolated home, over a recorded session owner (``desk``). The transport is
``UpstreamAdapterTransport`` over a real upstream adapter class built with NO ``GatewayRunner``; only the
adapter's network calls (``send``, ``send_typing``, ``stop_typing``) are recorders, and a message arrives
through the adapter's real ``handle_message``. Every test runs once per adapter.

The bridge is labelled ``telegram`` in every run: ``Platform`` has one member, and adding one is per-app
work the trial does not do.
"""

from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest

from agent_runtime.messaging import BindingStore
from agent_runtime.messaging import Platform
from agent_runtime.messaging import RefusedSenders
from agent_runtime.messaging import Transport
from agent_runtime.messaging import UpstreamAdapterTransport, update_id_of

TG = Platform.TELEGRAM
CHAT = "4242"

ADAPTERS = {
    "telegram": ("plugins.platforms.telegram.adapter", "TelegramAdapter",
                 dict(token="1234567890:" + "A" * 35)),
    "discord": ("plugins.platforms.discord.adapter", "DiscordAdapter", dict(token="x" * 59)),
    "slack": ("plugins.platforms.slack.adapter", "SlackAdapter",
              dict(token="xoxb-" + "1" * 40, extra={"app_token": "xapp-" + "1" * 40})),
    "signal": ("plugins.platforms.signal.adapter", "SignalAdapter",
               dict(extra={"http_url": "http://127.0.0.1:9", "account": "+10000000000"})),
}


@pytest.fixture
def session_stores(monkeypatch):
    """Every upstream ``SessionStore`` built while the test runs — the trial's claim is that there are none."""
    import gateway.session as gateway_session

    built = []
    original = gateway_session.SessionStore.__init__

    def counting(self, *args, **kwargs):
        built.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(gateway_session.SessionStore, "__init__", counting)
    return built


@pytest.fixture(params=sorted(ADAPTERS))
def rig(request, session_stores, desk):
    from gateway.config import PlatformConfig
    from gateway.platforms.base import SendResult as UpstreamSendResult

    module, cls_name, config = ADAPTERS[request.param]
    adapter = getattr(importlib.import_module(module), cls_name)(PlatformConfig(enabled=True, typing_indicator=False, **config))
    assert adapter.gateway_runner is None
    sent, typed = [], []

    async def record_send(chat_id, content, reply_to=None, metadata=None, **_kwargs):
        sent.append({"chat_id": str(chat_id), "text": content, "reply_to": reply_to,
                     "thread_id": (metadata or {}).get("thread_id")})
        return UpstreamSendResult(success=True, message_id=f"out-{len(sent)}")

    async def record_typing(chat_id, metadata=None, **_kwargs):
        typed.append(str(chat_id))

    async def quiet(*_args, **_kwargs):
        return None

    adapter.send, adapter.send_typing, adapter.stop_typing = record_send, record_typing, quiet
    transport = UpstreamAdapterTransport(adapter, connect=False)
    assert isinstance(transport, Transport)
    bridge = desk.bridge(transport)
    bridge.start()
    counter = {"n": 0}

    def push(text, *, user_id="42", user_name="Max", chat_id=CHAT, thread_id=None, message_id=None):
        from gateway.platforms.event import MessageEvent

        counter["n"] += 1
        source = adapter.build_source(chat_id=chat_id, chat_type="dm", user_id=user_id, user_name=user_name,
                                      thread_id=thread_id)
        event = MessageEvent(text=text, source=source, message_id=message_id or f"in-{counter['n']}")
        transport.deliver(event)
        return event

    yield SimpleNamespace(adapter=adapter, desk=desk, sent=sent, typed=typed, push=push, session_stores=session_stores)
    bridge.stop()


def test_a_message_through_the_upstream_adapter_is_one_turn_of_the_bound_agent(rig):
    """The trial's question. Killing mutation: ``UpstreamAdapterTransport._handle`` returns without calling
    ``on_update`` → the owner is sent nothing → red."""
    rig.desk.bind(CHAT, "9")
    event = rig.push("what moved today?", thread_id="9")
    [sent] = rig.desk.sent()
    assert (sent["text"], sent["home"].name) == ("what moved today?", "alice")
    assert (sent["submission_id"], sent["subject"]) == (
        f"msg:telegram:{update_id_of(event)}", 'auth:v1:["eternia-messaging","telegram","42"]')
    assert rig.sent == [] and rig.typed == [CHAT]  # idle chat: typing, no notice, no reply yet
    assert rig.session_stores == []  # no upstream session store was built
    assert rig.adapter._active_sessions == {}  # the adapter holds no "busy" state once the bridge has it


def test_the_reply_goes_through_the_adapter_to_the_origin_chat(rig):
    """MUTATION: ``OwnerTurns._reply`` leaves out the note's thread and message → red."""
    rig.desk.bind(CHAT, "9")
    event = rig.push("write a lot", thread_id="9")
    rig.desk.reply("the answer")
    assert rig.sent == [{"chat_id": CHAT, "text": "the answer", "reply_to": event.message_id, "thread_id": "9"}]
    assert rig.session_stores == []


def test_a_stranger_reaches_the_bridge_and_is_refused_there(rig):
    """The adapter's own sender gate is told yes; the fork's operator list decides. MUTATION: drop the bridge's
    ``is_allowed`` → the owner is sent the stranger's words → red."""
    rig.desk.bind(CHAT)
    rig.push("let me in", user_id="99", user_name="Stranger")
    assert rig.desk.sent() == [] and rig.sent == [] and rig.typed == []
    assert [(r["user_id"], r["display"], r["chat_id"]) for r in RefusedSenders().recent(TG)] == [
        ("99", "Stranger", CHAT)]


def test_a_redelivered_message_is_one_turn(rig):
    """MUTATION: drop the look at the kept note and the admission in ``OwnerTurns.take`` → sent again → red."""
    rig.desk.bind(CHAT)
    rig.push("once only", message_id="m-77")
    rig.push("once only", message_id="m-77")
    rig.desk.reply("once")
    rig.push("once only", message_id="m-77")
    assert [sent["text"] for sent in rig.desk.sent()] == ["once only"]
    assert rig.typed == [CHAT]


def test_an_unbound_chat_gets_the_roster_and_persona_binds_it(rig):
    """``/persona`` must reach the bridge: upstream's slash commands live in the runner, which is absent."""
    rig.push("hello?")
    [roster] = rig.sent
    assert "not bound" in roster["text"] and f"Bob ({rig.desk.bob})" in roster["text"]
    assert rig.desk.sent() == []
    rig.push("/persona bob")
    assert BindingStore().get(TG, CHAT).persona_instance_id == rig.desk.bob
    assert rig.sent[-1]["text"] == "This chat now talks to Bob."
    rig.push("now talk")
    assert [(sent["text"], sent["home"].name) for sent in rig.desk.sent()] == [("now talk", "bob")]
    assert rig.session_stores == []

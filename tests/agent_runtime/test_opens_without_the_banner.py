"""Upstream lists every tool, skill and the git branch for a terminal's banner whenever a chat is made or opened. No
chat Eternia makes or opens waits for that, whoever asks: its window, a paired device, or a sender inside Hermes."""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 (the fixture)
from tests.agent_runtime.test_device_chat_link import MINE, _Link

pytestmark = pytest.mark.timeout(90)  # a real gateway start and its turns


def _introduced_as_the_relay_does(link):
    """The frames a device's relay sends ahead, answered by the real owner; none of the answers is the device's."""
    from agent_runtime.serve_process.gateway_relay import GatewayRelay

    sent, relay = [], GatewayRelay(SimpleNamespace(), SimpleNamespace(), lambda _relay: None)
    relay._owner = SimpleNamespace(send=lambda line: sent.append(json.loads(line)))
    relay._ended.set()  # it has no frame of the device's to pass on
    relay._introduce_and_pass_on(link.gate)
    link.ask("session.list", scope="live")  # opens the link's own connection
    (named,) = [frame for frame in sent if frame["method"] != "client.capabilities"]  # upstream's socket answers that one
    answer = link.authority.run(link._owner.dispatch(named))
    assert answer["result"] == {"client_scope": None} and link.gate.tell(answer) is None


def test_no_opened_chat_of_eternias_builds_the_terminals_banner(persona_turns, seat, monkeypatch):  # noqa: F811
    from agent_runtime.turn_requests import AuthorityClient
    from gateway import session_local_inventory
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    built, build = [], session_local_inventory.session_inventory
    monkeypatch.setattr(session_local_inventory, "session_inventory", lambda *a: built.append(1) or build(*a))

    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    inside = client.create_chat(home, seat, title="Daily", request_id=uuid.uuid4().hex)
    sent = client.submit(home, inside, "hello", subject=host_owner_subject(), submission_id=uuid.uuid4().hex,
                         turn_author={"id": "x", "name": "X", "is_bot": True})

    async def ended():
        while not client_receipt():
            await asyncio.sleep(0.05)

    def client_receipt():
        from persistence_assembly import open_persistence_reader

        with open_persistence_reader(home) as db:
            return db.admissions.get(admission_id=sent["admission_id"]).status == "terminal"

    authority.run(ended())
    assert len(model.requests) == 1 and model.tools(0)  # the turn has its tools all the same

    phone = _Link(authority, MINE)
    _introduced_as_the_relay_does(phone)
    chat = phone.chat(seat)
    phone.turn(chat, text="hello")
    opened = phone.ask("session.resume", session_id=chat)
    assert opened["info"]["model"] and opened["info"]["provider"] and opened["message_count"]
    assert built == []

    async def a_terminal():
        rpc, _ = await authority.client()
        return await rpc("session.resume", session_id=inside)

    # MUTATION: leave it out for everybody and a terminal opens without its tools.
    assert authority.run(a_terminal())["info"]["tools"] and built == [1]

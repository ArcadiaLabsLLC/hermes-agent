"""Eternia's message box says that it is loading until what every first message needs is loaded
(``chat_binding.first_message``), on this computer and on a paired device."""

from types import SimpleNamespace

import pytest

from agent_runtime.chat_binding import part_of_loading
from agent_runtime.serve.lifecycle import owner_start
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_device_chat_link import MINE, _Link

ACTING = "plugin.eternia-harness.chat_owner.acting"
TOLD = {"type": "plugin.eternia-harness.first_message", "payload": {"state": "loaded"}}


@pytest.mark.timeout(90)  # a real gateway start
def test_a_connection_hears_when_the_first_message_is_loaded(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.vocabulary import reset_all_process_state

    authority, phone = persona_turns[0], _Link(persona_turns[0], MINE)

    async def loads():
        """The owner's own warm-up loads the tools beside a test as short as this one, whose clean-up must find them whole."""
        runner = authority.held["runner"]
        await runner._startup_warmup_task
        await runner._sdk_warmup_task

    async def connects():
        rpc, transport = await authority.client()
        return await rpc(ACTING, client_scope=None), await rpc(ACTING, client_scope=None), transport

    def heard(transport):
        return [frame["params"] for frame in transport.events]

    authority.run(loads())
    reset_all_process_state()
    first, _again, _transport = authority.run(connects())
    assert first == {"client_scope": None}  # a program that loads nothing ahead

    def fails():
        raise RuntimeError("a library this install has not")

    opened = part_of_loading()

    bootstrap = SimpleNamespace(warm_openai_sdk=fails)
    owner_start._load_what_a_first_turn_needs(bootstrap)
    first, again, transport = authority.run(connects())
    assert first == again == {"client_scope": None, "first_message": "loading"} and heard(transport) == []
    opened.__enter__()  # the agent of the chat that is opened meanwhile
    try:
        bootstrap.warm_openai_sdk()
    except RuntimeError:
        pass
    assert heard(transport) == []
    opened.__exit__(None, None, None)
    assert heard(transport) == [TOLD]
    late, _again, other = authority.run(connects())
    assert late["first_message"] == "loaded" and heard(other) == []

    answer = {"jsonrpc": "2.0", "id": "device", "result": first}
    assert phone.gate.tell(answer)["params"] == {**TOLD, "payload": {"state": "loading"}}
    assert phone.gate.tell({"jsonrpc": "2.0", "method": "event", "params": {**TOLD, "more": "private"}})["params"] == TOLD
    reset_all_process_state()

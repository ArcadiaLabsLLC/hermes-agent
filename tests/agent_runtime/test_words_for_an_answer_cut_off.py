"""What the person reads when Hermes stopped in the middle of an answer, at once and when the chat is opened again."""

from __future__ import annotations

import json
import threading
import types
import uuid

import pytest

from tests._downstream.load_wait import async_wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(90)  # a real gateway start and a turn


@pytest.mark.parametrize("why, word", [("Gateway shutting down", "was stopped"), ("Gateway restarting", "was restarted")])
def test_a_stopped_answer_is_told_in_plain_words(persona_turns, monkeypatch, why, word):  # noqa: F811
    """MUTATION: leave ``say_a_stop_plainly`` out of ``shorten_the_gateways_start`` -> the original's words, red."""
    from agent_runtime.store import session_owner

    authority, model, _persona = persona_turns
    monkeypatch.setattr(session_owner, "_here", types.SimpleNamespace(running=lambda: None))  # Eternia's own program
    held = threading.Event()
    model.script, asked = [{"held": held, "text": "never read"}], len(model.requests)

    async def cut_off():
        rpc, viewer = await authority.client()
        chat = (await rpc("session.create", request_id=uuid.uuid4().hex, cwd=str(authority.home), source="gui",
                          follow_profile_config=True))["session_id"]
        await rpc("prompt.submit", session_id=chat, text="go", submission_id=uuid.uuid4().hex)
        await async_wait_for(lambda: len(model.requests) > asked, 20, what="the model is asked")
        authority.held["runner"]._interrupt_running_agents(why)  # what a stop of Hermes does to them

        def ended():
            return [e["params"]["payload"] for e in viewer.events if (e.get("params") or {}).get("type") == "message.complete"]

        await async_wait_for(ended, 20, what="the turn's end")
        return ended()[-1].get("warning") or "", json.dumps(await rpc("session.resume", session_id=chat))

    try:
        told, kept = authority.run(cut_off())
    finally:
        held.set()
    assert word in told and "send your message again" in told.lower()
    assert "gateway" not in told.lower() and told in kept

"""A harness notice of a turn on the session owner is read in that turn or by nobody: handed on as the chat's next message
it is a paid turn that raises it again, and the person gets that turn's answer for their own (85 turns in six minutes,
2026-11-23, on the old engine; four for one "hello" on the owner, 2026-12-22). A real authority and a scripted model."""

import threading
import uuid
from dataclasses import replace

import pytest

from persistence_assembly import open_persistence_reader
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(90)  # a real gateway start and its turns

DOWN = "mcp_servers:\n  brokensrv:\n    command: /bin/false\n    connect_timeout: 3\n"


@pytest.fixture
def notified(persona_turns, monkeypatch):  # noqa: F811
    """An agent whose tool server is down, and a turn that raises the time and the token notice beside that one."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.turn_run import authority_policy
    from agent_runtime.chat_turn import (
        RUNTIME_NOTICE_TOKEN_BUDGET, RUNTIME_NOTICE_WALL_CHECKPOINT, steer_runtime_notice)

    authority, model, _persona = persona_turns
    AgentStore().save(replace(AgentStore().get("neko"), required_mcp_servers=["brokensrv"]))
    with (authority.home.parent.parent / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("\nagent_runtime:\n  mcp_admission:\n    enabled: true\n")
    heard = authority_policy._heard

    def and_the_limits(turn, agent):
        for code in (RUNTIME_NOTICE_WALL_CHECKPOINT, RUNTIME_NOTICE_TOKEN_BUDGET):
            assert steer_runtime_notice(agent, f"[harness] {code}", title=code, code=code)
        return heard(turn, agent)

    monkeypatch.setattr(authority_policy, "_heard", and_the_limits)
    return authority, model


def _said(body):
    return [m["content"] for m in body["messages"] if m["role"] == "user"]


@pytest.mark.parametrize("persona_turns", [DOWN], indirect=True)
def test_a_notice_no_step_read_is_no_message_and_a_persons_late_words_still_are(notified):
    authority, model = notified
    model.script = [{"text": "hi"}] + [{"text": "to a notice"}] * 9
    first = authority.turn("hello")
    assert first.outcome == "completed"

    async def answers():
        rpc, _ = await authority.client()
        return [row["content"] for row in (await rpc("session.resume", session_id=first.session_id))["messages"]
                if row["role"] == "assistant"]

    def nothing_is_left():
        with open_persistence_reader(authority.home) as db:
            return not db.admissions.list(session_id=first.session_id)

    # MUTATION: leave ``notices_of_this_turn`` out of ``_door`` and one "hello" is four requests.
    wait_for(nothing_is_left, 60, interval=0.2)
    assert len(model.requests) == 1 and authority.run(answers()) == ["hi"]

    # A step takes each notice to the model, once.
    model.script = [{"tool": "terminal", "args": {"command": "echo hi"}}, {"text": "looked"}]
    authority.turn("look", session_id=first.session_id)
    assert len(model.requests) == 3
    read = "\n".join(map(str, _said(model.requests[-1])))
    assert [read.count(words) for words in ("[harness] MCP tools: brokensrv", "[harness] wall", "[harness] token")] == [1, 1, 1], read

    # What a person says while the last answer is written is their next message, without the notices beside it.
    release = threading.Event()
    model.script = [{"text": "answered", "held": release}, {"text": "and that"}]

    async def and_late_words():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=first.session_id)
        await rpc("prompt.submit", session_id=first.session_id, text="go on", submission_id=uuid.uuid4().hex)

    def steer():
        async def send():
            with open_persistence_reader(authority.home) as db:
                [row] = [row for row in db.admissions.list(session_id=first.session_id) if row.status == "started"]
            rpc, _ = await authority.client()
            await rpc("session.resume", session_id=first.session_id)
            return await rpc("session.steer", session_id=first.session_id, execution_generation=row.generation,
                             text="LATE-WORDS")
        return authority.run(send())

    authority.run(and_late_words())
    wait_for(lambda: len(model.requests) == 4, 30)
    assert steer()["status"] == "queued"
    release.set()
    # MUTATION: take back every steer at a turn's end, not the ticketed ones, and the late words are lost.
    wait_for(lambda: len(model.requests) == 5, 40)
    last = str(_said(model.requests[-1])[-1])
    assert "LATE-WORDS" in last and "[harness]" not in last, last
    wait_for(lambda: authority.run(answers())[-1] == "and that", 30)
    wait_for(nothing_is_left, 30, interval=0.2)
    assert len(model.requests) == 5 and authority.run(answers())[-2:] == ["answered", "and that"]

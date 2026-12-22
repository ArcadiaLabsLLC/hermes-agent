"""execute_code on the session owner is checked as a whole, as it was in the serve: upstream runs it unasked in a local
chat whose viewer is attached and may answer, guarding only the script's terminal() calls, and an agent's chat and room
looked like one. Real turns with the person's client attached and able to answer."""

from __future__ import annotations

import asyncio
import json

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_discussion_authority_members import mimi, table  # noqa: F401  (fixtures)
from tests.agent_runtime.test_discussion_runtime import wait_until
from tests.agent_runtime.test_unattended_approvals_on_the_owner import _removes, bundled, room, victim  # noqa: F401

pytestmark = pytest.mark.timeout(280)
PERSON = {"provider": "local", "capabilities": [
    "session:read", "session:submit", "session:control", "session:create", "session:approve", "session:respond"]}


@pytest.fixture
def judge(monkeypatch):
    """The second model: which scripts it was asked about, and what it says."""
    asked = []
    asked_about = type("Judge", (), {"says": "approve", "asked": asked})()
    monkeypatch.setattr("approval.gate._smart_verdict", lambda command, *_a: asked.append(command) or asked_about.says)
    return asked_about


@pytest.fixture
def chat(persona_turns, judge):  # noqa: F811
    """``run(*calls, choices=, name=, person=)``: one turn in the person's own chat *name*, its questions answered in
    turn. ``run.offered``: each question's choices; ``run.refused``: each answer the owner did not take."""
    from gateway.owner_identity import host_owner_subject

    authority, model, persona = persona_turns
    here = {"user_id": host_owner_subject(), **PERSON}
    held = {}

    async def turn(script, choices, name, person):
        authority.identity = here
        first, _ = await authority.client()
        if name not in held:
            held[name] = (await first("session.create", request_id=name, cwd=str(authority.home), source="gui",
                                      follow_profile_config=True))["session_id"]
            if account := person and json.loads(person["user_id"].removeprefix("auth:v1:"))[2]:
                await first("plugin.eternia-harness.chat_owner.stamp", session_id=held[name], client_scope=account,
                            persona_instance_id=run.agent or run.mint())
        authority.identity = {**here, **(person or {}), "capabilities": PERSON["capabilities"]}
        rpc, _viewer = await authority.client()  # stays attached: the person looks at the chat
        await rpc("session.resume", session_id=held[name])
        model.script = [*script, {"text": "ok"}]
        sent = await rpc("prompt.submit", session_id=held[name], text="go", submission_id=f"go-{len(model.requests)}")
        seen, choices = {}, list(choices)
        for _ in range(900):
            await asyncio.sleep(0.05)
            for prompt in (await rpc("session.resume", session_id=held[name], omit_messages=True))["prompts"]:
                if prompt["prompt_id"] not in seen:
                    seen[prompt["prompt_id"]] = sorted(prompt["choices"])
                    run.offered.append(seen[prompt["prompt_id"]])
                if choices:
                    choice = choices.pop(0)
                    took = choice in prompt["choices"]
                    await rpc("approval.respond", refused=not took, session_id=held[name], prompt_id=prompt["prompt_id"],
                              execution_generation=prompt["execution_generation"], choice=choice)
                    run.refused += [] if took else [choice]
            receipt = await rpc("prompt.receipt", session_id=held[name], admission_id=sent["admission_id"])
            if receipt["status"] == "terminal":
                return len(seen)
        raise AssertionError("the turn did not end")

    def run(*script, choices=(), name="mine", person=None):
        return asyncio.run_coroutine_threadsafe(turn(script, choices, name, person), authority.loop).result(90)

    def mint():
        from tests.agent_runtime.persona_instance_mint import mint_instance

        run.agent = mint_instance(persona).id
        return run.agent

    run.model, run.home, run.ids, run.offered, run.refused, run.agent, run.mint = model, authority.home, held, [], [], None, mint
    return run


def test_in_an_own_chat_the_second_model_judges_the_script_and_the_person_answers_what_it_leaves(chat, judge, victim):  # noqa: F811
    """Killing mutation: drop the seam in ``is_viewer_turn_with_approver`` and the script runs, judged by nobody."""
    judge.says = "escalate"
    assert chat(_removes(victim, "code"), choices=["deny"]) == 1
    assert victim.exists() and len(judge.asked) == 1 and "BLOCKED" in str(chat.model.tool_results()[-1])
    judge.says = "approve"
    assert chat(_removes(victim, "code")) == 0
    assert not victim.exists() and len(judge.asked) == 2


def test_an_answer_for_the_session_is_not_asked_for_again(chat, judge, victim):  # noqa: F811
    judge.says = "escalate"
    script = {"tool": "execute_code", "args": {"code": "print(1)"}}
    assert chat(script, script, choices=["session"]) == 1
    assert chat(_removes(victim, "code")) == 0 and not victim.exists() and len(judge.asked) == 1


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: smart\n  timeout: 3\n"], indirect=True)
def test_a_question_nobody_answers_is_a_no(chat, judge, victim):  # noqa: F811
    judge.says = "escalate"
    assert chat(_removes(victim, "code")) == 1
    assert victim.exists() and "BLOCKED" in str(chat.model.tool_results()[-1])


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: manual\n"], indirect=True)
def test_manual_asks_the_person_and_not_the_second_model(chat, judge, victim):  # noqa: F811
    assert chat(_removes(victim, "code"), choices=["once"]) == 1
    assert not victim.exists() and judge.asked == []


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: 'off'\n"], indirect=True)
def test_approvals_off_runs_it(chat, judge, victim):  # noqa: F811
    assert chat(_removes(victim, "code")) == 0
    assert not victim.exists() and judge.asked == []


def test_a_room_asks_the_person_though_a_client_that_may_answer_is_attached(room, judge, victim, monkeypatch):  # noqa: F811
    """The serve's own client holds ``session:approve`` on a real install. Killing mutation: the same seam."""
    from agent_runtime.chat_turn.engine import authority_client

    plain = authority_client._in_process
    monkeypatch.setattr(authority_client, "_in_process", lambda gateway, home, subject, *_a, **_k: plain(
        gateway, home, subject, answers=True))
    room.model.script = [_removes(victim, "code")]
    room.open("wipe")
    task = room.asked()
    assert victim.exists()
    room.reply("respond", task, request_id=task["question"]["request"]["id"], result={"choice": "deny"})
    room.finished()
    assert victim.exists() and judge.asked == []

"""execute_code on the session owner is checked as a whole, as it was in the serve: upstream runs it unasked in a local
chat whose viewer is attached and may answer, guarding only the script's terminal() calls, and an agent's chat and room
looked like one. Real turns with the person's client attached and able to answer."""

from __future__ import annotations

import asyncio

import pytest

from tests.agent_runtime.one_owner import own_owner, persona_turns, shared_owner  # noqa: F401  (fixtures)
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
    """``run(*choices)``: one turn of the script in the person's own chat, its questions answered in turn."""
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    authority.identity = {"user_id": host_owner_subject(), **PERSON}
    held = {}

    async def turn(script, choices):
        rpc, _viewer = await authority.client()  # stays attached: the person looks at the chat
        if "id" not in held:
            held["id"] = (await rpc("session.create", request_id="c", cwd=str(authority.home), source="gui",
                                    follow_profile_config=True))["session_id"]
        else:
            await rpc("session.resume", session_id=held["id"])
        model.script = [*script, {"text": "ok"}]
        sent = await rpc("prompt.submit", session_id=held["id"], text="go", submission_id=f"go-{len(model.requests)}")
        questions, choices = 0, list(choices)
        for _ in range(900):
            await asyncio.sleep(0.05)
            waiting = (await rpc("session.resume", session_id=held["id"], omit_messages=True))["prompts"]
            if waiting and choices:
                questions += 1
                await rpc("approval.respond", session_id=held["id"], prompt_id=waiting[0]["prompt_id"],
                          execution_generation=waiting[0]["execution_generation"],
                          choice=choices.pop(0))
            elif waiting:
                questions = max(questions, 1)
            receipt = await rpc("prompt.receipt", session_id=held["id"], admission_id=sent["admission_id"])
            if receipt["status"] == "terminal":
                return questions
        raise AssertionError("the turn did not end")

    def run(*script, choices=()):
        return asyncio.run_coroutine_threadsafe(turn(script, choices), authority.loop).result(90)

    run.model, run.home = model, authority.home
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


@own_owner  # the room it takes over names profile neko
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

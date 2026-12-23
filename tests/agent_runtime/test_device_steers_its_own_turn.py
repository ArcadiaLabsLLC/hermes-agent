"""A paired device's steer joins a turn its account started, never one another sender started: that turn runs with what
its sender lent it, a course grant among them. A real authority, a real pairing and a scripted model."""

import json
import uuid

import pytest

from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 (the fixture)
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401 (the fixture)
from tests.agent_runtime.test_course_turn_secrets import _credential
from tests.agent_runtime.test_device_chat_link import MINE, _Link
from tests.agent_runtime.test_submission_lends import COURSE, lent  # noqa: F401 (the fixture)
from tests.waiting import wait_until

_SLOW = {"tool": "terminal", "args": {"command": "sleep 5"}}


@pytest.mark.timeout(240)  # a real gateway start and its turns
def test_a_device_steers_no_turn_another_sender_started(lent, seat):  # noqa: F811
    from persistence_assembly import open_persistence_reader

    _turn, model, authority = lent
    phone = _Link(authority, MINE)
    chat = phone.chat(seat)

    def running(asked):
        def found():
            if len(model.requests) <= asked:
                return None
            with open_persistence_reader(authority.home) as db:
                rows = [row for row in db.admissions.list(session_id=chat) if row.status == "started"]
            return rows and rows[0].generation
        return wait_until(found, what="the running turn", timeout=60)

    def steer(generation, text):
        return phone.ask("session.steer", session_id=chat, execution_generation=generation, text=text)

    def ended():
        wait_until(lambda: not phone.ask("session.resume", session_id=chat)["running"], what="the turn's end", timeout=60)

    asked, model.script = len(model.requests), [_SLOW, {"text": "done"}]
    phone.ask("prompt.submit", session_id=chat, text="mine", submission_id=uuid.uuid4().hex)
    own = running(asked)
    assert steer(own, "MY-OWN-STEER")["status"] == "queued"
    assert steer(own + 1, "x") == "stale_generation"  # a turn that has not started is nobody's yet
    ended()
    assert "MY-OWN-STEER" in json.dumps(model.requests[-1]["messages"])

    async def at_the_computer():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=chat)
        await rpc("plugin.eternia-harness.submission.lend", session_id=chat, submission_id="quiz",
                  course_credential=_credential())
        return await rpc("prompt.submit", session_id=chat, text="fix the quiz", submission_id="quiz")

    asked, model.script = len(model.requests), [_SLOW, {"tool": "course_checkout", "args": COURSE}, {"text": "done"}]
    authority.run(at_the_computer())
    assert steer(running(asked), "THE-PHONES-WORDS") == "turn_of_another_sender"
    ended()
    assert json.loads(model.tool_results()[-1])["course"] == "crs_demo"  # the turn did hold the computer's grant
    assert "THE-PHONES-WORDS" not in json.dumps(model.requests)

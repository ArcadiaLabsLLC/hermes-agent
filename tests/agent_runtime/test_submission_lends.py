"""What Eternia lends one message's turn beside its words (``plugin.eternia-harness.submission.lend``): its picked
skills and its course grant reach that turn alone, and nothing of them is stored.

REAL authority turns, as in ``test_authority_turn_policy.py`` (its in-process gateway and loopback model).
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_course_turn_secrets import SECRET, _credential

COURSE = {"course_public_id": "crs_demo"}


@pytest.fixture
def lent(persona_turns, monkeypatch):  # noqa: F811
    """``(turn, model, authority)``: ``turn(text, lend=...)`` lends to the chat (or to ``to``) right before the submit."""
    from agent_runtime.course import course_authoring

    authority, model, _persona = persona_turns
    skill = authority.home / "skills" / "haiku"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: haiku\ndescription: Write haiku.\n---\nANSWER-IN-HAIKU\n", encoding="utf-8")
    monkeypatch.setattr(course_authoring, "checkout", lambda credential: SimpleNamespace(
        course=credential.subject_id, outcome="cloned", branch="main", head="abc"))

    def turn(text, *, submission_id, lend=None, to=None, session_id=None):
        async def before(sid):
            rpc, _transport = await authority.client()
            await rpc("session.resume", session_id=sid)
            await rpc("plugin.eternia-harness.submission.lend", session_id=to or sid, submission_id=submission_id, **lend)

        return authority.turn(text, submission_id=submission_id, session_id=session_id, before=before if lend else None)

    return turn, model, authority


def test_picked_skills_reach_their_own_turn_and_the_chat_keeps_the_typed_words(lent):
    turn, model, authority = lent

    first = turn("write one", submission_id="skills:1", lend={"skills": ["haiku"]})
    assert first.outcome == "completed" and "ANSWER-IN-HAIKU" in json.dumps(model.requests[-1]["messages"][-1])

    async def read(method):
        rpc, _transport = await authority.client()
        return await rpc(method, session_id=first.session_id)

    kept = asyncio.run_coroutine_threadsafe(read("session.resume"), authority.loop).result(30)["messages"]
    assert [row.get("text", row.get("content")) for row in kept if row["role"] == "user"] == ["write one"]
    turn("and now plain", submission_id="2", session_id=first.session_id)
    assert "ANSWER-IN-HAIKU" not in json.dumps(model.requests[-1]["messages"][-1])

    # An owner restarted in between holds no lend: the message is refused, not answered without its skills.
    asked = len(model.requests)
    lost = turn("write two", submission_id="skills:3", session_id=first.session_id)
    facts = asyncio.run_coroutine_threadsafe(read("plugin.eternia-harness.turn_facts"), authority.loop).result(30)["facts"]
    assert lost.outcome == "failed" and len(model.requests) == asked
    assert "Pick them again" in facts[-1]["notices"][0]["title"]  # and the chat says why


def test_a_course_grant_serves_its_own_messages_turn_only_and_is_written_nowhere(lent, tmp_path, caplog):
    caplog.set_level("DEBUG")
    turn, model, _authority = lent

    def checkout(**kwargs):
        model.script = [{"tool": "course_checkout", "args": COURSE}, {"text": "done"}]
        settled = turn("fix the quiz", **kwargs)
        return settled, json.loads(model.tool_results()[-1])

    grant = {"course_credential": _credential()}
    granted, answer = checkout(submission_id="1", lend=grant)
    assert answer["course"] == "crs_demo"
    # gone after its turn; another chat's; another message's
    assert checkout(submission_id="2", session_id=granted.session_id)[1]["error"] == "course_credential_missing"
    assert checkout(submission_id="3", lend=grant, to=granted.session_id)[1]["error"] == "course_credential_missing"
    assert checkout(submission_id="3b")[1]["error"] == "course_credential_missing"

    assert SECRET not in caplog.text and SECRET not in json.dumps([granted.events, model.requests], default=str)
    assert not [path for path in tmp_path.rglob("*") if path.is_file() and SECRET.encode() in path.read_bytes()]


@pytest.mark.parametrize(("second", "held"), [("course:crs_demo", True), ("course:crs_other", False)])
def test_messages_answered_together_hold_a_grant_only_when_it_is_for_one_course(second, held):
    from agent_runtime.chat_turn import SubmissionLends, turn_secrets
    from agent_runtime.course import course_grant

    lends = SubmissionLends(list, course_grant)
    for submission_id, realm_id in (("1", "course:crs_demo"), ("2", second)):
        lends.lend({"submission_id": submission_id, "skills": [], "course_credential": _credential(realm_id=realm_id)}, session_id="s")
    with lends.turn("s", ["1", "2"]):
        assert (turn_secrets.get("course_credential") is not None) is held
    with lends.turn("s", ["1", "2"]):
        assert turn_secrets.get("course_credential") is None


def test_a_message_with_a_picture_keeps_its_typed_words_and_its_pictures(tmp_path):
    from agent.image_routing import build_native_content_parts
    from agent_runtime.chat_turn.engine.submission_lends import read_and_stored

    picture = tmp_path / "a.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    sent, _skipped = build_native_content_parts("[page notes]\n\nwhat is this", [str(picture)])
    read, stored = read_and_stored(sent, "\n\nSKILL", "what is this")

    assert "page notes" in json.dumps(read) and "SKILL" in json.dumps(read)
    assert stored == build_native_content_parts("what is this", [str(picture)])[0]

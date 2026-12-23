"""What Eternia lends one message's turn beside its words (``plugin.eternia-harness.submission.lend``): its picked
skills, the text an app surface adds and its course grant reach that turn alone, and nothing of them is stored.

REAL authority turns, as in ``test_authority_turn_policy.py`` (its in-process gateway and loopback model).
"""

from __future__ import annotations

import asyncio
import base64
import json
from types import SimpleNamespace

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_course_turn_secrets import SECRET, _credential

pytestmark = pytest.mark.timeout(180)  # each test cold-starts a real gateway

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

    def turn(text, *, submission_id, lend=None, to=None, session_id=None, **submit):
        async def before(sid):
            rpc, _transport = await authority.client()
            await rpc("session.resume", session_id=sid)
            await rpc("plugin.eternia-harness.submission.lend", session_id=to or sid, submission_id=submission_id, **lend)

        return authority.turn(text, submission_id=submission_id, session_id=session_id, before=before if lend else None,
                              **submit)

    return turn, model, authority


def test_picked_skills_reach_their_own_turn_and_the_chat_keeps_the_typed_words(lent):
    turn, model, authority = lent

    first = turn("write one", submission_id="lent:1", lend={"skills": ["haiku"]})
    assert first.outcome == "completed" and "ANSWER-IN-HAIKU" in json.dumps(model.requests[-1]["messages"][-1])

    async def read(method):
        rpc, _transport = await authority.client()
        return await rpc(method, session_id=first.session_id)

    kept = asyncio.run_coroutine_threadsafe(read("session.resume"), authority.loop).result(30)["messages"]
    assert [row["content"] for row in kept if row["role"] == "user"] == ["write one"]
    turn("and now plain", submission_id="2", session_id=first.session_id)
    assert "ANSWER-IN-HAIKU" not in json.dumps(model.requests[-1]["messages"][-1])

    # An owner restarted in between holds no lend: the message is refused, not answered without its skills.
    asked = len(model.requests)
    lost = turn("write two", submission_id="lent:3", session_id=first.session_id)
    facts = asyncio.run_coroutine_threadsafe(read("plugin.eternia-harness.turn_facts"), authority.loop).result(30)["facts"]
    assert lost.outcome == "failed" and len(model.requests) == asked
    assert "Send it again" in facts[-1]["notices"][0]["title"]  # and the chat says why


def test_a_skill_picked_from_a_folder_or_a_plugin_is_the_one_the_turn_reads(lent, monkeypatch, tmp_path):
    """By the names the picker's search answers. MUTATIONS: read each name as an id token -> every one is refused, red;
    drop ``loader_name`` -> ``sea/tides`` is refused, red."""
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.skills.search import _skill_identifier
    from hermes_cli.plugins import PluginManager
    from tools.skills_tool import find_all_skills

    turn, model, authority = lent

    def write(folder, name, text):
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\n{text}\n", encoding="utf-8")

    skills = authority.home / "skills"
    write(skills / "sea" / "pin-winds", "pin-winds", "SEA-WINDS")
    write(skills / "air" / "pin-winds", "pin-winds", "AIR-WINDS")
    write(skills / "sea" / "deep" / "tides-v2", "tides", "DEEP-TIDES")
    write(tmp_path / "pack" / "knots", "knots", "PLUGIN-KNOTS")
    monkeypatch.setattr(PluginManager, "find_plugin_skill", lambda _self, name: {
        "pack:knots": tmp_path / "pack" / "knots" / "SKILL.md"}.get(name))
    with process_home_scope(authority.home):
        offered = {_skill_identifier(skill) for skill in find_all_skills()}
    assert {"sea/pin-winds", "air/pin-winds", "sea/deep/tides"} <= offered

    settled = turn("go", submission_id="lent:1", lend={"skills": ["sea/pin-winds", "sea/deep/tides", "pack:knots"]})

    read = json.dumps(model.requests[-1]["messages"][-1])
    assert settled.outcome == "completed" and "AIR-WINDS" not in read
    assert "SEA-WINDS" in read and "DEEP-TIDES" in read and "PLUGIN-KNOTS" in read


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


def test_a_bad_lend_is_refused_before_its_message_is_sent(lent):
    """At the RPC Eternia calls first, by the plugin's own readers. MUTATION: drop ``admit`` in ``course_grant``, or the
    ``rejected`` check in ``require_loadable_turn_skills`` → that lend is taken → red."""
    from agent_runtime.serve_process.gateway_view import device_refusal

    _turn, model, authority = lent
    expired, other = _credential(expires_at="2000-01-01T00:00:00Z"), _credential(realm_id="realm:not-a-course")

    async def refusals():
        rpc, _transport = await authority.client()
        chat = (await rpc("session.create", request_id="made", cwd=str(authority.home), source="gui",
                          follow_profile_config=True))["session_id"]
        for lend, why in (({"course_credential": {"realm_id": "course:x"}}, "schema_version"),
                          ({"course_credential": expired}, "is expired"), ({"course_credential": other}, "not a course"),
                          *(({"skills": bad}, "must be a list") for bad in ("haiku", [""], [7], [None])),
                          *(({"skills": [bad]}, "must be a list") for bad in (
                              "../haiku", "a/../haiku", "/haiku", "a//haiku", "a\\haiku", "C:/haiku", "a\nb", "./haiku")),
                          ({"skills": ["pack:gone"]}, "pack:gone cannot be loaded"),
                          ({"skills": ["haiku", "not-installed"]}, "not-installed cannot be loaded")):
            refusal = await rpc("plugin.eternia-harness.submission.lend", refused=True, session_id=chat,
                                submission_id="lent:1", **lend)
            told = refusal["data"]["detail"]
            assert why in told and SECRET not in json.dumps(refusal), lend
            # The app shows the words after this name, on a paired device too; no other detail leaves the computer.
            assert told.startswith("SkillsNotLoadable: ") is ("cannot be loaded" in why), lend
            assert device_refusal(refusal)["data"].get("detail") == (told if "cannot be loaded" in why else None), lend

    authority.run(refusals())
    assert model.requests == []


@pytest.mark.parametrize(("second", "held"), [("course:crs_demo", True), ("course:crs_other", False)])
def test_messages_answered_together_hold_a_grant_only_when_it_is_for_one_course(second, held):
    from agent_runtime.turn_run import SubmissionLends, turn_secrets
    from agent_runtime.course import course_grant

    lends = SubmissionLends(list, course_grant)
    for submission_id, realm_id in (("1", "course:crs_demo"), ("2", second)):
        lends.lend({"submission_id": submission_id, "skills": [], "course_credential": _credential(realm_id=realm_id)}, session_id="s")
    with lends.turn("s", ["1", "2"]):
        assert (turn_secrets.get("course_credential") is not None) is held
    with lends.turn("s", ["1", "2"]):
        assert turn_secrets.get("course_credential") is None


@pytest.mark.parametrize("persona_turns", ["providers:\n  custom:\n    models:\n      test-model:\n        supports_vision: true\n", ""], indirect=True)
def test_a_picture_and_the_added_text_both_reach_the_model_and_the_chat_shows_the_typed_words(lent, caplog):
    """Whether the model reads the picture itself or is told what it shows."""
    caplog.set_level("DEBUG")
    turn, model, authority = lent
    picture = authority.home / "cache" / "images" / "a.png"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awA"
                                         "AAABJRU5ErkJggg=="))

    settled = turn("what is this", submission_id="lent:1", lend={"model_text": "PAGE-NOTES", "skills": ["haiku"]},
                   attachments=[{"path": str(picture), "mime": "image/png"}])

    reads_it = "supports_vision" in (authority.home / "config.yaml").read_text(encoding="utf-8")
    assert isinstance(model.requests[-1]["messages"][-1]["content"], list) is reads_it
    read = json.dumps(model.requests[-1]["messages"][-1])
    assert settled.outcome == "completed" and "a.png" in read and "PAGE-NOTES" in read and "ANSWER-IN-HAIKU" in read

    async def rows():
        rpc, _transport = await authority.client()
        return (await rpc("session.resume", session_id=settled.session_id))["messages"]

    row = asyncio.run_coroutine_threadsafe(rows(), authority.loop).result(30)[0]
    assert row["content"].startswith("what is this")
    assert "PAGE-NOTES" not in json.dumps(row) and "PAGE-NOTES" not in caplog.text


def test_a_turn_whose_added_text_was_not_sent_fails(lent, monkeypatch):
    from agent_runtime.turn_run import submission_lends

    monkeypatch.setattr(submission_lends, "add_turn_text", lambda request, **_: None)
    assert lent[0]("hi", submission_id="lent:1", lend={"model_text": "PAGE-NOTES"}).outcome == "failed"


@pytest.mark.parametrize("persona_turns", ["providers:\n  custom:\n    models:\n      test-model:\n        supports_vision: true\n", ""], indirect=True)
@pytest.mark.parametrize("picture", [False, True])
def test_an_attached_files_text_reaches_the_model_and_no_store_or_search(lent, picture):
    """The file's own words are in the request only; the person's words, and the pictures, stay in the chat."""
    from persistence_assembly import open_persistence_reader

    turn, model, authority = lent
    notes = authority.home / "attachments" / "notes.txt"
    notes.parent.mkdir(exist_ok=True)
    notes.write_text("ZEBRA-CONTENTS", encoding="utf-8")
    shot = authority.home / "cache" / "images" / "a.png"
    shot.parent.mkdir(parents=True, exist_ok=True)
    shot.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awA"
                                      "AAABJRU5ErkJggg=="))
    settled = turn(f"read this @file:{notes}", submission_id="1",
                   **({"attachments": [{"path": str(shot), "mime": "image/png"}]} if picture else {}))

    assert settled.outcome == "completed" and "ZEBRA-CONTENTS" in json.dumps(model.requests[-1]["messages"][-1])
    with open_persistence_reader(authority.home) as db:
        assert not db.search.search_messages(query="ZEBRA", limit=5) and db.search.search_messages(query="read", limit=5)
    assert not [path for path in authority.home.glob("state.db*") if b"ZEBRA" in path.read_bytes()]

    async def rows():
        rpc, _transport = await authority.client()
        return (await rpc("session.resume", session_id=settled.session_id))["messages"]

    row = asyncio.run_coroutine_threadsafe(rows(), authority.loop).result(30)[0]
    assert row["content"].startswith("read this") and "ZEBRA" not in json.dumps(row) and ("a.png" in row["content"]) is picture

"""Revision 20 at the registered Identity doors, including a race on one card."""
from agent_runtime.chat_binding import add_instance
from concurrent.futures import ThreadPoolExecutor
from contextvars import Context
from threading import Barrier

from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.serve_methods import serve_rpc
from tests.agent_runtime.test_identity_actions import _persona_row, _placed, _read, _rpc, installed
from tests.agent_runtime.test_identity_edits import NEKO, _seat, approval, shipped_neko
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _event_count, _event_types_since, qa_persona


def _detail(seat):
    return _read("persona.instance.detail", instance_id=seat.id)


def _preview(target):
    return _read("agent.edit.preview", subject=target)["profile"]


def _assert_stale(reply, current):
    error = reply["error"]
    assert error["code"] == serve_rpc.ERR_CONFLICT
    assert error["data"]["reason"] == "stale_revision"
    assert error["data"]["current_revision"] == current


def test_card_matches_the_profile_even_with_a_seat_model(installed):
    from tests.agent_runtime.persona_samples import hold_model

    hold_model(installed.hermes_profile, model="anthropic/claude-test")  # the agent's model is its profile's
    seat = _placed()
    PersonaInstanceStore().update_profile(seat.id, model="seat-model")
    detail = _detail(seat)
    profile = _read("persona.get", persona_id="qa")["persona"]
    assert detail["default_model"] == profile["default_model"] == "anthropic/claude-test"
    assert detail["profile_readiness"] == profile["profile_readiness"]
    assert detail["readiness_summary"] == profile["readiness_summary"]
    # MUTATION: send no surface and Eternia's Ready tab cannot say which tools come through tool search.
    surface = detail["turn_tool_context"]["tool_surface"]
    assert surface["contract_source"] == "chat_lane_bundle"
    assert "agent_chat_send" in {**surface["eager"], **surface["deferred"]}
    assert detail["revision"] == _preview(_persona_row()["actions"]["edit"]["target"])["revision"]
    assert detail["instance_revision"] == _preview(detail["actions"]["edit"]["target"])["revision"]


def test_resume_names_only_a_single_seat(installed):
    def resume():
        return _persona_row()["actions"]["open_console"]

    assert resume()["target"]["persona_instance_id"] is None
    seat = _placed()
    offer = resume()
    assert offer == _detail(seat)["actions"]["open_console"]
    assert offer["allowed"] and offer["target"]["persona_instance_id"] == seat.id
    assert offer["target"]["workspace_id"] == WORKSPACE
    add_instance(PersonaInstanceStore(), persona_id="qa", placement_id="qa_agent_8", workspace_id=WORKSPACE)
    ambiguous = resume()
    assert ambiguous["target"]["persona_instance_id"] is None
    assert not ambiguous["allowed"] and ambiguous["requires"] == "select_instance"


def test_resume_never_grants_access_to_a_foreign_chat(installed):
    seat = _placed(client_scope="a" * 64)
    rows = _read("persona.list", client_scope="b" * 64)["agents"]
    offer = next(row for row in rows if row["persona_id"] == "qa")["actions"]["open_console"]
    assert not offer["allowed"] and offer["reason"] == "scope_denied"
    assert seat.default_chat_session_id not in str(offer)


def test_one_changed_seat_marks_the_shipped_profile_but_not_its_sibling(shipped_neko):
    first, second = _seat(1), _seat(2)
    store = PersonaInstanceStore()
    store.update_profile(second.id, model="seat-model")
    assert not _read("persona.get", persona_id=NEKO)["persona"]["locally_changed"]
    store.update_profile(second.id, display_name="Local lead")
    assert _read("persona.get", persona_id=NEKO)["persona"]["locally_changed"]
    assert _detail(second)["locally_changed"]
    assert not _detail(first)["locally_changed"]


def test_effective_character_follows_then_overrides_then_clears(installed):
    seat = _placed()
    method = "character.assignment.set"

    def choose(kind, mode, asset, revision):
        record = seat.id if kind == "instance" else "qa"
        return _read(method, kind=kind, id=record, persona_id="qa", mode=mode, asset_reference=asset,
                     expected_revision=revision, operation_id=f"{record}-{revision}")["identity"]["profile"]

    default = choose("persona", "assigned", "chara:guide", 0)["assignment"]
    target = _detail(seat)["actions"]["edit"]["target"]
    choose("instance", "inherit", None, 0)
    following = _preview(target)
    assert following["assignment"]["mode"] == "inherit"
    assert following["effective_assignment"] == default
    changed = choose("persona", "assigned", "chara:other", 1)["assignment"]
    assert _preview(target)["effective_assignment"] == changed
    own = choose("instance", "assigned", "chara:mine", 1)
    assert own["effective_assignment"] == own["assignment"] != changed
    empty = choose("instance", "unassigned", None, 2)
    assert empty["effective_assignment"] == empty["assignment"]
    assert empty["effective_assignment"]["asset_reference"] is None


def test_two_profile_writers_have_one_commit_and_one_stale_refusal(installed):
    seat = _placed()
    revision = _detail(seat)["revision"]
    start = Barrier(2)
    marker = _event_count()

    def save(name):
        start.wait(timeout=10)
        return _rpc("persona.update_profile", persona_id="qa", display_name=name, expected_revision=revision)

    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(save, ("First", "Second")))
    winner, = [reply["result"]["identity"]["profile"] for reply in answers if "result" in reply]
    loser, = [reply for reply in answers if "error" in reply]
    _assert_stale(loser, winner["revision"])
    assert winner["revision"] == _detail(seat)["revision"] != revision
    assert AgentStore().get("qa").display_name == winner["display_name"]
    assert _event_types_since(marker).count("persona.updated") == 1


def test_independent_writer_between_review_and_replace_wins(installed, monkeypatch):
    seat = _placed()
    before = _detail(seat)
    save = AgentStore.save

    def interleave(store, persona):
        competing = store.get(persona.id)
        competing.skills = ["local/new"]
        Context().run(save, store, competing)
        return save(store, persona)

    monkeypatch.setattr(AgentStore, "save", interleave)
    reply = _rpc("persona.update_profile", persona_id="qa", display_name="Lost",
                 expected_revision=before["revision"])
    current = _detail(seat)
    _assert_stale(reply, current["revision"])
    assert current["revision"] != before["revision"]
    stored = AgentStore().get("qa")
    assert stored.display_name == installed.display_name and stored.skills == ["local/new"]


def test_stale_skills_cannot_replace_template_or_seat(installed):
    seat = _placed()
    before = _detail(seat)
    _read("persona.set_skills", persona_id="qa", skills=["local/new"], expected_revision=before["revision"])
    after = _detail(seat)
    marker = _event_count()
    _assert_stale(_rpc("persona.update_profile", persona_id="qa", instructions="stale",
                       expected_revision=before["revision"]), after["revision"])
    _assert_stale(_rpc("persona.set_skills", persona_id="qa", clear_skills=True,
                       expected_revision=before["revision"]), after["revision"])
    _assert_stale(_rpc("persona.instance.update_profile", persona_instance_id=seat.id, skills=["local/old"],
                       expected_revision=before["instance_revision"]), after["instance_revision"])
    assert _event_count() == marker
    assert AgentStore().get("qa").skills == ["local/new"]
    assert PersonaInstanceStore().get(seat.id).skill_overrides is None
    assert _detail(seat)["revision"] == after["revision"]
    _read("persona.instance.update_profile", persona_instance_id=seat.id, skills=["local/mine"],
          expected_revision=after["instance_revision"])
    _assert_stale(_rpc("persona.instance.update_profile", persona_instance_id=seat.id, clear_skills=True,
                       expected_revision=after["instance_revision"]), _detail(seat)["instance_revision"])
    assert PersonaInstanceStore().get(seat.id).skill_overrides == ["local/mine"]


def test_direct_profile_write_requires_the_revision(installed):
    for extra in ({}, {"expected_revision": None}, {"expected_revision": 0}, {"expected_revision": ""}):
        error = _rpc("persona.update_profile", persona_id="qa", display_name="Lost", **extra)["error"]
        assert error["code"] == -32602
    assert AgentStore().get("qa").display_name == installed.display_name


def test_stale_refusal_does_not_consume_a_signed_review(shipped_neko):
    seat = _seat(1)
    body = dict(persona_id=NEKO, instructions="Review the source")
    review = approval("runtime.persona.update_profile", body)
    revision = _detail(seat)["revision"]
    _assert_stale(_rpc("persona.update_profile", **body, review=review, expected_revision="stale"), revision)
    saved = _read("persona.update_profile", **body, review=review, expected_revision=revision)
    assert saved["identity"]["profile"]["instructions"] == body["instructions"]

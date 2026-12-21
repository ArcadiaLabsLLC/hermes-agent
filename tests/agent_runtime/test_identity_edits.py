"""Revision 13, exercised at the public dispatcher and new-chat prompt boundary."""
from agent_runtime.chats import add_instance, bind_chat
import json

import pytest

from agent_runtime.agents import AgentStore, PersonaInstanceStore, mission_chat_surface_message
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.prompt_observability import prompt_observability_dir
from tests.agent_runtime.test_agent_duplicate_in_one_step import NEKO, shipped_neko
from tests.agent_runtime.test_serve_rpc_context_file_write import WRITE, _call, _handle, _resource

PREVIEW = "runtime.agent.edit.preview"
PROFILE = "runtime.persona.update_profile"
INSTANCE = "runtime.persona.instance.update_profile"


def target(persona_id, seat=None, kind=None):
    persona = AgentStore().get(persona_id)
    return dict(install_id=ensure_install_identity(roots.store_root()).install_id, persona_id=persona_id,
                persona_instance_id=seat.id if seat else None, kind=kind or ("instance" if seat else "persona"),
                profile_id=persona.hermes_profile,
                workspace_id=seat.workspace_id if seat else None, realm_id=seat.realm_id if seat else None)


def result(reply):
    assert "result" in reply, reply
    return reply["result"]


def reason(reply):
    assert "error" in reply, reply
    return reply["error"]["data"]["reason"]


def approval(method, body, *, seat=None, kind=None, copy=None, key="edit-one"):
    subject = target(body.get("persona_id", NEKO), seat, kind)
    load = result(_call(PREVIEW, {"subject": subject}))
    assert load["review_token"] is None and load["target"] == subject
    intent = {"method": method, "params": body}
    params = dict(subject=subject, intent=intent, expected_profile_revision=load["profile"]["revision"])
    if copy:
        params["copy"] = copy
    preview = result(_call(PREVIEW, params))
    assert preview["decision"] == "confirm", preview
    return dict(token=preview["review_token"], request_id=key, choice="independent_copy" if copy else "as_asked")


def reviewed(method, body, **options):
    return _call(method, dict(body, review=approval(method, body, **options)))


def test_shipped_soul_is_authorized_inside_file_lock(shipped_neko):
    """Removing authorize_definition_file must let the first write through and fail this test."""
    path = shipped_neko / "SOUL.md"
    original = path.read_bytes()
    frames = prompt_observability_dir()
    frames.mkdir(parents=True, exist_ok=True)
    (frames / "ctx_soul.json").write_text(json.dumps({
        "context_id": "ctx_soul", "context_files": [{"path": str(path), "name": path.name, "included": True}],
    }), encoding="utf-8")
    handle = _handle(original)
    body = dict(handle=handle, resource_id=_resource(handle), text="Proposed voice")
    assert reason(_call(WRITE, body)) == "review_required"
    assert path.read_bytes() == original
    review = approval(WRITE, body, kind="profile")
    assert reason(_call(WRITE, dict(body, review=review, text="different"))) == "review_invalid"
    saved = result(_call(WRITE, dict(body, review=review)))
    assert saved["previous_handle"] == handle and path.read_text() == body["text"]
    assert saved["identity"]["changed_fields"] == ["soul"]
    assert result(_call(WRITE, dict(body, review=review)))["identity"]["idempotent_replay"]


def test_persona_instructions_are_reviewed_replayable_and_separate_from_session_rules(shipped_neko):
    body = dict(persona_id=NEKO, instructions="Name the source of each estimate.")
    assert reason(_call(PROFILE, body)) == "review_required"
    review = approval(PROFILE, body)
    assert reason(_call(PROFILE, dict(body, review=review, instructions="forged"))) == "review_invalid"
    saved = result(_call(PROFILE, dict(body, review=review)))["identity"]
    assert saved["profile"]["instructions"] == body["instructions"]
    prompt = mission_chat_surface_message(AgentStore().get(NEKO), "session only")
    assert body["instructions"] in prompt and "session only" in prompt
    assert result(_call(PROFILE, dict(body, review=review)))["identity"]["idempotent_replay"]
    assert reason(_call(PROFILE, dict(body, review=review, instructions="another"))) == "idempotency_conflict"
    cleared = result(reviewed(PROFILE, dict(body, instructions=""), key="clear"))["identity"]
    assert cleared["profile"]["instructions"] is None
    assert body["instructions"] not in mission_chat_surface_message(AgentStore().get(NEKO), "")


def _seat(index):
    return add_instance(PersonaInstanceStore(), persona_id=NEKO, placement_id=f"neko_agent_{index}",
                                               workspace_id="ws_default")


def test_persona_rename_never_selects_a_seat_and_focus_is_exact(shipped_neko):
    first, second = _seat(1), _seat(2)
    body = dict(persona_id=NEKO, display_name="Team Captain")
    committed = result(reviewed(PROFILE, body))["identity"]
    assert committed["target"]["persona_instance_id"] is None
    assert committed["profile"]["display_name"] == "Team Captain"
    assert PersonaInstanceStore().get(first.id).display_name == first.display_name
    saved = result(_call(INSTANCE, dict(persona_instance_id=second.id, current_chat_goal="Check authors")))
    assert saved["identity"]["profile"]["current_chat_goal"] == "Check authors"
    assert PersonaInstanceStore().get(first.id).current_chat_goal == first.current_chat_goal
    assert reason(_call(PROFILE, dict(persona_id=NEKO, current_chat_goal="wrong"))) == "invalid_params"


def test_review_is_invalid_after_another_section_changes(shipped_neko):
    body = dict(persona_id=NEKO, display_name="Team Captain")
    review = approval(PROFILE, body)
    result(reviewed(PROFILE, dict(persona_id=NEKO, instructions="Read sources"), key="other"))
    assert reason(_call(PROFILE, dict(body, review=review))) == "review_stale"
    assert AgentStore().get(NEKO).display_name != body["display_name"]


def test_independent_copy_never_repoints_a_seat_or_chat(shipped_neko):
    seat = _seat(1)
    body = dict(persona_id=NEKO, instructions="Only on my copy")
    plan = dict(mode="persona", name="Private reviewer")
    review = approval(PROFILE, body, copy=plan)
    assert reason(_call(PROFILE, dict(body, review=dict(review, choice="as_asked")))) == "choice_not_allowed"
    saved = result(_call(PROFILE, dict(body, review=review)))["identity"]
    assert saved["copy"]["persona_id"] != NEKO and saved["profile"]["instructions"] == body["instructions"]
    assert PersonaInstanceStore().get(seat.id) == seat
    assert result(_call(PREVIEW, dict(subject=target(NEKO))))["profile"]["instructions"] is None


@pytest.mark.parametrize("method,change", [
    ("runtime.persona.set_context", {"profile_memory": False}),
    ("runtime.persona.set_skills", {"clear_skills": True}),
    (INSTANCE, {"display_name": "New seat"}),
    ("runtime.character.appearance.set", {"mode": "assigned", "asset_reference": "picked",
                                          "portrait": {"mode": "character"}}),
    ("runtime.character.assignment.set", {"mode": "unassigned"}),
])
def test_protected_native_operations_require_review(shipped_neko, method, change):
    seat = _seat(1)
    body = dict(persona_id=NEKO)
    if method == INSTANCE:
        body = dict(persona_instance_id=seat.id)
    if "character" in method:
        body.update(kind="instance", id=seat.id, operation_id="pick", expected_revision=0)
    assert reason(_call(method, {**body, **change})) == "review_required"
    assert PersonaInstanceStore().get(seat.id) == seat


def test_copy_of_a_seat_has_a_new_chat_and_one_destination(shipped_neko):
    from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace
    _seed_workspace()
    seat = _seat(1)
    body = dict(persona_instance_id=seat.id, display_name="Captain Beta")
    plan = dict(mode="new_seat", name="Captain Beta", workspace_id=WORKSPACE, position=[1.0, 2.0])
    review = approval(INSTANCE, body, seat=seat, copy=plan)
    saved = result(_call(INSTANCE, dict(body, review=review)))["identity"]
    new = PersonaInstanceStore().get(saved["target"]["persona_instance_id"])
    assert new.persona_id != NEKO and new.workspace_id == WORKSPACE
    assert new.default_chat_session_id and new.default_chat_session_id != seat.default_chat_session_id
    assert PersonaInstanceStore().get(seat.id) == seat
    assert result(_call(INSTANCE, dict(body, review=review)))["identity"]["target"] == saved["target"]


def test_reopen_does_not_rename_and_approval_is_bound_to_the_seat(shipped_neko):
    seat, other = _seat(1), _seat(2)
    body = dict(persona_instance_id=seat.id, display_name="Captain Beta")
    review = approval(INSTANCE, body, seat=seat)
    store = PersonaInstanceStore()
    bind_chat(store, persona_id=NEKO, persona_instance_id=seat.id, session_id=seat.default_chat_session_id,
                    display_name="New chat title")
    assert store.get(seat.id).display_name == seat.display_name
    assert reason(_call(INSTANCE, dict(body, persona_instance_id=other.id, review=review))) == "target_mismatch"
    assert store.get(other.id).display_name == other.display_name


def test_token_tamper_scope_and_expiry_are_refused_before_any_edit(shipped_neko, monkeypatch):
    import time
    body = dict(persona_id=NEKO, instructions="Scoped review")
    review = approval(PROFILE, body)
    bad = dict(review, token="AAAA" + review["token"][4:])
    assert reason(_call(PROFILE, dict(body, review=bad))) == "review_invalid"
    assert reason(_call(PROFILE, dict(body, review=review, client_scope="e" * 64))) == "scope_denied"
    issued = time.time()
    monkeypatch.setattr(time, "time", lambda: issued + 301)
    assert reason(_call(PROFILE, dict(body, review=review))) == "review_expired"
    assert result(_call(PREVIEW, dict(subject=target(NEKO))))["profile"]["instructions"] is None


def test_shipped_name_can_return_to_its_own_reserved_name(shipped_neko):
    name = AgentStore().get(NEKO).display_name
    result(reviewed(PROFILE, dict(persona_id=NEKO, display_name="Duty lead")))
    restored = result(reviewed(PROFILE, dict(persona_id=NEKO, display_name=name), key="restore-name"))
    assert restored["identity"]["profile"]["display_name"] == name


def test_approved_character_assignment_cannot_be_restored_without_review(shipped_neko):
    seat = _seat(1)
    subject = dict(kind="instance", id=seat.id, persona_id=NEKO)
    method = "runtime.character.assignment.set"
    body = dict(subject, mode="assigned", asset_reference="picked", operation_id="first", expected_revision=0)
    saved = result(reviewed(method, body, seat=seat))
    assert saved["identity"]["profile"]["character_revision"] == saved["revision"] == 1
    second = dict(body, asset_reference="next", operation_id="second", expected_revision=1)
    result(reviewed(method, second, seat=seat, key="second"))
    restore = "runtime.character.assignment.restore_previous"
    back = dict(subject, operation_id="undo", expected_revision=2)
    assert reason(_call(restore, back)) == "review_required"
    changed = result(reviewed(restore, back, seat=seat, key="restore"))
    assert changed["identity"]["profile"]["assignment"]["asset_reference"] == "picked"

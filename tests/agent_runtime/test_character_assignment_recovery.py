"""An agent's character is its record alone, and full-store recovery keeps that one owner.

All writes use the normal command/store owners under the fixture's isolated root.
An office placement or the retired assignment store is never read as a choice
(RT-FU-HERMES-DROPS-ITS-LAST-READERS-OF-RETIRED-CHARACTER-PLACEMENTS-AND-THE-OLD-ASSIGNMENT-STORE).
"""

import base64
import copy
import shutil

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.office import office_actor_path
from agent_runtime.agents import CharacterAssignmentRefused, resolve_character_assignment
from agent_runtime.agents.look.character_assignment_service import write_character_assignment
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.office import OfficeStore
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.store import WorkspaceStore
from agent_runtime.agents import AgentStore
from agent_runtime.serve_methods import handle_request


@pytest.fixture
def recovery_subject(isolate_agent_runtime_root):
    from agent_runtime.install_roots import ensure_install_identity
    ensure_install_identity(roots.store_root())
    persona = AgentPersona(id="recovery_character", display_name="Recovery", role="dev")
    AgentStore().save(persona)
    store = PersonaInstanceStore()
    instances = []
    for suffix in ("aabbccdd", "11223344"):
        instance = PersonaInstance(id=f"personainst_recovery_agent_{suffix}", persona_id=persona.id,
            role="dev", display_name=suffix, runtime_root="",
            current_chat_goal="Keep this goal", skill_overrides=["existing-skill"])
        store.write(instance)
        instances.append(instance)
    workspace = WorkspaceStore().create(name="Recovery office")
    payload = {"persona_id": persona.id, "persona_instance_id": instances[0].id, "items": [
        {"item_id": "recovery_agent_aabbccdd", "persona_id": persona.id, "kind": "agent", "position": [1, 2],
         "pet_slug": "office-pet"},
    ]}
    actor = OfficeStore().upsert_actor(workspace.id, payload)
    return persona, instances, workspace.id, actor, payload


def _record(subject):
    """The saved choice as the agent's (or its template's) own record carries it."""
    stored = PersonaInstanceStore().get(subject["id"]) if subject["kind"] == "instance" else AgentStore().get(subject["id"])
    return stored.character_assignment or {"revision": 0}


def _choice(subject, mode, asset=None, *, operation="chosen"):
    return {**subject, "expected_revision": _record(subject)["revision"],
        "operation_id": operation, "mode": mode, "asset_reference": asset}


def _rpc(method, params):
    return handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params})


def test_an_old_placement_is_no_choice_and_the_first_pick_saves_at_revision_one(recovery_subject):
    """The consumer is the character editor: it reads the record, then saves at the revision it read.

    Mutations: refuse a first write that carries no inventory fingerprint (``write_character_assignment``) -> the
    first ``set`` is refused, red; refuse an office write that changes an item's character (``upsert_actor_outcome``)
    -> the office edit raises, red.
    """
    persona, instances, workspace, actor, payload = recovery_subject
    subject = {"kind": "instance", "id": instances[0].id, "persona_id": persona.id}
    actor_path = office_actor_path(workspace, actor.actor_key)
    original = actor_path.read_bytes()
    retired = roots.store_root() / "persona_assignments"  # a profile may still hold the retired store
    retired.mkdir(parents=True, exist_ok=True)
    (retired / "assign_old.json").write_text(
        '{"persona_instance_id": "%s", "pet_slug": "retired-pet"}' % subject["id"], encoding="utf-8")
    assert OfficeStore().get_actor(workspace, actor.actor_key).items[0].pet_slug == "office-pet"  # positive control

    assert PersonaInstanceStore().get(subject["id"]).character_assignment is None
    saved = _rpc("runtime.character.assignment.set", {**subject, "expected_revision": 0,
        "operation_id": "first", "mode": "assigned", "asset_reference": "picked-pet"})["result"]
    assert saved["revision"] == 1
    assert saved["assignment"]["asset_reference"] == "picked-pet"
    assert actor_path.read_bytes() == original
    assert PersonaInstanceStore().get(instances[1].id).character_assignment is None

    # Break matrix: a stale editor is refused.
    stale = _rpc("runtime.character.assignment.set", {**subject, "expected_revision": 0,
        "operation_id": "stale", "mode": "assigned", "asset_reference": "other"})
    assert stale["error"]["data"]["reason"] == "stale_character_revision"
    # An office edit of the placement's character is only office data now: accepted, the record unchanged.
    moved = copy.deepcopy(payload)
    moved["items"][0]["pet_slug"] = "office-edit"
    OfficeStore().upsert_actor(workspace, moved, expect_revision=actor.revision)
    assert PersonaInstanceStore().get(subject["id"]).character_assignment == saved["assignment"]


@pytest.mark.parametrize("mode, asset", [("inherit", None), ("unassigned", None), ("assigned", "existing-pet")])
def test_record_aware_recovery_preserves_choices_and_settings(recovery_subject, tmp_path, monkeypatch, mode, asset):
    persona, instances, _workspace, _actor, _payload = recovery_subject
    subject = {"kind": "instance", "id": instances[0].id, "persona_id": persona.id}
    default_subject = {"kind": "persona", "id": persona.id, "persona_id": persona.id}
    write_character_assignment(_choice(default_subject, "assigned", "persona-pet"))
    request = _choice(subject, mode, asset)
    ack = write_character_assignment(request)
    root = roots.store_root()
    assert root.is_relative_to(tmp_path)
    profile_home = tmp_path / "profiles" / "existing-profile"
    monkeypatch.setenv("HERMES_HOME", str(profile_home))
    monkeypatch.setenv("HERMES_PROFILE", "existing-profile")
    portrait = profile_home / "assets" / "avatar.png"
    portrait.parent.mkdir(parents=True, exist_ok=True)
    portrait_bytes = b"\x89PNG\r\n\x1a\nexisting custom portrait: keep independent of character"
    portrait.write_bytes(portrait_bytes)
    # This is a quiescent full-store recovery checkpoint, AFTER acknowledged edits.
    # Restoring an older backup would discard those edits and is not tested
    # or advertised as safe rollback.
    checkpoint = tmp_path / "recovery-checkpoint"
    shutil.copytree(root, checkpoint)
    profile_checkpoint = tmp_path / "profile-checkpoint"
    shutil.copytree(profile_home, profile_checkpoint)
    original_files = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    store = PersonaInstanceStore()
    later = store.get(subject["id"])
    later.current_chat_goal = "Simulated damaged generation"
    store.update(later)
    shutil.copytree(checkpoint, root, dirs_exist_ok=True)
    shutil.copytree(profile_checkpoint, profile_home, dirs_exist_ok=True)
    assert all((root / name).read_bytes() == value for name, value in original_files.items())
    restarted = PersonaInstanceStore().get(subject["id"])
    assert restarted.character_assignment == ack["assignment"]
    assert (restarted.persona_id, restarted.current_chat_goal, restarted.skill_overrides) == (
        persona.id, "Keep this goal", ["existing-skill"])
    assert resolve_character_assignment(restarted, AgentStore().get(persona.id))["asset_reference"] == (
        "persona-pet" if mode == "inherit" else asset)
    assert write_character_assignment(request) == ack
    with pytest.raises(CharacterAssignmentRefused, match="current assignment"):
        write_character_assignment({**subject, "expected_revision": 0,
            "operation_id": "stale-editor", "mode": "assigned", "asset_reference": "wrong"})
    assert portrait.read_bytes() == portrait_bytes
    portrait_reply = handle_request({"jsonrpc": "2.0", "id": "portrait", "method": "runtime.profiles.avatar",
        "params": {"profile": "existing-profile"}})["result"]
    assert portrait_reply["ok"] is True
    assert base64.b64decode(portrait_reply["data_base64"]) == portrait_bytes

"""F8c through the real RPC dispatcher, including both sides of each durable write."""

from agent_runtime.chats import add_instance
import pytest

from agent_runtime.agents import PersonaInstanceStore, persona_instance_path
from agent_runtime.agents.create.agent_create import perform
from agent_runtime.agents.identity.persona_assignments import independent
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.office import OfficeStore
from tests.agent_runtime.test_agent_duplicate_in_one_step import NEKO, shipped_neko
from tests.agent_runtime.test_serve_rpc_agent_create import (
    WORKSPACE, _actors, _call, _instances, _seed_workspace, qa_persona,
)
from tests.agent_runtime.test_serve_rpc_agent_place import _place


@pytest.fixture
def create(qa_persona):
    _seed_workspace()
    return {"persona_id": "qa", "workspace_id": WORKSPACE, "placement_id": "qa_map_agent_3",
            "request_id": "map-gesture", "display_name": "Map reporter",
            "install_id": ensure_install_identity(roots.store_root()).install_id}


def test_request_id_and_original_key_share_one_scoped_gesture(create):
    first = _call(create)["result"]
    assert first["request_id"] == create["request_id"]
    assert first["install_id"] == create["install_id"]
    assert first["realm_id"] is None
    assert _call(dict(create, correlation_id="different"))["result"]["idempotent_replay"]
    old = dict(create)
    old["idempotency_key"] = old.pop("request_id")
    old.pop("install_id")
    assert _call(old)["result"]["persona_instance_id"] == first["persona_instance_id"]
    assert _place(old)["error"]["data"]["reason"] == "idempotency_conflict"
    for diff in ({"position": [1, 2]}, {"skills": []}, {"display_name": "Other"},
                 {"folder": "Elsewhere"}, {"placement_id": "qa_map_agent_4"}):
        assert _call(dict(create, **diff))["error"]["data"]["reason"] == "idempotency_conflict"
    assert _call(dict(create, request_id="other"))["error"]["data"]["reason"] == "placement_conflict"
    assert len(_instances()) == len(_actors()) == 1


def test_invalid_installation_realm_aim_or_key_writes_nothing(create):
    for diff, reason in [
        ({"idempotency_key": "second"}, "invalid_params"),
        ({"install_id": None}, "invalid_params"),
        ({"install_id": "other"}, "installation_changed"),
        ({"realm_id": "wrong"}, "workspace_realm_mismatch"),
        ({"position": [1, 2, 3]}, "position_invalid"),
        ({"position": [1, "2"]}, "position_invalid"),
        ({"skills": [123]}, "skills_invalid"),
        ({"persona_id": "qa!"}, "invalid_params"),
        ({"source_instance_id": "personainst_missing"}, "instance_not_found"),
    ]:
        assert _call(dict(create, **diff))["error"]["data"]["reason"] == reason
    assert not _instances() and not _actors()


def test_preexisting_seat_cannot_be_rebound_by_create_or_place(create, monkeypatch):
    seat = add_instance(PersonaInstanceStore(),
        persona_id="qa", placement_id=create["placement_id"], workspace_id=WORKSPACE, display_name="Original",
    )
    before = persona_instance_path(seat.id).read_bytes()
    monkeypatch.setattr(OfficeStore, "upsert_actor", lambda *args, **kwargs: pytest.fail("placement reached"))
    assert _call(create)["error"]["data"]["reason"] == "placement_conflict"
    place = dict(persona_id="qa", placement_id=create["placement_id"], workspace_id=WORKSPACE,
                 display_name="Other", idempotency_key="place-key")
    assert _place(place)["error"]["data"]["reason"] == "placement_conflict"
    assert persona_instance_path(seat.id).read_bytes() == before


def test_compensation_never_retires_a_replaced_instance(create, monkeypatch):
    store = PersonaInstanceStore()
    seat_id = "personainst_" + create["placement_id"]

    def lose_placement(*args, **kwargs):
        # A different incarnation at the same path, persona and workspace.
        current = store.get(seat_id)
        current.default_chat_session_id = "another-chat"
        store.update(current)
        raise OSError("office interrupted")

    monkeypatch.setattr(OfficeStore, "upsert_actor", lose_placement)
    data = _call(create)["error"]["data"]
    assert data["rolled_back"] is False
    assert store.get(seat_id).default_chat_session_id == "another-chat"
    assert store.retired_instance_archive_path(seat_id) is None
    assert _call(create)["error"]["data"]["rolled_back"] is False


def test_death_before_minted_receipt_recovers_the_original_chat(create, monkeypatch):
    from agent_runtime.agents import agent_create_reservations

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(agent_create_reservations.AgentCreateReservation, "mark_instance_minted", interrupt)
        with pytest.raises(KeyboardInterrupt):
            _call(create)
    assert not _actors()
    seat, = _instances().values()
    before = persona_instance_path(seat.id).read_bytes()
    result = _call(create)["result"]
    assert result["default_chat_session_id"] == seat.default_chat_session_id
    assert persona_instance_path(seat.id).read_bytes() == before
    assert len(_instances()) == len(_actors()) == 1


@pytest.mark.parametrize("fault", [OSError, KeyboardInterrupt])
def test_lost_placement_ack_recovers_without_second_write(create, monkeypatch, fault):
    original = OfficeStore.upsert_actor

    def lost(*args, **kwargs):
        original(*args, **kwargs)
        raise fault

    with monkeypatch.context() as patch:
        patch.setattr(OfficeStore, "upsert_actor", lost)
        if fault is KeyboardInterrupt:
            with pytest.raises(KeyboardInterrupt):
                _call(create)
        else:
            assert _call(create)["result"]["revision"] == 1
    monkeypatch.setattr(OfficeStore, "upsert_actor", lambda *args, **kwargs: pytest.fail("duplicate placement"))
    assert _call(create)["result"]["revision"] == 1
    assert len(_actors()) == len(_instances()) == 1


def test_unverified_receipt_cannot_resume_or_compensate(create, monkeypatch):
    import json
    from agent_runtime.agents import agent_create_reservations_dir

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(OfficeStore, "upsert_actor", interrupt)
        with pytest.raises(KeyboardInterrupt):
            _call(create)
    path, = agent_create_reservations_dir().glob("*.json")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    del receipt["artifacts"]["instance_hash"]
    path.write_text(json.dumps(receipt), encoding="utf-8")
    seat, = _instances().values()
    before = persona_instance_path(seat.id).read_bytes()
    assert _call(create)["error"]["data"]["reason"] == "reservation_corrupt"
    assert not _actors()
    assert persona_instance_path(seat.id).read_bytes() == before


def test_seatless_profile_template_with_a_real_profile_is_a_valid_source(create):
    from hermes_cli.profiles import get_profile_dir

    home = get_profile_dir("map-source")
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}", encoding="utf-8")
    (home / "SOUL.md").write_text("The source identity.", encoding="utf-8")
    from tests.agent_runtime.persona_samples import save_discovered_profile_persona

    save_discovered_profile_persona("map-source")
    result = _call(dict(create, persona_id="profile_map-source"))["result"]
    assert result["profile_id"] != "map-source"
    assert (get_profile_dir(result["profile_id"]) / "SOUL.md").read_text(encoding="utf-8").strip() == "The source identity."


def test_same_key_after_a_crash_before_seat_creation_owns_the_profile_and_placement(create, monkeypatch):
    from agent_runtime.agents import AgentStore

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    before = {agent.id for agent in AgentStore().list_all()}
    with monkeypatch.context() as patch:
        patch.setattr(perform, "add_instance", interrupt)
        patch.setattr(independent, "add_instance", interrupt)
        with pytest.raises(KeyboardInterrupt):
            _call(create)
    created, = {agent.id for agent in AgentStore().list_all()} - before
    assert not _instances()
    assert _call(dict(create, request_id="other"))["error"]["data"]["reason"] == "placement_conflict"
    result = _call(create)["result"]
    assert result["persona_id"] == created
    assert len(_actors()) == len(_instances()) == 1


@pytest.mark.parametrize("override", [{"skills": []}, {"display_name": "Custom seat"}])
def test_shipped_placement_overrides_require_review_and_replay_once(shipped_neko, override):
    from tests.agent_runtime.test_identity_edits import approval

    from agent_runtime.store import RealmStore, WorkspaceStore

    _seed_workspace()
    workspace = WorkspaceStore().get(WORKSPACE)
    realm = RealmStore().create(name="Placement")
    realm.agent_publish_mode = "selected"
    realm.agent_selection = []
    RealmStore().save(realm)
    workspace.realm_id = realm.id
    WorkspaceStore().save(workspace)
    params = dict(persona_id=NEKO, workspace_id=WORKSPACE, placement_id="neko_map_agent_12",
                  idempotency_key="neko-map-gesture", **override)
    before = set(_instances())
    assert _place(params)["error"]["data"]["reason"] == "review_required"
    assert set(_instances()) == before
    review = approval("runtime.agent.place", params)
    reply = _place(dict(params, review=review))
    assert "result" in reply, reply
    seat = _instances()[reply["result"]["persona_instance_id"]]
    assert seat.realm_id == realm.id
    assert seat.skill_overrides == override.get("skills")
    if "display_name" in override:
        assert seat.display_name == override["display_name"]
    assert _place(dict(params, review=review))["result"]["idempotent_replay"]

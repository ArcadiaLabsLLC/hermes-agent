"""F8c through the real RPC dispatcher, including both sides of each durable write."""

from agent_runtime.chat_binding import add_instance
import pytest

from agent_runtime.agents import PersonaInstanceStore, persona_instance_path
from agent_runtime.agent_lifecycle import perform
from agent_runtime.agent_lifecycle import independent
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
    for diff in ({"position": [1, 2]}, {"display_name": "Other"},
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


def _on_write(monkeypatch, act):
    """Run ``act(original, *args, **kwargs)`` in place of the desk's write; the dry run stays the real one."""

    original = OfficeStore.upsert_actor

    def upsert(*args, **kwargs):
        return original(*args, **kwargs) if kwargs.get("dry_run") else act(original, *args, **kwargs)

    monkeypatch.setattr(OfficeStore, "upsert_actor", upsert)


def _die(*args, **kwargs):
    raise KeyboardInterrupt


def _half_made(create, monkeypatch):
    """Hermes dies between the seat and its desk; the seat it left."""

    with monkeypatch.context() as patch:
        _on_write(patch, _die)
        with pytest.raises(KeyboardInterrupt):
            _call(create)
    assert not _actors()
    seat, = _instances().values()
    return seat


def test_a_press_cut_short_before_its_desk_is_finished_by_the_same_press(create, monkeypatch):
    seat = _half_made(create, monkeypatch)
    before = persona_instance_path(seat.id).read_bytes()
    result = _call(create)["result"]
    assert result["default_chat_session_id"] == seat.default_chat_session_id
    assert persona_instance_path(seat.id).read_bytes() == before
    assert len(_instances()) == len(_actors()) == 1


def test_a_half_made_agent_the_person_renamed_is_finished_under_its_new_name(create, monkeypatch):
    seat = _half_made(create, monkeypatch)
    PersonaInstanceStore().patch_fields(seat.id, display_name="Renamed by the person")
    assert _call(create)["result"]["display_name"] == "Renamed by the person"
    assert len(_instances()) == len(_actors()) == 1


def test_a_half_made_seat_that_cannot_be_read_is_kept_and_named(create, monkeypatch):
    seat = _half_made(create, monkeypatch)
    path = persona_instance_path(seat.id)
    kept = path.read_bytes()
    path.write_text("{torn", encoding="utf-8")
    data = _call(create)["error"]["data"]
    assert (data["reason"], data["rolled_back"], data["persona_instance_id"]) == ("reserved_instance_missing", False, seat.id)
    path.write_bytes(kept)
    assert _call(create)["result"]["persona_instance_id"] == seat.id
    assert len(_instances()) == len(_actors()) == 1


@pytest.mark.parametrize("fault", [OSError, KeyboardInterrupt])
def test_lost_placement_ack_recovers_without_second_write(create, monkeypatch, fault):
    def lost(original, *args, **kwargs):
        original(*args, **kwargs)
        raise fault

    with monkeypatch.context() as patch:
        _on_write(patch, lost)
        if fault is KeyboardInterrupt:
            with pytest.raises(KeyboardInterrupt):
                _call(create)
        else:
            assert _call(create)["result"]["revision"] == 1
    _on_write(monkeypatch, lambda *args, **kwargs: pytest.fail("duplicate placement"))
    assert _call(create)["result"]["revision"] == 1
    assert len(_actors()) == len(_instances()) == 1


@pytest.mark.parametrize("answered", [True, False])
def test_a_second_press_while_the_first_still_runs_makes_no_second_agent(create, monkeypatch, answered):
    """Two real calls at once. The second waits for the first, then gets its answer, or finishes it when the first
    never answered."""

    import threading

    from agent_runtime.agents import AgentStore
    from agent_runtime.agent_lifecycle import agent_create_reservations

    agents = len(AgentStore().list_all())
    writing, pressed = threading.Event(), threading.Event()

    def slow(original, *args, **kwargs):
        writing.set()
        assert pressed.wait(30)
        return original(*args, **kwargs)

    _on_write(monkeypatch, slow)
    if not answered:
        finish, died = agent_create_reservations.AgentCreateReservation.finish, []

        def lose_first(self, result):
            if not died:
                died.append(True)
                raise RuntimeError("the first answer is lost")
            finish(self, result)

        monkeypatch.setattr(agent_create_reservations.AgentCreateReservation, "finish", lose_first)
    replies = {}

    def press(name):
        try:
            replies[name] = _call(create)
        except RuntimeError as exc:
            replies[name] = exc

    first = threading.Thread(target=press, args=("first",))
    first.start()
    assert writing.wait(30)
    second = threading.Thread(target=press, args=("second",))
    second.start()
    second.join(0.5)
    assert second.is_alive(), "the second press did not wait for the first"
    pressed.set()
    first.join(60), second.join(60)
    seat, = _instances().values()
    assert len(_actors()) == 1 and len(AgentStore().list_all()) == agents + 1
    assert replies["second"]["result"]["persona_instance_id"] == seat.id
    assert replies["second"]["result"]["idempotent_replay"] is answered


def _refused_desk(monkeypatch, press):
    from agent_runtime.vocabulary import SyncConflict

    def conflict(*args, **kwargs):
        raise SyncConflict("unresolved realm sync sidecar")

    with monkeypatch.context() as patch:
        patch.setattr(OfficeStore, "upsert_actor", conflict)
        data = press()["error"]["data"]
    assert (data["reason"], data["phase"], data["rolled_back"]) == ("placement_failed", "placement", True)


def test_a_refused_desk_makes_nothing_and_the_same_press_works_later(create, monkeypatch):
    from agent_runtime.agents import AgentStore
    from hermes_cli.profiles import list_profiles

    def standing():
        return {a.id for a in AgentStore().list_all()}, {p.name for p in list_profiles()}, set(_instances())

    before = standing()
    _refused_desk(monkeypatch, lambda: _call(create))
    assert standing() == before and not _actors()
    assert "result" in _call(create)
    assert len(_instances()) == len(_actors()) == 1


def test_adding_another_seat_works_after_a_refusal_and_leaves_the_first_alone(create, monkeypatch):
    """The gesture with no spot aimed: Eternia sends the same key again until it succeeds."""

    another = dict(persona_id="qa", workspace_id=WORKSPACE, idempotency_key="add-another-one")
    first = _place(dict(another, idempotency_key="the-first-one"))["result"]
    path = persona_instance_path(first["persona_instance_id"])
    before = path.read_bytes(), _actors()[first["actor_key"]].revision
    _refused_desk(monkeypatch, lambda: _place(another))
    assert set(_instances()) == {first["persona_instance_id"]}
    assert _place(another)["result"]["persona_instance_id"] != first["persona_instance_id"]
    assert len(_instances()) == len(_actors()) == 2
    assert (path.read_bytes(), _actors()[first["actor_key"]].revision) == before


def test_a_desk_that_fails_after_the_seat_is_made_says_so_and_the_same_press_finishes(create, monkeypatch):
    def full(*args, **kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        _on_write(patch, full)
        data = _call(create)["error"]["data"]
    seat, = _instances().values()
    assert (data["reason"], data["rolled_back"], data["persona_instance_id"]) == ("placement_failed", False, seat.id)
    assert "SAME idempotency_key" in data["next_expected"]
    assert _call(create)["result"]["persona_instance_id"] == seat.id
    assert len(_instances()) == len(_actors()) == 1


@pytest.mark.parametrize("seated", [True, False])
def test_a_receipt_of_the_older_shape_never_ends_in_a_second_agent(create, seated):
    """It is not read. The agent it made stands, so the same press is refused in plain words."""

    import json

    from agent_runtime.agents import AgentStore, agent_create_reservations_dir

    press = create if seated else {k: v for k, v in create.items() if k not in {"workspace_id", "placement_id"}}
    assert "result" in _call(press)
    path, = agent_create_reservations_dir().glob("*.json")
    path.write_text(json.dumps({"schema_version": 2, "state": "done", "result": {}}), encoding="utf-8")
    agents, seats = len(AgentStore().list_all()), len(_instances())
    error = _call(press)["error"]
    assert (error["data"]["reason"], error["data"]["rolled_back"]) == ("placement_conflict", True)
    assert "already made" in error["message"]
    assert (len(AgentStore().list_all()), len(_instances())) == (agents, seats)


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


@pytest.mark.parametrize("override", [{"display_name": "Custom seat"}])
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
    assert seat.display_name == override["display_name"]
    assert _place(dict(params, review=review))["result"]["idempotent_replay"]

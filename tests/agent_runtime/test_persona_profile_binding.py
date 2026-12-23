"""The persona ⇄ Hermes-profile rebind chokepoint.

Covers the defects that made an ad-hoc ``AgentStore.save`` rebind unsafe
(live incident 2026-07-25): silent config/store divergence and an ``agent list``
``profile`` column that structurally could not report the binding it was named
after; and that a rebind moves every placement of the persona at once (an
instance holds no profile of its own).
"""

from __future__ import annotations

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agent_edits import REBIND_EVENT_TYPE, PersonaProfileRebindError, binding_files, rebind_persona_profile
from agent_runtime.realm_sync import resolve_realm_sync_artifacts
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.agents import AgentStore
from hermes_time import now
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy
from tests.agent_runtime.event_rows import newest_events


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
def profiles(tmp_path, monkeypatch):
    """Two real profile homes under an isolated HERMES_HOME."""

    home = tmp_path / "hermes-home"
    for name in ("alpha", "beta"):
        profile = home / "profiles" / name
        (profile / "memories").mkdir(parents=True, exist_ok=True)
        (profile / "config.yaml").write_text("model: {}\n", encoding="utf-8")
        (profile / "memories" / "MEMORY.md").write_text(f"# {name} memory\n", encoding="utf-8")
        (profile / "SOUL.md").write_text(f"{name} soul\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    return home


def _persona(**overrides) -> AgentPersona:
    fields = {
        "id": "widget",
        "display_name": "Widget Agent",
        "role": "dev",
        "hermes_profile": "alpha",
        "include_profile_memory": True,
    }
    fields.update(overrides)
    return AgentPersona(**fields)


def _seed(persona: AgentPersona, *, placements: tuple[str, ...] = ("agent_aaa", "agent_bbb")) -> AgentPersona:
    """Persist the persona plus its canonical channel and placement rows."""

    saved = AgentStore().save(persona)
    store = PersonaInstanceStore()
    mint_hidden_copy(store=store, persona=saved)
    for suffix in placements:
        store.write(
            PersonaInstance(
                id=f"personainst_{saved.id}_{suffix}",
                persona_id=saved.id,
                role=saved.role,
                display_name=saved.display_name,
                runtime_root=str(roots.store_root()),
                mode="chat",
                updated_at=now(),
            )
        )
    return saved


def _store_bytes() -> dict[str, bytes]:
    root = roots.store_root()
    if not root.exists():
        return {}
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


# --------------------------------------------------------------------------- #
# 2. busy classifier  [pure table]
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# 3. every placement follows its persona
# --------------------------------------------------------------------------- #
def test_a_rebind_moves_every_placement_of_the_persona_at_once(profiles):
    from agent_runtime.agent_views import read_persona_instance_list
    from agent_runtime.agents import persona_instances_dir

    _seed(_persona())
    instance_files = {path.name: path.read_bytes() for path in persona_instances_dir().glob("*.json")}

    rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    # MUTATION: answer ``profile_id`` from anything but the persona (a copy stamped at placement) and this reddens.
    rows = {row["persona_instance_id"]: row["profile_id"] for row in read_persona_instance_list()}
    assert rows["personainst_widget_agent_aaa"] == rows["personainst_widget_agent_bbb"] == "beta"
    assert {path.name: path.read_bytes() for path in persona_instances_dir().glob("*.json")} == instance_files


def test_a_desk_still_opens_its_agent_after_the_profile_changed(profiles):
    from agent_runtime.install_roots import ensure_install_identity
    from tests.agent_runtime.placed_agent import WORKSPACE, rpc
    from tests.agent_runtime.office_seed import seed_workspace_record

    AgentStore().save(_persona())
    seed_workspace_record(WORKSPACE)
    placed = rpc("runtime.agent.place", {"persona_id": "widget", "workspace_id": WORKSPACE, "idempotency_key": "desk"})
    desk = {"kind": "placement", "workspace_id": WORKSPACE, "placement_id": placed["result"]["placement_id"]}
    rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    # MUTATION: compare the profile the desk was placed with and this answers ``target_mismatch``.
    answer = rpc("runtime.persona.instance.resolve", {
        "install_id": ensure_install_identity(roots.store_root()).install_id, "targets": [desk]})["result"]["resolutions"][0]
    assert answer["status"] == "resolved" and answer["target"]["persona_id"] == "widget", answer


def test_rebind_leaves_other_personas_instances_alone(profiles):
    _seed(_persona())
    other = AgentStore().save(_persona(id="gadget", display_name="Gadget Agent"))
    mint_hidden_copy(store=PersonaInstanceStore(), persona=other)

    rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert AgentStore().get("gadget").hermes_profile == "alpha"


# --------------------------------------------------------------------------- #
# 4. busy refusal
# --------------------------------------------------------------------------- #
def test_rebind_refuses_while_a_turn_is_in_flight_and_writes_nothing(profiles, monkeypatch):
    _seed(_persona())
    monkeypatch.setattr(PersonaInstanceStore, "turn_in_flight", lambda self, instance: instance.id.endswith("bbb"))
    before = _store_bytes()

    with pytest.raises(PersonaProfileRebindError) as excinfo:
        rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert excinfo.value.code == "instances_busy"
    assert [(row["persona_instance_id"], row["reason"]) for row in excinfo.value.details["busy_instances"]] == [
        ("personainst_widget_agent_bbb", "live_binding")]
    assert _store_bytes() == before  # a busy row blocks the whole operation


# --------------------------------------------------------------------------- #
# 5. --dry-run
# --------------------------------------------------------------------------- #
def test_dry_run_leaves_the_store_byte_identical_and_emits_nothing(profiles):
    _seed(_persona())
    before = _store_bytes()
    events_before = len(newest_events(10_000))

    result = rebind_persona_profile("widget", profile="beta", dry_run=True, realm_artifacts=resolve_realm_sync_artifacts)

    assert result["dry_run"] is True
    assert result["changed"] is True
    assert _store_bytes() == before
    assert len(newest_events(10_000)) == events_before
    assert AgentStore().get("widget").hermes_profile == "alpha"


def test_dry_run_still_refuses_an_invalid_target(profiles):
    _seed(_persona())

    with pytest.raises(PersonaProfileRebindError) as excinfo:
        rebind_persona_profile("widget", profile="nope", dry_run=True, realm_artifacts=resolve_realm_sync_artifacts)

    assert excinfo.value.code == "profile_missing"


# --------------------------------------------------------------------------- #
# 6. typed event
# --------------------------------------------------------------------------- #
def test_rebind_emits_one_registered_event(profiles):
    from agent_runtime.vocabulary import allowed_event_types, validate_event_payload

    assert REBIND_EVENT_TYPE in allowed_event_types()
    _seed(_persona())

    rebind_persona_profile("widget", profile="beta", actor="tester", realm_artifacts=resolve_realm_sync_artifacts)

    events = [event for event in newest_events(50) if event.type == REBIND_EVENT_TYPE]
    assert len(events) == 1
    payload = events[0].payload
    assert validate_event_payload(REBIND_EVENT_TYPE, payload) == ()
    assert payload["persona_id"] == "widget"
    assert payload["from_profile"] == "alpha"
    assert payload["to_profile"] == "beta"
    assert payload["actor"] == "tester"
    # The persona write still rides the sanctioned store path.
    assert any(event.type == "persona.updated" for event in newest_events(50))


# --------------------------------------------------------------------------- #
# 7. preflight refusals
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "persona_id,profile,expected_code",
    [
        ("widget", "", "invalid_value"),
        ("widget", "definitely-missing", "profile_missing"),
        ("ghost", "beta", "persona_not_persisted"),
        ("profile_alpha", "beta", "persona_not_persisted"),
        ("", "beta", "persona_not_persisted"),
    ],
)
def test_preflight_refusals_are_typed(profiles, persona_id, profile, expected_code):
    _seed(_persona())

    with pytest.raises(PersonaProfileRebindError) as excinfo:
        rebind_persona_profile(persona_id, profile=profile, realm_artifacts=resolve_realm_sync_artifacts)

    assert excinfo.value.code == expected_code
    assert AgentStore().get("widget").hermes_profile == "alpha"


def test_profile_not_ready_is_refused(profiles, monkeypatch):
    from agent_runtime.agent_readiness import profile_context
    from agent_runtime.install_roots import PersonaProfileBinding

    _seed(_persona())

    def _not_ready(persona):
        if persona.hermes_profile == "beta":
            return PersonaProfileBinding(
                persona_id=persona.id,
                hermes_profile="beta",
                profile_home=None,
                readiness="missing_profile",
                summary="Hermes profile 'beta' does not exist",
            )
        return PersonaProfileBinding(
            persona_id=persona.id, hermes_profile=persona.hermes_profile, profile_home=None
        )

    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.resolve_persona_profile", _not_ready)

    with pytest.raises(PersonaProfileRebindError) as excinfo:
        rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert excinfo.value.code == "profile_not_ready"
    assert excinfo.value.details["readiness"] == "missing_profile"


# --------------------------------------------------------------------------- #
# 8. consequence report
# --------------------------------------------------------------------------- #
def test_binding_files_resolve_against_the_new_profile_home(profiles):
    persona = _seed(_persona())

    result = rebind_persona_profile("widget", profile="beta", dry_run=True, realm_artifacts=resolve_realm_sync_artifacts)
    files = result["binding_files"]

    assert files["hermes_profile"] == "beta"
    assert files["soul"]["path"].replace("\\", "/").endswith("profiles/beta/SOUL.md")
    assert files["soul"]["exists"] is True
    assert files["profile_memory"]["path"].replace("\\", "/").endswith("profiles/beta/memories/MEMORY.md")
    assert files["profile_memory"]["exists"] is True
    assert result["previous_binding_files"]["hermes_profile"] == "alpha"
    # Opt-in only: a persona that does not include core context files gets no
    # core_context block rather than a path the runtime will never load.
    assert "core_context" not in files
    assert binding_files(persona)["hermes_profile"] == "alpha"


#: ``_persona()``'s profile holds a ``SOUL.md`` and it opts into
#: profile memory, so its published profile-file set is exactly these two
#: destinations. Pinned as literal strings on purpose: this delta IS the
#: ``agent set-profile`` confirmation output, and the way it broke on 2026-07-25
#: was by silently going EMPTY when the publish grammar moved. A "something
#: appeared" assertion would not have caught that — `next(...)` raising
#: StopIteration was the only signal.
_ALPHA_PATHS = [
    "store/profile_files/alpha/SOUL.md",
    "store/profile_files/alpha/memories/MEMORY.md",
]
_BETA_PATHS = [
    "store/profile_files/beta/SOUL.md",
    "store/profile_files/beta/memories/MEMORY.md",
]


def test_realm_artifact_delta_reports_the_paths_that_move(profiles):
    _seed(_persona())
    realm = RealmStore().create(name="Test Realm")
    WorkspaceStore().create(name="Team", agent_ids=["widget"], realm_id=realm.id)

    preview = rebind_persona_profile("widget", profile="beta", dry_run=True, realm_artifacts=resolve_realm_sync_artifacts)
    projected = preview["realm_artifact_delta"]
    assert projected["measured"] is False
    projected_realm = next(row for row in projected["realms"] if row["realm_id"] == realm.id)
    assert projected_realm["disappears"] == _ALPHA_PATHS
    assert projected_realm["appears"] == _BETA_PATHS

    applied = rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)["realm_artifact_delta"]
    assert applied["measured"] is True
    measured_realm = next(row for row in applied["realms"] if row["realm_id"] == realm.id)
    # The MEASURED apply must land on exactly what the operator confirmed.
    assert measured_realm["disappears"] == _ALPHA_PATHS
    assert measured_realm["appears"] == _BETA_PATHS


def test_projected_delta_drops_an_artifact_the_new_profile_cannot_back(profiles):
    """A memory file that does not exist under the new home does NOT reappear."""

    (profiles / "profiles" / "beta" / "memories" / "MEMORY.md").unlink()
    _seed(_persona())
    realm = RealmStore().create(name="Test Realm")
    WorkspaceStore().create(name="Team", agent_ids=["widget"], realm_id=realm.id)

    preview = rebind_persona_profile("widget", profile="beta", dry_run=True, realm_artifacts=resolve_realm_sync_artifacts)
    row = next(item for item in preview["realm_artifact_delta"]["realms"] if item["realm_id"] == realm.id)

    assert row["disappears"] == _ALPHA_PATHS
    # Beta cannot back the memory file, so ONLY the SOUL reappears.
    assert row["appears"] == ["store/profile_files/beta/SOUL.md"]
    assert "store/profile_files/beta/memories/MEMORY.md" not in row["appears"]


def test_a_no_op_rebind_writes_nothing_and_emits_nothing(profiles):
    """Already bound: no store write, no watermark noise."""

    _seed(_persona(hermes_profile="beta"))
    before = _store_bytes()
    events_before = len(newest_events(10_000))

    result = rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert result["ok"] is True
    assert result["changed"] is False
    assert result["persona_changed"] is False
    assert _store_bytes() == before
    assert len(newest_events(10_000)) == events_before

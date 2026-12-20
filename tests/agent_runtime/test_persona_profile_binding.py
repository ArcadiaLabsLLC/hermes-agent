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
from agent_runtime.store import config as runtime_config
from tests._downstream.split_package_source import patch_where_bound
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agents import BINDING_SOURCE_CONFIG, BINDING_SOURCE_STORE, BINDING_SOURCE_UNBOUND, BUSY_ACTIVE_RUN, BUSY_ASSIGNMENT_IN_FLIGHT, BUSY_LIVE_BINDING, BUSY_NON_IDLE_STATE, REBIND_EVENT_TYPE, PersonaProfileRebindError, binding_files, binding_index, instance_busy_reason, rebind_persona_profile, resolve_effective_binding
from agent_runtime.vocabulary import WorkerSessionState
from agent_runtime.realm_sync import resolve_realm_sync_artifacts
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.agents import AgentStore
from hermes_time import now
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy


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
                state=WorkerSessionState.IDLE,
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
# 1. (config says X, store says Y) -> effective binding  [pure table]
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "config_profile,store_profile,config_declared,store_row_present,expected_effective,expected_source,expected_diverged",
    [
        # The live incident: config.yaml said `neko`, the store said `base`, and
        # ensure_persisted_personas resolved {**catalog, **stored} store-wins.
        ("neko", "base", True, True, "base", BINDING_SOURCE_STORE, True),
        # Agreement is the healthy case.
        ("neko", "neko", True, True, "neko", BINDING_SOURCE_STORE, False),
        # A stored record wins WHOLESALE, not per field: an empty stored binding
        # still beats a config that names one (persona inherits the active profile).
        ("neko", None, True, True, None, BINDING_SOURCE_STORE, True),
        # No stored row at all -> the config catalog is the binding, no divergence.
        ("neko", "base", True, False, "neko", BINDING_SOURCE_CONFIG, False),
        # Store-only persona: config has no opinion, so this is not a disagreement.
        (None, "base", False, True, "base", BINDING_SOURCE_STORE, False),
        # Neither side binds anything.
        (None, None, False, False, None, BINDING_SOURCE_UNBOUND, False),
        # Whitespace is not a binding.
        ("  ", "  ", True, True, None, BINDING_SOURCE_STORE, False),
    ],
)
def test_effective_binding_table(
    config_profile,
    store_profile,
    config_declared,
    store_row_present,
    expected_effective,
    expected_source,
    expected_diverged,
):
    binding = resolve_effective_binding(
        "widget",
        config_profile=config_profile,
        store_profile=store_profile,
        config_declared=config_declared,
        store_row_present=store_row_present,
    )

    assert binding.effective_profile == expected_effective
    assert binding.source == expected_source
    assert binding.diverged is expected_diverged


def test_binding_index_reports_the_config_store_disagreement(profiles, monkeypatch):
    _seed(_persona(hermes_profile="beta"))

    class _Cfg:
        personas: dict = {}

    def _catalog(_cfg=None):
        return [_persona(hermes_profile="alpha")]

    patch_where_bound(monkeypatch, runtime_config, "persona_records_from_config", _catalog)
    patch_where_bound(monkeypatch, runtime_config, "load_agent_runtime_config", lambda *a, **k: _Cfg())

    diverged = [binding for binding in binding_index().values() if binding.diverged]

    assert [item.persona_id for item in diverged] == ["widget"]
    row = diverged[0].as_row()
    assert row["config_profile"] == "alpha"
    assert row["store_profile"] == "beta"
    assert row["effective_profile"] == "beta"
    assert row["binding_source"] == BINDING_SOURCE_STORE


# --------------------------------------------------------------------------- #
# 2. busy classifier  [pure table]
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "row,kwargs,expected",
    [
        ({"state": "idle"}, {}, None),
        ({"state": "closed"}, {}, None),
        # goal_id alone is NOT in-flight: a chat instance can carry a goal pointer
        # while nothing executes.
        ({"state": "idle", "goal_id": "goal_1"}, {}, None),
        ({"state": "idle"}, {"live_binding": True}, BUSY_LIVE_BINDING),
        ({"state": "idle", "active_run_id": "run_1"}, {}, BUSY_ACTIVE_RUN),
        # S56 deleted BUSY_ACTIVE_WORKER with the worker-session store. The row
        # still SENDS the field (a stale producer can) but it no longer makes an
        # instance busy.
        ({"state": "idle", "active_worker_session_id": "ws_1"}, {}, None),
        ({"state": "idle", "current_assignment_id": "as_1"}, {}, BUSY_ASSIGNMENT_IN_FLIGHT),
        # RT-TASK-BOUND-MISSION-LANES deleted BUSY_TASK_BOUND: ``current_task_id`` has no
        # live writer, so a stored one no longer makes an instance busy.
        ({"state": "idle", "current_task_id": "task_1"}, {}, None),
        ({"state": "running"}, {}, BUSY_NON_IDLE_STATE),
        ({"state": WorkerSessionState.WAITING_ON_TOOL}, {}, BUSY_NON_IDLE_STATE),
        # A stale pointer must never outrank the store-verified liveness check.
        ({"state": "idle", "current_task_id": "task_1"}, {"live_binding": True}, BUSY_LIVE_BINDING),
    ],
)
def test_instance_busy_reason_table(row, kwargs, expected):
    assert instance_busy_reason(row, **kwargs) == expected


# --------------------------------------------------------------------------- #
# 3. every placement follows its persona
# --------------------------------------------------------------------------- #
def test_a_rebind_moves_every_placement_of_the_persona_at_once(profiles):
    from agent_runtime.agents import read_persona_instance_list
    from agent_runtime.agents import persona_instances_dir

    _seed(_persona())
    instance_files = {path.name: path.read_bytes() for path in persona_instances_dir().glob("*.json")}

    rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    # MUTATION: answer ``profile_id`` from anything but the persona (a copy stamped at placement) and this reddens.
    rows = {row["persona_instance_id"]: row["profile_id"] for row in read_persona_instance_list()}
    assert rows["personainst_widget_agent_aaa"] == rows["personainst_widget_agent_bbb"] == "beta"
    assert {path.name: path.read_bytes() for path in persona_instances_dir().glob("*.json")} == instance_files


def test_rebind_leaves_other_personas_instances_alone(profiles):
    _seed(_persona())
    other = AgentStore().save(_persona(id="gadget", display_name="Gadget Agent"))
    mint_hidden_copy(store=PersonaInstanceStore(), persona=other)

    rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert AgentStore().get("gadget").hermes_profile == "alpha"


# --------------------------------------------------------------------------- #
# 4. busy refusal
# --------------------------------------------------------------------------- #
def test_rebind_refuses_while_an_instance_is_busy_and_writes_nothing(profiles):
    _seed(_persona())
    busy = PersonaInstanceStore().get("personainst_widget_agent_aaa")
    busy.current_assignment_id = "assign_live"  # current_task_id is no busy signal since RT-TASK-BOUND-MISSION-LANES
    PersonaInstanceStore().write(busy)
    before = _store_bytes()

    with pytest.raises(PersonaProfileRebindError) as excinfo:
        rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert excinfo.value.code == "instances_busy"
    named = {item["persona_instance_id"] for item in excinfo.value.details["busy_instances"]}
    assert named == {"personainst_widget_agent_aaa"}
    assert "personainst_widget_agent_aaa" in str(excinfo.value)
    # A busy row blocks the WHOLE operation.
    assert _store_bytes() == before


def test_rebind_refuses_on_a_live_run_binding(profiles, monkeypatch):
    _seed(_persona())
    monkeypatch.setattr(PersonaInstanceStore, "has_live_run", lambda self, instance: instance.id.endswith("bbb"))

    with pytest.raises(PersonaProfileRebindError) as excinfo:
        rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert excinfo.value.code == "instances_busy"
    assert excinfo.value.details["busy_instances"][0]["reason"] == BUSY_LIVE_BINDING


# --------------------------------------------------------------------------- #
# 5. --dry-run
# --------------------------------------------------------------------------- #
def test_dry_run_leaves_the_store_byte_identical_and_emits_nothing(profiles):
    _seed(_persona())
    before = _store_bytes()
    events_before = len(EventLog().tail(10_000))

    result = rebind_persona_profile("widget", profile="beta", dry_run=True, realm_artifacts=resolve_realm_sync_artifacts)

    assert result["dry_run"] is True
    assert result["changed"] is True
    assert _store_bytes() == before
    assert len(EventLog().tail(10_000)) == events_before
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

    events = [event for event in EventLog().tail(50) if event.type == REBIND_EVENT_TYPE]
    assert len(events) == 1
    payload = events[0].payload
    assert validate_event_payload(REBIND_EVENT_TYPE, payload) == ()
    assert payload["persona_id"] == "widget"
    assert payload["from_profile"] == "alpha"
    assert payload["to_profile"] == "beta"
    assert payload["actor"] == "tester"
    # The persona write still rides the sanctioned store path.
    assert any(event.type == "persona.updated" for event in EventLog().tail(50))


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
    from agent_runtime.agents import profile_context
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


# --------------------------------------------------------------------------- #
# 9. the surfaces
# --------------------------------------------------------------------------- #
def test_agent_list_row_reports_the_agents_own_binding_not_the_active_profile(profiles):
    from hermes_cli.harness_parts.agent_commands import _agent_definition_row

    persona = _persona(hermes_profile="beta")
    index = {
        "widget": resolve_effective_binding(
            "widget",
            config_profile="alpha",
            store_profile="beta",
            config_declared=True,
            store_row_present=True,
        )
    }

    row = _agent_definition_row(persona, source_profile="operator-active", bindings=index)

    # The bug: `profile` used to be filled with active_profile_name(), so every
    # row printed the operator's profile and never changed on a real rebind.
    assert row["profile"] == "beta"
    assert row["source_profile"] == "operator-active"
    assert row["config_profile"] == "alpha"
    assert row["store_profile"] == "beta"
    assert row["binding_diverged"] is True


def test_agent_list_row_without_a_binding_index_still_reports_the_binding(profiles):
    from hermes_cli.harness_parts.agent_commands import _agent_definition_row

    row = _agent_definition_row(_persona(hermes_profile="beta"), source_profile="operator-active")

    assert row["profile"] == "beta"
    assert "binding_diverged" not in row


def test_doctor_surfaces_the_divergence_without_repairing_it(profiles, monkeypatch):
    from agent_runtime.doctor import _persona_binding_report

    _seed(_persona(hermes_profile="beta"))
    patch_where_bound(
        monkeypatch,
        runtime_config,
        "persona_records_from_config",
        lambda cfg=None: [_persona(hermes_profile="alpha")],
    )

    report = _persona_binding_report()

    assert report["ok"] is True
    assert report["resolved_by"] == "store_wins"
    assert report["diverged_count"] == 1
    assert report["diverged"][0]["persona_id"] == "widget"
    assert report["diverged"][0]["config_profile"] == "alpha"
    assert report["diverged"][0]["store_profile"] == "beta"
    # Detect and label only — doctor must never silently pick a side.
    assert AgentStore().get("widget").hermes_profile == "beta"


def test_binding_index_covers_store_only_personas(profiles):
    _seed(_persona())

    index = binding_index()

    assert "widget" in index
    assert index["widget"].store_row_present is True
    assert index["widget"].effective_profile == "alpha"


def test_a_no_op_rebind_writes_nothing_and_emits_nothing(profiles):
    """Already bound: no store write, no watermark noise."""

    _seed(_persona(hermes_profile="beta"))
    before = _store_bytes()
    events_before = len(EventLog().tail(10_000))

    result = rebind_persona_profile("widget", profile="beta", realm_artifacts=resolve_realm_sync_artifacts)

    assert result["ok"] is True
    assert result["changed"] is False
    assert result["persona_changed"] is False
    assert _store_bytes() == before
    assert len(EventLog().tail(10_000)) == events_before

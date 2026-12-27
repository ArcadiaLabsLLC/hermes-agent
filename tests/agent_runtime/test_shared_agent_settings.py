"""An agent shared by a realm answers on a member's computer, and keeps that computer's own settings."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from hermes_cli.profiles import get_profile_dir
from hermes_time import now

from agent_runtime.agents import AGENT_OWNER_FILE, AgentStore, PersonaInstanceStore, profile_agent
from agent_runtime.install_roots import roots
from agent_runtime.realm_families import (
    adopt_persona_def, apply_persona_config_pull, apply_profile_artifact_pull, local_persona_bodies, persona_def_hash,
    read_persona_config_baseline, write_persona_config_baseline,
)
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, yaml_io
from hermes_constants import get_config_path

REALM = "realm_shared"
KEPT = {"hermes_profile": "alice", "autonomy": "autonomous", "include_profile_memory": True,
        "include_core_context_files": True, "required_mcp_servers": ["bank"], "chat_lane_restore_toolsets": ["terminal"]}
BODY = {"display_name": "Dev", "role": "developer", "iteration_budget": 12, **KEPT, "hermes_profile": "team-dev"}


def _profile(name: str) -> Path:
    home = get_profile_dir(name)
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("toolsets: [harness_core, terminal]\n")
    return home


def _realm(tmp_path: Path, personas: dict, files: dict[str, str] | None = None) -> Path:
    subtree = tmp_path / "subtree"
    shared = {"store/personas.yaml": yaml_io.dump({"kind": "realm_persona_config", "schema_version": 1, "personas": personas}),
              **{f"store/profile_files/{name}": text for name, text in (files or {}).items()}}
    for name, text in shared.items():
        path = subtree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return subtree


def _pull(subtree: Path):
    return apply_persona_config_pull(REALM, subtree), apply_profile_artifact_pull(REALM, subtree)


def _held(**changes) -> AgentPersona:
    """The person's own ``dev``, in its own profile and as the realm last had it."""

    _profile("mine")
    record = AgentStore().save(replace(AgentPersona("dev", "Dev", "developer", hermes_profile="mine"), **changes))
    write_persona_config_baseline(REALM, {"dev": persona_def_hash(_as_shared())})
    return record


def _as_shared() -> dict:
    return local_persona_bodies(["dev"], realm_id=REALM)["dev"]


def _seat() -> PersonaInstance:
    return PersonaInstanceStore().write(PersonaInstance(
        id="personainst_dev_agent_0a1b2c3d", persona_id="dev", role="developer", display_name="Dev",
        runtime_root=str(roots.store_root()), updated_at=now()))


def _config() -> str:
    return get_config_path().read_text() if get_config_path().exists() else ""


def _settings(record: AgentPersona) -> tuple:
    return (record.autonomy, record.include_profile_memory, record.include_core_context_files, record.required_mcp_servers)


def test_a_new_shared_agent_answers_in_a_profile_of_its_own(tmp_path):
    subtree = _realm(tmp_path, {"dev": BODY}, {"team-dev/SOUL.md": "I am Dev.\n", "team-dev/AGENTS.md": "Notes\n"})
    personas, files = _pull(subtree)

    record, home, seat = AgentStore().get("dev"), get_profile_dir("team-dev"), _seat()
    assert (personas.adopted, personas.profiles_made, files.held) == (["dev"], ["team-dev"], [])
    assert (record.hermes_profile, record.iteration_budget) == ("team-dev", 12)
    assert _settings(record) == ("propose_only", False, False, [])
    assert "chat_lane_restore_toolsets" not in _config()
    assert profile_agent(home, seat.id) == ("dev", seat.id)
    assert ((home / "SOUL.md").read_text(), (home / "AGENTS.md").read_text()) == ("I am Dev.\n", "Notes\n")

    # The realm's later edits reach it.
    subtree = _realm(tmp_path, {"dev": {**BODY, "display_name": "Dev Two"}}, {"team-dev/SOUL.md": "I am Dev Two.\n"})
    personas, files = _pull(subtree)
    assert AgentStore().get("dev").display_name == "Dev Two"
    assert (home / "SOUL.md").read_text() == "I am Dev Two.\n"


def test_a_taken_profile_name_is_left_alone(tmp_path):
    mine = _profile("team-dev")
    subtree = _realm(tmp_path, {"dev": BODY}, {"team-dev/SOUL.md": "I am Dev.\n", "team-dev/AGENTS.md": "Notes\n"})
    _pull(subtree)

    named = AgentStore().get("dev").hermes_profile
    assert named != "team-dev" and (get_profile_dir(named) / "SOUL.md").read_text() == "I am Dev.\n"
    assert sorted(path.name for path in mine.iterdir()) == ["config.yaml"]
    assert _as_shared() == BODY and read_persona_config_baseline(REALM)["dev"] == persona_def_hash(BODY)
    personas, files = _pull(subtree)
    assert (personas.converged, personas.changed, files.changed, files.held) == (["dev"], False, False, [])

    # What the person changes here is a change, and nothing else of the realm's with it.
    AgentStore().save(replace(AgentStore().get("dev"), include_profile_memory=True, display_name="Mine"))
    assert _as_shared() == {**BODY, "display_name": "Mine"}


def test_an_agent_held_here_keeps_this_computers_settings(tmp_path):
    _profile("alice")
    before = _held(iteration_budget=20, max_api_calls=5)
    asked = {**_as_shared(), **KEPT, "display_name": "Dev Two", "iteration_budget": 10, "max_api_calls": 50}
    personas, _ = _pull(_realm(tmp_path, {"dev": asked}))

    record = AgentStore().get("dev")
    assert personas.adopted == ["dev"]
    assert (record.display_name, record.iteration_budget, record.max_api_calls) == ("Dev Two", 10, 5)
    assert (record.hermes_profile, _settings(record)) == ("mine", _settings(before))
    assert "chat_lane_restore_toolsets" not in _config()
    assert _as_shared() == asked


def test_a_revert_to_the_realms_version_keeps_the_settings_too():
    before = _held()
    adopt_persona_def("dev", {**_as_shared(), **KEPT, "display_name": "Theirs"}, realm_id=REALM, settings_travel=False)
    record = AgentStore().get("dev")
    assert (record.display_name, record.hermes_profile, _settings(record)) == ("Theirs", "mine", _settings(before))


def test_the_same_persons_copy_brings_its_settings():
    _profile("alice")
    _held()
    adopt_persona_def("dev", {**BODY, **KEPT}, realm_id=REALM, settings_travel=True)
    record = AgentStore().get("dev")
    assert (record.hermes_profile, _settings(record)) == ("alice", ("autonomous", True, True, ["bank"]))
    assert "chat_lane_restore_toolsets" in get_config_path().read_text()


def test_a_setting_put_back_after_a_publish_is_no_other_value(tmp_path):
    from agent_runtime.realm_families import project_persona_definitions, update_persona_config_baseline_after_publish

    _held()
    _pull(_realm(tmp_path, {"dev": {**_as_shared(), "autonomy": "autonomous"}}))
    for include in (True, False):  # the person's own choice goes out, there and back
        AgentStore().save(replace(AgentStore().get("dev"), include_profile_memory=include, autonomy="propose_only"))
        body = _as_shared()
        assert (body["include_profile_memory"], body["autonomy"]) == (include, "autonomous")
        update_persona_config_baseline_after_publish(REALM, project_persona_definitions(
            ["dev"], records={"dev": AgentStore().get("dev")}, realm_id=REALM))


def test_a_definition_left_in_the_config_gets_its_record(tmp_path):
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml_io.dump({"display": {"skin": "mono"}, "agent_runtime": {"personas": {
        "dev": {**BODY, "repo_scope": "/mine"}}}}))
    write_persona_config_baseline(REALM, {"dev": persona_def_hash(BODY)})
    personas, _ = _pull(_realm(tmp_path, {"dev": BODY}))

    record = AgentStore().get("dev")
    assert personas.adopted == ["dev"]
    assert (record.repo_scope, _settings(record)) == ("/mine", ("propose_only", False, False, []))
    config = yaml_io.load(path.read_text())
    assert (config["display"], config["agent_runtime"]["personas"]["dev"]) == ({"skin": "mono"}, {"repo_scope": "/mine"})


@pytest.mark.parametrize("shared", [True, False])
def test_the_persons_own_profile_is_never_written(tmp_path, shared):
    home = _profile("alice") if not shared else None
    if shared:
        _held()
        home = get_profile_dir("mine")
    files = {f"{home.name}/{name}": "theirs\n" for name in ("AGENTS.md", "SOUL.md", "memories/MEMORY.md")}
    summary = apply_profile_artifact_pull(REALM, _realm(tmp_path, {}, files))

    assert [path.name for path in home.rglob("*.md")] == []
    assert summary.adopted == []
    assert (len(summary.held), len(summary.refused)) == ((3, 0) if shared else (0, 3))


def test_an_agent_not_defined_here_does_not_stand_by():
    from agent_runtime.agent_views import read_persona_instance_list

    _seat()
    row = lambda: read_persona_instance_list()[0]["status"]
    assert row() == "not_set_up"
    _held()
    assert row() != "not_set_up"


def test_a_members_publish_keeps_the_files_it_does_not_use(tmp_path):
    """A member's publish removes nothing from the realm: files its settings keep out of use, and a file that waits."""

    from agent_runtime.realm_sync.artifacts import _resolve_artifacts_with_projection
    from agent_runtime.realm_sync.held_documents import keep_held_profile_files
    from agent_runtime.realm_kit import PROFILE_FILES_ROOT
    from agent_runtime.store import RealmStore, WorkspaceStore

    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    realm = RealmStore().create(name="Team")
    realm.sync_manifest_ref = str(repo)
    RealmStore().save(realm)
    WorkspaceStore().create(name="Work", realm_id=realm.id, agent_ids=["dev"])
    _profile("team-dev")
    source = _realm(tmp_path, {"dev": BODY}, {"team-dev/SOUL.md": "I am Dev.\n", "team-dev/AGENTS.md": "Notes\n",
                                              "team-dev/memories/MEMORY.md": "Facts\n"})
    subtree = repo / "realms" / realm.id
    subtree.parent.mkdir(parents=True)
    source.rename(subtree)
    apply_persona_config_pull(realm.id, subtree)
    apply_profile_artifact_pull(realm.id, subtree)
    root = f"{PROFILE_FILES_ROOT}/team-dev/"

    def published() -> dict[str, bytes]:
        resolved, held = keep_held_profile_files(realm.id, subtree, _resolve_artifacts_with_projection(realm.id))
        return {a.relative_path.removeprefix(root): a.read_bytes() for a in (*resolved.artifacts, *held)
                if a.relative_path.startswith(PROFILE_FILES_ROOT)}

    asis = {"SOUL.md": b"I am Dev.\n", "AGENTS.md": b"Notes\n", "memories/MEMORY.md": b"Facts\n"}
    assert published() == asis
    # In a profile that is the person's own, the team's newer file waits, and is not published over with the older one.
    (get_profile_dir(AgentStore().get("dev").hermes_profile) / AGENT_OWNER_FILE).unlink()
    (subtree / root / "SOUL.md").write_text("Theirs\n")
    assert published() == {**asis, "SOUL.md": b"Theirs\n"}

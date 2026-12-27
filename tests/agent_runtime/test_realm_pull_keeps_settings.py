"""What an agent shared with a realm keeps of this computer's when a pull arrives: its model, its folders, its profile.
The realm's own record keeps its repository here, too."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from hermes_cli.profiles import get_profile_dir

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync, realm_sync_status
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.vocabulary import yaml_io
from agent_runtime.workspaces import bound_slot_path, declare_one_slot, resolve_primary, visible_slots, write_fill
from tests.agent_runtime.realm_two_members import (
    SEAT, STAMP, edit_seats, place_agent, publish_files, realm_files, shared_realm, write_file)
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team


@pytest.fixture
def team(tmp_path, monkeypatch):
    return _Team(tmp_path, monkeypatch)


def test_a_placed_agents_model_stays_each_computers_own(team):
    model = {"provider": "openrouter", "model": "big-model", "api_mode": "chat_completions", "reasoning_effort": "high"}
    shared, _space = shared_realm(team)
    PersonaInstanceStore().patch_fields(SEAT, provider="anthropic", model="mine")
    publish_files(team, shared, lambda subtree: edit_seats(
        subtree, lambda seats: seats[SEAT].update(model, display_name="Dev Two", model_override_issued_at=STAMP)))
    team.be("bob")
    assert pull_realm_sync(shared.id)["persona_instance_sync"]["adopted"] == [SEAT]
    seat = PersonaInstanceStore().get(SEAT)
    assert (seat.display_name, seat.provider, seat.model, seat.api_mode, seat.reasoning_effort) == ("Dev Two", "anthropic", "mine", None, None)
    assert realm_sync_status(shared.id)["unpublished_changes"] is False
    PersonaInstanceStore().patch_fields(SEAT, display_name="Dev Three")
    publish_realm_sync(shared.id)
    [sent] = yaml_io.load((realm_files(team, "bob", shared) / "store" / "persona_instances.yaml").read_text())["instances"].values()
    assert sent["display_name"] == "Dev Three" and not (model.keys() | {"model_override_issued_at"}) & sent.keys()


def _folder(instance_id: str = SEAT) -> str | None:
    seat = PersonaInstanceStore().get(instance_id)
    primary, _source = resolve_primary(seat)
    held = visible_slots(seat.workspace_id).get(primary) if primary else None
    path = bound_slot_path(held, seat.workspace_id) if held else None
    return str(path) if path else None


def test_a_pull_puts_no_agent_in_another_folder(team, tmp_path):
    shared, space = shared_realm(team)
    folders = {name: tmp_path / "folders" / name for name in ("docs", "code")}
    team.be("alice")
    for name in folders:
        declare_one_slot(space.id, {"name": name, "repo": {"clone_url": f"https://example.com/{name}.git"}}, issued_at=STAMP, machine="m")
    PersonaInstanceStore().patch_fields(SEAT, assigned_slots=["docs"], primary_slot="docs")
    publish_realm_sync(shared.id)

    # Nothing is bound here yet: the realm's choice is taken, and the person's binding gives the folder.
    team.be("bob")
    pull_realm_sync(shared.id)
    assert (PersonaInstanceStore().get(SEAT).assigned_slots, _folder()) == (["docs"], None)
    for name, folder in folders.items():
        folder.mkdir(parents=True)
        write_fill(name, str(folder), workspace_id=space.id)
    assert _folder() == str(folders["docs"])

    team.be("alice")
    PersonaInstanceStore().patch_fields(SEAT, assigned_slots=["docs", "code"], primary_slot="code", display_name="Dev Two")
    place_agent(space.id, instance_id="personainst_dev_agent_00000002", assigned_slots=["code"])
    publish_realm_sync(shared.id)
    team.be("bob")
    pulled = pull_realm_sync(shared.id)["persona_instance_sync"]
    assert sorted(row["key"] for row in pulled["folders_waiting"]) == ["personainst_dev_agent_00000002", SEAT]
    assert (PersonaInstanceStore().get(SEAT).display_name, _folder()) == ("Dev Two", str(folders["docs"]))
    assert _folder("personainst_dev_agent_00000002") is None
    # It is no change of the person's, until they make one.
    assert realm_sync_status(shared.id)["unpublished_changes"] is False
    assert pull_realm_sync(shared.id)["persona_instance_sync"]["adopted"] == []

    # A folder the realm no longer names leaves the agent without one, never in the next.
    PersonaInstanceStore().patch_fields(SEAT, assigned_slots=["docs", "code"], primary_slot="docs")

    def remove(subtree: Path) -> None:
        path = subtree / "store" / "workspace_slots" / f"{space.id}.json"
        document = json.loads(path.read_text())
        document["slots"]["docs"].update(revision=9, removed_at=STAMP, issued_at=STAMP)
        write_file(path, document)

    publish_files(team, shared, remove)
    team.be("bob")
    pull_realm_sync(shared.id)
    assert _folder() is None


def test_a_realm_without_a_server_keeps_this_computers_repository(team):
    shared, _space = shared_realm(team)
    record = RealmStore().get(shared.id)
    record.server_id = None
    RealmStore().save(record)
    mine = record.sync_manifest_ref

    def change(subtree: Path) -> None:
        path = subtree / "store" / "realms" / f"{shared.id}.json"
        write_file(path, {**json.loads(path.read_text()), "sync_manifest_ref": "/elsewhere", "server_id": "srv_other", "name": "New"})

    publish_files(team, shared, change)
    team.be("bob")
    pull_realm_sync(shared.id)
    after = RealmStore().get(shared.id)
    assert (after.name, after.sync_manifest_ref, after.server_id) == ("New", mine, None)


def test_the_persons_own_agent_of_the_config_keeps_its_profile_and_settings(team):
    shared, space = shared_realm(team)
    from hermes_constants import get_config_path

    get_profile_dir("mine").mkdir(parents=True, exist_ok=True)
    entry = {"display_name": "Own", "role": "developer", "hermes_profile": "mine", "autonomy": "autonomous", "include_profile_memory": True}
    config = get_config_path()
    held = yaml_io.load(config.read_text()) if config.exists() else {}
    write_file(config, yaml_io.dump({**(held or {}), "agent_runtime": {"personas": {"own": entry}}}))
    WorkspaceStore().save(replace(WorkspaceStore().get(space.id), agent_ids=["own"]))
    publish_realm_sync(shared.id)
    pull_realm_sync(shared.id)
    from agent_runtime.agents import ensure_persisted_personas

    own = next(row for row in ensure_persisted_personas() if row.id == "own")
    assert (own.hermes_profile, own.autonomy, own.include_profile_memory) == ("mine", "autonomous", True)
    assert yaml_io.load(config.read_text())["agent_runtime"]["personas"]["own"] == entry

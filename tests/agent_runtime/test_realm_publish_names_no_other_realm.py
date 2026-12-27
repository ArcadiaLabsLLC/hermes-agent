"""What a realm publishes never tells its members of another realm the publisher is in (security)."""
from __future__ import annotations

import subprocess
from dataclasses import replace

import pytest

from agent_runtime.agents import AgentStore, PersonaInstanceStore, ensure_persisted_personas
from agent_runtime.office import OfficeStore
from agent_runtime.realm_families.persona_config_pull import write_persona_config_baseline
from agent_runtime.realm_families import apply_persona_instance_pull
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync, realm_sync_status, store_drift_items
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, yaml_io
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

AGENT = "personainst_scout_agent_9682caf4"
OWN = "local/knots"


def _named_in(team: _Team, realm, *words: str) -> list[str]:
    """Every published file of ``realm`` that holds one of ``words``."""
    found = subprocess.run(
        ["git", "-C", str(team.remote(realm.server_id)), "grep", "-l", "-F",
         *(part for word in words for part in ("-e", word)), "main"],
        capture_output=True, text=True, check=False)
    return found.stdout.split()


def _scout() -> AgentPersona:
    return next(row for row in ensure_persisted_personas(load_agent_runtime_config()) if row.id == "scout")


def _lists(workspace_id: str) -> tuple[list[str], list[str], list[str]]:
    return (PersonaInstanceStore().get(AGENT).skill_overrides, _scout().skills,
            WorkspaceStore().get(workspace_id).skills)


def test_a_publish_names_no_other_realm_and_the_person_keeps_the_skill(tmp_path, monkeypatch):
    """An agent, its persona and its workspace use a skill of Orchard; the agent was also made in Orchard. Harbour's
    members get all three without it.

    Mutations: answer None in ``_other_realm`` -> the three files name Orchard; leave ``realm_id``
    as stored in ``instance_for_realm`` -> ``persona_instances.yaml`` names it; count the realm itself as another -> its
    own skill is not published; answer ``incoming`` in ``keep_other_realms_skills`` -> Alice's pull of Bob's edits takes her skill away."""
    team = _Team(tmp_path, monkeypatch)
    harbour = team.found("alice", "Harbour", "srv_harbour")
    orchard = RealmStore().create(name="Orchard")
    press, nets = f"realm/{orchard.id}/apple-press", f"realm/{harbour.id}/nets"
    shared, whole = [OWN, nets], [OWN, nets, press]
    workspace = WorkspaceStore().create(name="Dock", realm_id=harbour.id)
    workspace.skills = list(whole)
    WorkspaceStore().save(workspace)
    AgentStore().save(AgentPersona(id="scout", display_name="Scout", role="developer", skills=list(whole)))
    PersonaInstanceStore().write(PersonaInstance(
        id=AGENT, persona_id="scout", role="developer", display_name="Scout", runtime_root=str(tmp_path),
        realm_id=orchard.id, workspace_id=workspace.id, skill_overrides=list(whole)))
    OfficeStore().upsert_actor(workspace.id, {"persona_id": "scout", "persona_instance_id": AGENT, "items": [
        {"item_id": "scout", "persona_id": "scout", "kind": "agent", "position": [1.0, 2.0], "folder": "Agents"}]})

    publish_realm_sync(harbour.id)
    assert _named_in(team, harbour, AGENT)  # the agent itself did go out
    assert _named_in(team, harbour, orchard.id, "apple-press") == []
    assert _named_in(team, harbour, nets)
    assert _lists(workspace.id) == (whole,) * 3

    team.join("bob", harbour)
    assert _lists(workspace.id) == (shared,) * 3
    assert PersonaInstanceStore().get(AGENT).realm_id == harbour.id
    more = [OWN, "local/tides", nets]  # a workspace keeps its list sorted
    PersonaInstanceStore().patch_fields(AGENT, skill_overrides=more)
    AgentStore().save(replace(_scout(), skills=more))
    dock = WorkspaceStore().get(workspace.id)
    dock.skills = more
    WorkspaceStore().save(dock)
    publish_realm_sync(harbour.id)

    team.be("alice")
    pull_realm_sync(harbour.id)
    assert [set(skills) for skills in _lists(workspace.id)] == [{*more, press}] * 3
    assert realm_sync_status(harbour.id)["unpublished_changes"] is False


def test_a_copy_an_older_build_published_brings_no_other_realm_in(tmp_path):
    """Mutation: drop ``instance_for_realm`` in ``read_remote_persona_instances`` -> the untouched agent reads as
    changed here."""
    harbour = RealmStore().create(name="Harbour")
    workspace = WorkspaceStore().create(name="Dock", realm_id=harbour.id)
    write_persona_config_baseline(harbour.id, {"scout": "shared"})
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "persona_instances.yaml").write_text(yaml_io.dump({
        "kind": "realm_persona_instances", "schema_version": 1, "instances": {AGENT: {
            "id": AGENT, "persona_id": "scout", "display_name": "Scout", "mode": "configured",
            "realm_id": "realm_orchard", "workspace_id": workspace.id,
            "skill_overrides": [OWN, "realm/realm_orchard/apple-press"]}}}), encoding="utf-8")
    assert apply_persona_instance_pull(harbour.id, tmp_path).replicated == [AGENT]
    agent = PersonaInstanceStore().get(AGENT)
    assert (agent.realm_id, agent.skill_overrides) == (harbour.id, [OWN])
    assert not [row for row in store_drift_items(harbour.id, [workspace]) if row.item_key == AGENT]

"""Two computers with a home each, for the tests of what a pull may write: Alice's shares a realm, Bob's is a member of
it (``_Team``)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

from hermes_cli.profiles import get_profile_dir
from hermes_time import now

from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.install_roots import roots
from agent_runtime.office import OfficeStore
from agent_runtime.realm_sync import publish_realm_sync
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, yaml_io
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

STAMP = "2026-11-12T10:00:00Z"
SEAT = "personainst_dev_agent_0a1b2c3d"


def add_agent(persona_id: str, **fields) -> AgentPersona:
    home = get_profile_dir(persona_id)
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text("toolsets: [harness_core]\n")
    (home / "SOUL.md").write_text(f"{fields.get('display_name', persona_id)}'s own words\n")
    base = AgentPersona(persona_id, persona_id.title(), "developer", hermes_profile=persona_id)
    return AgentStore().save(replace(base, **fields))


def place_agent(workspace_id: str | None, persona_id: str = "dev", instance_id: str = SEAT, **fields) -> PersonaInstance:
    space = WorkspaceStore().get(workspace_id)
    row = PersonaInstanceStore().write(PersonaInstance(
        id=instance_id, persona_id=persona_id, role="developer", display_name=persona_id.title(),
        runtime_root=str(roots.store_root()), realm_id=space.realm_id, workspace_id=workspace_id, updated_at=now(), **fields))
    OfficeStore().upsert_actor(workspace_id, {"persona_id": persona_id, "persona_instance_id": instance_id, "items": [
        {"item_id": instance_id, "persona_id": persona_id, "kind": "agent", "position": [1.0, 2.0], "folder": "Agents"}]})
    return row


def shared_realm(team: _Team):
    """Alice's realm with a workspace and an agent placed in it; Bob has pulled it."""

    shared = team.found("alice", "Team Realm", "srv_team")
    space = WorkspaceStore().create(name="Roadmap", realm_id=shared.id)
    add_agent("dev")
    place_agent(space.id)
    publish_realm_sync(shared.id)
    team.join("bob", shared)
    return shared, space


def realm_files(team: _Team, member: str, realm) -> Path:
    return team.clone(member, "srv_team") / "realms" / roots.safe_path_token(realm.id)


def publish_files(team: _Team, realm, change) -> None:
    """The realm's copy as ``change(subtree)`` leaves it, published from Alice's computer."""

    clone = team.clone("alice", "srv_team")
    git = ["git", "-C", str(clone), "-c", "user.email=t@localhost", "-c", "user.name=T"]
    subprocess.run([*git, "pull", "-q", "--ff-only"], check=True, capture_output=True)
    change(realm_files(team, "alice", realm))
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "change"], check=True)
    subprocess.run([*git, "push", "-q"], check=True, capture_output=True)


def write_file(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def edit_seats(subtree: Path, edit) -> None:
    path = subtree / "store" / "persona_instances.yaml"
    document = yaml_io.load(path.read_text())
    edit(document["instances"])
    path.write_text(yaml_io.dump(document, sort_keys=True))


def snapshot(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}

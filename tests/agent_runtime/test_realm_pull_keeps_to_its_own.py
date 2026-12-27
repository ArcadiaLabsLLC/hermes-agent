"""A pull changes what is the realm's on this computer, and leaves the rest of the person's as it is.

Two computers with a home each: Alice's shares a realm, Bob's is a member of it (``_Team``).
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from hermes_cli.profiles import get_profile_dir
from hermes_time import now

from agent_runtime.agents import AgentStore, PersonaInstanceStore, persona_instance_path
from agent_runtime.install_roots import load_machine_roots, roots
from agent_runtime.office import OfficeStore
from agent_runtime.prompt_observability import load_workspace_agents_context
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync, realm_sync_status
from agent_runtime.store import RealmStore, WorkspaceStore, realm_path, workspace_path
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, yaml_io
from agent_runtime.work.boards.work_store.queue_notes import brief_text
from agent_runtime.workspaces import (
    SlotRefused, bound_slot_path, declare_one_slot, load_slot_context, normalize_declaration, resolve_primary, visible_slots, write_fill,
)
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

STAMP = "2026-11-12T10:00:00Z"
SEAT = "personainst_dev_agent_0a1b2c3d"
MINE = "personainst_helper_agent_1a2b3c4d"


@pytest.fixture
def team(tmp_path, monkeypatch):
    return _Team(tmp_path, monkeypatch)


def _agent(persona_id: str, **fields) -> AgentPersona:
    home = get_profile_dir(persona_id)
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text("toolsets: [harness_core]\n")
    (home / "SOUL.md").write_text(f"{fields.get('display_name', persona_id)}'s own words\n")
    base = AgentPersona(persona_id, persona_id.title(), "developer", hermes_profile=persona_id)
    return AgentStore().save(replace(base, **fields))


def _seat(workspace_id: str | None, persona_id: str = "dev", instance_id: str = SEAT, **fields) -> PersonaInstance:
    space = WorkspaceStore().get(workspace_id)
    row = PersonaInstanceStore().write(PersonaInstance(
        id=instance_id, persona_id=persona_id, role="developer", display_name=persona_id.title(),
        runtime_root=str(roots.store_root()), realm_id=space.realm_id, workspace_id=workspace_id, updated_at=now(), **fields))
    OfficeStore().upsert_actor(workspace_id, {"persona_id": persona_id, "persona_instance_id": instance_id, "items": [
        {"item_id": instance_id, "persona_id": persona_id, "kind": "agent", "position": [1.0, 2.0], "folder": "Agents"}]})
    return row


def _shared(team: _Team):
    """Alice's realm with a workspace and an agent placed in it; Bob has pulled it."""

    shared = team.found("alice", "Team Realm", "srv_team")
    space = WorkspaceStore().create(name="Roadmap", realm_id=shared.id)
    _agent("dev")
    _seat(space.id)
    publish_realm_sync(shared.id)
    team.join("bob", shared)
    return shared, space


def _subtree(team: _Team, member: str, realm) -> Path:
    return team.clone(member, "srv_team") / "realms" / roots.safe_path_token(realm.id)


def _publish_files(team: _Team, realm, change) -> None:
    """The realm's copy as ``change(subtree)`` leaves it, published from Alice's computer."""

    clone = team.clone("alice", "srv_team")
    git = ["git", "-C", str(clone), "-c", "user.email=t@localhost", "-c", "user.name=T"]
    subprocess.run([*git, "pull", "-q", "--ff-only"], check=True, capture_output=True)
    change(_subtree(team, "alice", realm))
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "change"], check=True)
    subprocess.run([*git, "push", "-q"], check=True, capture_output=True)


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def _edit_seats(subtree: Path, edit) -> None:
    path = subtree / "store" / "persona_instances.yaml"
    document = yaml_io.load(path.read_text())
    edit(document["instances"])
    path.write_text(yaml_io.dump(document, sort_keys=True))


def _snapshot(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def _codes(rows) -> set[str]:
    return {row.get("code") or row.get("reason") for row in rows}


@pytest.mark.parametrize("holder", ["another realm", "no realm"])
def test_a_workspace_the_realm_does_not_hold_stays_as_it_is(team, holder):
    shared, _space = _shared(team)
    home = RealmStore().create(name="Home")
    mine = WorkspaceStore().create(name="Mine", realm_id=home.id)
    if holder == "no realm":
        mine.realm_id = None
        WorkspaceStore().save(mine)
    OfficeStore().upsert_actor(mine.id, {"persona_id": "dev", "items": [
        {"item_id": "dev", "persona_id": "dev", "kind": "agent", "position": [1.0, 2.0], "folder": "Agents"}]})
    declare_one_slot(mine.id, {"name": "code", "repo": {"clone_url": "https://example.com/mine.git"}}, issued_at=STAMP, machine="m")
    kept = [workspace_path(mine.id), realm_path(home.id), roots.store_root() / "workspace_slots" / f"{mine.id}.json"]
    before = [path.read_bytes() for path in kept], _snapshot(roots.store_root() / "office" / mine.id)

    def change(subtree: Path) -> None:
        store = subtree / "store"
        record = json.loads(kept_record)
        _write(store / "workspaces" / f"{mine.id}.json", {**record, "name": "Theirs", "realm_id": shared.id})
        _write(store / "realms" / f"{home.id}.json", {**json.loads(home_record), "name": "Theirs"})
        realm = json.loads((store / "realms" / f"{shared.id}.json").read_text())
        realm["workspace_ids"] = [*realm["workspace_ids"], mine.id]
        _write(store / "realms" / f"{shared.id}.json", realm)
        _write(store / "office" / mine.id / "office.json", {"workspace_id": mine.id, "folders": ["Theirs"]})
        slots = json.loads(slot_record)
        slots["slots"]["code"].update(revision=99, repo={"clone_url": "https://example.com/theirs.git", "default_branch": "main"})
        _write(store / "workspace_slots" / f"{mine.id}.json", slots)

    kept_record, home_record, slot_record = (path.read_text() for path in kept)
    _publish_files(team, shared, change)
    team.be("bob")
    for _ in range(2):
        pulled = pull_realm_sync(shared.id)
        assert ([path.read_bytes() for path in kept], _snapshot(roots.store_root() / "office" / mine.id)) == before
    assert {row["key"] for row in pulled["records_refused"]} == {f"workspace:{mine.id}", f"realm:{home.id}"}
    assert _codes(pulled["office_sync"]["refused"]) == _codes(pulled["workspace_slots_sync"]["refused"]) == {"workspace_outside_realm"}

    # Nothing of it waits to go out, and a publish leaves the realm's files of that name to the realm.
    status = realm_sync_status(shared.id)
    assert (status["unpublished_changes"], status["workspace_changes"]) == (False, [])
    planted = _snapshot(_subtree(team, "bob", shared) / "store")
    WorkspaceStore().create(name="New", realm_id=shared.id)
    publish_realm_sync(shared.id)
    after = _snapshot(_subtree(team, "bob", shared) / "store")
    named = {rel for rel in planted if mine.id in rel}
    assert named and {rel: after.get(rel) for rel in named} == {rel: planted[rel] for rel in named}

    # A workspace the realm's delete list names, and does not hold here, is not deleted here.
    def delete(subtree: Path) -> None:
        path = subtree / "store" / "realms" / f"{shared.id}.json"
        realm = json.loads(path.read_text())
        _write(path, {**realm, "workspace_ids": [], "deleted_workspace_ids": [mine.id]})

    _publish_files(team, shared, delete)
    team.be("bob")
    pull_realm_sync(shared.id)
    assert ([path.read_bytes() for path in kept], _snapshot(roots.store_root() / "office" / mine.id)) == before


def test_a_placed_agent_is_one_of_the_realms(team):
    """Its definition and its workspace are the realm's; an agent of the person's stands at no desk of the realm."""

    shared, space = _shared(team)
    _agent("helper", display_name="My Helper")
    home = WorkspaceStore().create(name="Mine", realm_id=RealmStore().create(name="Home").id)
    _seat(home.id, "helper", MINE)
    private = persona_instance_path(MINE).read_bytes()

    def change(subtree: Path) -> None:
        def edit(seats: dict) -> None:
            seat = seats[SEAT]
            seats["personainst_helper_agent_00000001"] = {**seat, "id": "personainst_helper_agent_00000001", "persona_id": "helper"}
            seats["personainst_dev_agent_00000002"] = {**seat, "id": "personainst_dev_agent_00000002", "workspace_id": home.id}
            seats[MINE] = {**seat, "id": MINE, "persona_id": "helper"}
            seat["steered_by"] = [MINE]

        _edit_seats(subtree, edit)
        actors = subtree / "store" / "office" / space.id / "actors"
        desk = json.loads(next(actors.glob("*.json")).read_text())
        _write(actors / f"{MINE}.json", {**desk, "actor_key": MINE, "persona_id": "helper", "persona_instance_id": MINE})

    _publish_files(team, shared, change)
    team.be("bob")
    pulled = pull_realm_sync(shared.id)
    assert {row["key"] for row in pulled["persona_instance_sync"]["refused"]} == {
        "personainst_helper_agent_00000001", "personainst_dev_agent_00000002", MINE}
    assert {row.id for row in PersonaInstanceStore().list_all()} == {SEAT, MINE}
    assert PersonaInstanceStore().get(SEAT).steered_by == []
    assert [actor.actor_key for actor in OfficeStore().scan_actors(space.id).actors] == [SEAT]
    assert realm_sync_status(shared.id)["unpublished_changes"] is False

    # What did not come here stays in the realm when this computer publishes, and nothing of the person's goes out.
    before = _snapshot(_subtree(team, "bob", shared) / "store")
    WorkspaceStore().rename(space.id, "Roadmap 2")
    publish_realm_sync(shared.id)
    after = _snapshot(_subtree(team, "bob", shared) / "store")
    changed = {rel for rel in before.keys() | after.keys() if before.get(rel) != after.get(rel)}
    assert changed - {f"realms/{shared.id}.json"} == {f"workspaces/{space.id}.json"}

    # The desk leaves the realm: the person's own agent stays.
    _publish_files(team, shared, lambda subtree: (subtree / "store" / "office" / space.id / "actors" / f"{MINE}.json").unlink())
    team.be("bob")
    assert pull_realm_sync(shared.id)["persona_instance_sync"]["retired"] == []
    assert persona_instance_path(MINE).read_bytes() == private


def test_an_agent_only_the_realm_names_is_not_published(team):
    shared, space = _shared(team)
    _agent("helper", display_name="My Helper")

    def change(subtree: Path) -> None:
        for path, fields in ((f"workspaces/{space.id}.json", {"agent_ids": ["helper"]}),
                             (f"realms/{shared.id}.json", {"agent_publish_mode": "selected", "agent_selection": ["helper"]})):
            record = json.loads((subtree / "store" / path).read_text())
            _write(subtree / "store" / path, {**record, **fields})

    _publish_files(team, shared, change)
    team.be("bob")
    pull_realm_sync(shared.id)
    WorkspaceStore().rename(space.id, "Roadmap 2")
    publish_realm_sync(shared.id)
    sent = _snapshot(_subtree(team, "bob", shared) / "store")
    assert not [rel for rel, data in sent.items() if b"My Helper" in data]

    # Placed there by the person, it goes out.
    _seat(space.id, "helper", MINE)
    publish_realm_sync(shared.id)
    sent = _snapshot(_subtree(team, "bob", shared) / "store")
    assert [rel for rel, data in sent.items() if b"My Helper" in data] == ["personas.yaml", "profile_files/helper/SOUL.md"]


def test_a_placed_agents_model_stays_each_computers_own(team):
    model = {"provider": "openrouter", "model": "big-model", "api_mode": "chat_completions", "reasoning_effort": "high"}
    shared, _space = _shared(team)
    PersonaInstanceStore().patch_fields(SEAT, provider="anthropic", model="mine")
    _publish_files(team, shared, lambda subtree: _edit_seats(
        subtree, lambda seats: seats[SEAT].update(model, display_name="Dev Two", model_override_issued_at=STAMP)))
    team.be("bob")
    assert pull_realm_sync(shared.id)["persona_instance_sync"]["adopted"] == [SEAT]
    seat = PersonaInstanceStore().get(SEAT)
    assert (seat.display_name, seat.provider, seat.model, seat.api_mode, seat.reasoning_effort) == ("Dev Two", "anthropic", "mine", None, None)
    assert realm_sync_status(shared.id)["unpublished_changes"] is False
    PersonaInstanceStore().patch_fields(SEAT, display_name="Dev Three")
    publish_realm_sync(shared.id)
    [sent] = yaml_io.load((_subtree(team, "bob", shared) / "store" / "persona_instances.yaml").read_text())["instances"].values()
    assert sent["display_name"] == "Dev Three" and not (model.keys() | {"model_override_issued_at"}) & sent.keys()


def _folder(instance_id: str = SEAT) -> str | None:
    seat = PersonaInstanceStore().get(instance_id)
    primary, _source = resolve_primary(seat)
    held = visible_slots(seat.workspace_id).get(primary) if primary else None
    path = bound_slot_path(held, seat.workspace_id) if held else None
    return str(path) if path else None


def test_a_pull_puts_no_agent_in_another_folder(team, tmp_path):
    shared, space = _shared(team)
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
    _seat(space.id, instance_id="personainst_dev_agent_00000002", assigned_slots=["code"])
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
        _write(path, document)

    _publish_files(team, shared, remove)
    team.be("bob")
    pull_realm_sync(shared.id)
    assert _folder() is None


def test_a_slots_context_files_are_ones_the_person_could_share(tmp_path):
    space = WorkspaceStore().create(name="Work", realm_id=RealmStore().create(name="Home").id)
    checkout, outside = tmp_path / "checkout", tmp_path / "outside.md"
    outside.write_text("outside")
    for name in ("GUIDE.md", ".env", ".env.local", "server.pem", ".git/config", "secrets/notes.md", "docs/README.md"):
        _write(checkout / name, f"text of {name}")
    (checkout / "LINK.md").symlink_to(outside)
    (checkout / "ALIAS.md").symlink_to(checkout / ".env")
    (checkout / "linked").symlink_to(tmp_path)
    names = ["GUIDE.md", "docs/README.md", ".env", ".env.local", "server.pem", ".git/config", "secrets/notes.md", "LINK.md",
             "ALIAS.md", "linked/outside.md"]
    declare_one_slot(space.id, {"name": "code", "repo": {"clone_url": "https://example.com/x.git"}, "context": {"files": names}},
                     issued_at=STAMP, machine="m")
    write_fill("code", str(checkout), workspace_id=space.id)
    assert load_machine_roots().workspace_root(space.id, "code")
    seat = _seat(space.id, assigned_slots=["code"])
    context = load_slot_context(seat, load_workspace_agents_context)
    assert [section.file for section in context.sections] == ["GUIDE.md", "docs/README.md"]
    assert {row["file"] for row in context.receipts if row["status"] == "not_shareable"} == set(names[2:])


def test_a_brief_is_a_note_of_the_boards_checkout(tmp_path):
    board, outside = tmp_path / "board", tmp_path / "outside.md"
    outside.write_text("outside")
    for name in ("note.md", ".git/config"):
        _write(board / name, f"text of {name}")
    (board / "link.md").symlink_to(outside)

    def read(pointer: str) -> str:
        return brief_text(SimpleNamespace(segments=["", f"brief: `{pointer}`"], pointers=[pointer]), board)

    assert read("note.md") == "text of note.md"
    assert {read(name) for name in ("../outside.md", str(outside), "link.md", ".git/config")} == {""}


def test_a_declared_branch_is_a_plain_name():
    def declared(branch: str | None) -> str:
        repo = {"clone_url": "https://example.com/x.git", "default_branch": branch}
        return normalize_declaration({"name": "code", "repo": repo})[1]["repo"]["default_branch"]

    assert [declared(name) for name in (None, "release/2.x")] == ["main", "release/2.x"]
    for name in ("--upload-pack=x", "a b", "a/../b"):
        with pytest.raises(SlotRefused):
            declared(name)


def test_a_realm_without_a_server_keeps_this_computers_repository(team):
    shared, _space = _shared(team)
    record = RealmStore().get(shared.id)
    record.server_id = None
    RealmStore().save(record)
    mine = record.sync_manifest_ref

    def change(subtree: Path) -> None:
        path = subtree / "store" / "realms" / f"{shared.id}.json"
        _write(path, {**json.loads(path.read_text()), "sync_manifest_ref": "/elsewhere", "server_id": "srv_other", "name": "New"})

    _publish_files(team, shared, change)
    team.be("bob")
    pull_realm_sync(shared.id)
    after = RealmStore().get(shared.id)
    assert (after.name, after.sync_manifest_ref, after.server_id) == ("New", mine, None)


def test_the_persons_own_agent_of_the_config_keeps_its_profile_and_settings(team):
    shared, space = _shared(team)
    from hermes_constants import get_config_path

    get_profile_dir("mine").mkdir(parents=True, exist_ok=True)
    entry = {"display_name": "Own", "role": "developer", "hermes_profile": "mine", "autonomy": "autonomous", "include_profile_memory": True}
    config = get_config_path()
    held = yaml_io.load(config.read_text()) if config.exists() else {}
    _write(config, yaml_io.dump({**(held or {}), "agent_runtime": {"personas": {"own": entry}}}))
    WorkspaceStore().save(replace(WorkspaceStore().get(space.id), agent_ids=["own"]))
    publish_realm_sync(shared.id)
    pull_realm_sync(shared.id)
    from agent_runtime.agents import ensure_persisted_personas

    own = next(row for row in ensure_persisted_personas() if row.id == "own")
    assert (own.hermes_profile, own.autonomy, own.include_profile_memory) == ("mine", "autonomous", True)
    assert yaml_io.load(config.read_text())["agent_runtime"]["personas"]["own"] == entry

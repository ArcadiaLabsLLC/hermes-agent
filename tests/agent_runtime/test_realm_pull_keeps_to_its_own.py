"""A pull changes what is the realm's on this computer, and leaves the rest of the person's as it is.

What an agent keeps of its settings is in ``test_realm_pull_keeps_settings``.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.agents import PersonaInstanceStore, persona_instance_path
from agent_runtime.install_roots import ensure_install_identity, load_machine_roots, roots
from agent_runtime.office import OfficeStore
from agent_runtime.prompt_observability import load_workspace_agents_context
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync, pull_receipt, realm_sync_status, waiting_files
from agent_runtime.realms.membership.requests import local_review
from agent_runtime.store import RealmStore, WorkspaceStore, realm_path, workspace_path
from agent_runtime.work.boards.work_store.queue_notes import brief_text
from agent_runtime.workspaces import (
    SlotRefused, declare_one_slot, load_slot_context, normalize_declaration, write_fill,
)
from tests.agent_runtime.realm_two_members import (
    SEAT, STAMP, add_agent, edit_seats, place_agent, publish_files, realm_files, shared_realm, snapshot, write_file)
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

MINE = "personainst_helper_agent_1a2b3c4d"


@pytest.fixture
def team(tmp_path, monkeypatch):
    return _Team(tmp_path, monkeypatch)


def _codes(rows) -> set[str]:
    return {row.get("code") or row.get("reason") for row in rows}


def _status_tells_of_it(realm_id: str, pulled: dict, names: dict[str, str]) -> None:
    """The status names what the last pull left alone; a receipt of before that was kept reads as it did."""

    status = local_review("sync.status", realm_id, workspace_id=None)
    assert status["last_pull_outcome"]["records_refused"] == pulled["records_refused"]
    assert names.items() <= status["names"].items()
    realm = RealmStore().get(realm_id)
    receipt = pull_receipt.last_pull(realm)
    older = {key: value for key, value in receipt.items() if key != "records_refused"}
    pull_receipt._store_pull_receipt(realm, receipt["sequence"], older)
    assert local_review("sync.status", realm_id, workspace_id=None)["last_pull_outcome"] == older


@pytest.mark.parametrize("holder", ["another realm", "no realm"])
def test_a_workspace_the_realm_does_not_hold_stays_as_it_is(team, holder):
    shared, _space = shared_realm(team)
    home = RealmStore().create(name="Home")
    mine = WorkspaceStore().create(name="Mine", realm_id=home.id)
    if holder == "no realm":
        mine.realm_id = None
        WorkspaceStore().save(mine)
    OfficeStore().upsert_actor(mine.id, {"persona_id": "dev", "items": [
        {"item_id": "dev", "persona_id": "dev", "kind": "agent", "position": [1.0, 2.0], "folder": "Agents"}]})
    declare_one_slot(mine.id, {"name": "code", "repo": {"clone_url": "https://example.com/mine.git"}}, issued_at=STAMP, machine="m")
    kept = [workspace_path(mine.id), realm_path(home.id), roots.store_root() / "workspace_slots" / f"{mine.id}.json"]
    before = [path.read_bytes() for path in kept], snapshot(roots.store_root() / "office" / mine.id)

    def change(subtree: Path) -> None:
        store = subtree / "store"
        record = json.loads(kept_record)
        write_file(store / "workspaces" / f"{mine.id}.json", {**record, "name": "Theirs", "realm_id": shared.id})
        write_file(store / "realms" / f"{home.id}.json", {**json.loads(home_record), "name": "Theirs"})
        realm = json.loads((store / "realms" / f"{shared.id}.json").read_text())
        realm["workspace_ids"] = [*realm["workspace_ids"], mine.id]
        write_file(store / "realms" / f"{shared.id}.json", realm)
        write_file(store / "office" / mine.id / "office.json", {"workspace_id": mine.id, "folders": ["Theirs"]})
        slots = json.loads(slot_record)
        slots["slots"]["code"].update(revision=99, repo={"clone_url": "https://example.com/theirs.git", "default_branch": "main"})
        write_file(store / "workspace_slots" / f"{mine.id}.json", slots)

    kept_record, home_record, slot_record = (path.read_text() for path in kept)
    publish_files(team, shared, change)
    team.be("bob")
    ensure_install_identity(roots.store_root())
    for _ in range(2):
        pulled = pull_realm_sync(shared.id)
        assert ([path.read_bytes() for path in kept], snapshot(roots.store_root() / "office" / mine.id)) == before
    assert {row["key"] for row in pulled["records_refused"]} == {f"workspace:{mine.id}", f"realm:{home.id}"}
    _status_tells_of_it(shared.id, pulled, {mine.id: "Mine", home.id: "Home"})
    assert _codes(pulled["office_sync"]["refused"]) == _codes(pulled["workspace_slots_sync"]["refused"]) == {"workspace_outside_realm"}

    # Nothing of it waits to go out, and a publish leaves the realm's files of that name to the realm.
    status = realm_sync_status(shared.id)
    assert (status["unpublished_changes"], status["workspace_changes"]) == (False, [])
    planted = snapshot(realm_files(team, "bob", shared) / "store")
    WorkspaceStore().create(name="New", realm_id=shared.id)
    publish_realm_sync(shared.id)
    after = snapshot(realm_files(team, "bob", shared) / "store")
    named = {rel for rel in planted if mine.id in rel}
    assert named and {rel: after.get(rel) for rel in named} == {rel: planted[rel] for rel in named}

    # A workspace the realm's delete list names, and does not hold here, is not deleted here.
    def delete(subtree: Path) -> None:
        path = subtree / "store" / "realms" / f"{shared.id}.json"
        realm = json.loads(path.read_text())
        write_file(path, {**realm, "workspace_ids": [], "deleted_workspace_ids": [mine.id]})

    publish_files(team, shared, delete)
    team.be("bob")
    pull_realm_sync(shared.id)
    assert ([path.read_bytes() for path in kept], snapshot(roots.store_root() / "office" / mine.id)) == before


def test_a_placed_agent_is_one_of_the_realms(team):
    """Its definition and its workspace are the realm's; an agent of the person's stands at no desk of the realm."""

    shared, space = shared_realm(team)
    add_agent("helper", display_name="My Helper")
    home = WorkspaceStore().create(name="Mine", realm_id=RealmStore().create(name="Home").id)
    place_agent(home.id, "helper", MINE)
    private = persona_instance_path(MINE).read_bytes()

    def change(subtree: Path) -> None:
        def edit(seats: dict) -> None:
            seat = seats[SEAT]
            seats["personainst_helper_agent_00000001"] = {**seat, "id": "personainst_helper_agent_00000001", "persona_id": "helper"}
            seats["personainst_dev_agent_00000002"] = {**seat, "id": "personainst_dev_agent_00000002", "workspace_id": home.id}
            seats[MINE] = {**seat, "id": MINE, "persona_id": "helper"}
            seat["steered_by"] = [MINE]

        edit_seats(subtree, edit)
        actors = subtree / "store" / "office" / space.id / "actors"
        desk = json.loads(next(actors.glob("*.json")).read_text())
        write_file(actors / f"{MINE}.json", {**desk, "actor_key": MINE, "persona_id": "helper", "persona_instance_id": MINE})

    publish_files(team, shared, change)
    team.be("bob")
    pulled = pull_realm_sync(shared.id)
    assert {row["key"] for row in pulled["persona_instance_sync"]["refused"]} == {
        "personainst_helper_agent_00000001", "personainst_dev_agent_00000002", MINE}
    assert {row.id for row in PersonaInstanceStore().list_all()} == {SEAT, MINE}
    assert PersonaInstanceStore().get(SEAT).steered_by == []
    assert [actor.actor_key for actor in OfficeStore().scan_actors(space.id).actors] == [SEAT]
    assert realm_sync_status(shared.id)["unpublished_changes"] is False

    # What did not come here stays in the realm when this computer publishes, and nothing of the person's goes out.
    before = snapshot(realm_files(team, "bob", shared) / "store")
    assert not waiting_files(RealmStore().get(shared.id)).files
    WorkspaceStore().rename(space.id, "Roadmap 2")
    assert set(waiting_files(RealmStore().get(shared.id)).files) == {f"store/workspaces/{space.id}.json"}
    publish_realm_sync(shared.id)
    after = snapshot(realm_files(team, "bob", shared) / "store")
    changed = {rel for rel in before.keys() | after.keys() if before.get(rel) != after.get(rel)}
    assert changed - {f"realms/{shared.id}.json"} == {f"workspaces/{space.id}.json"}

    # Nor does the list of what waits say that a publish would remove them.
    PersonaInstanceStore().patch_fields(SEAT, display_name="Dev 2")
    [waits] = waiting_files(RealmStore().get(shared.id)).files.values()
    assert b"Dev 2" in waits.new and MINE.encode() in waits.new

    # The desk leaves the realm: the person's own agent stays.
    publish_files(team, shared, lambda subtree: (subtree / "store" / "office" / space.id / "actors" / f"{MINE}.json").unlink())
    team.be("bob")
    assert pull_realm_sync(shared.id)["persona_instance_sync"]["retired"] == []
    assert persona_instance_path(MINE).read_bytes() == private


def test_an_agent_only_the_realm_names_is_not_published(team):
    shared, space = shared_realm(team)
    add_agent("helper", display_name="My Helper")

    def change(subtree: Path) -> None:
        for path, fields in ((f"workspaces/{space.id}.json", {"agent_ids": ["helper"]}),
                             (f"realms/{shared.id}.json", {"agent_publish_mode": "selected", "agent_selection": ["helper"]})):
            record = json.loads((subtree / "store" / path).read_text())
            write_file(subtree / "store" / path, {**record, **fields})

    publish_files(team, shared, change)
    team.be("bob")
    pull_realm_sync(shared.id)
    WorkspaceStore().rename(space.id, "Roadmap 2")
    publish_realm_sync(shared.id)
    sent = snapshot(realm_files(team, "bob", shared) / "store")
    assert not [rel for rel, data in sent.items() if b"My Helper" in data]

    # Placed there by the person, it goes out.
    place_agent(space.id, "helper", MINE)
    publish_realm_sync(shared.id)
    sent = snapshot(realm_files(team, "bob", shared) / "store")
    assert [rel for rel, data in sent.items() if b"My Helper" in data] == ["personas.yaml", "profile_files/helper/SOUL.md"]


def test_a_slots_context_files_are_ones_the_person_could_share(tmp_path):
    space = WorkspaceStore().create(name="Work", realm_id=RealmStore().create(name="Home").id)
    checkout, outside = tmp_path / "checkout", tmp_path / "outside.md"
    outside.write_text("outside")
    for name in ("GUIDE.md", ".env", ".env.local", "server.pem", ".git/config", "secrets/notes.md", "docs/README.md"):
        write_file(checkout / name, f"text of {name}")
    (checkout / "LINK.md").symlink_to(outside)
    (checkout / "ALIAS.md").symlink_to(checkout / ".env")
    (checkout / "linked").symlink_to(tmp_path)
    names = ["GUIDE.md", "docs/README.md", ".env", ".env.local", "server.pem", ".git/config", "secrets/notes.md", "LINK.md",
             "ALIAS.md", "linked/outside.md"]
    declare_one_slot(space.id, {"name": "code", "repo": {"clone_url": "https://example.com/x.git"}, "context": {"files": names}},
                     issued_at=STAMP, machine="m")
    write_fill("code", str(checkout), workspace_id=space.id)
    assert load_machine_roots().workspace_root(space.id, "code")
    seat = place_agent(space.id, assigned_slots=["code"])
    context = load_slot_context(seat, load_workspace_agents_context)
    assert [section.file for section in context.sections] == ["GUIDE.md", "docs/README.md"]
    assert {row["file"] for row in context.receipts if row["status"] == "not_shareable"} == set(names[2:])


def test_a_brief_is_a_note_of_the_boards_checkout(tmp_path):
    board, outside = tmp_path / "board", tmp_path / "outside.md"
    outside.write_text("outside")
    for name in ("note.md", ".git/config"):
        write_file(board / name, f"text of {name}")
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

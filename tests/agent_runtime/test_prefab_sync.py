"""What a realm gets of the prefabs and maps on this computer: the prefabs shared to it and the maps its levels name."""

from __future__ import annotations

import json

import pytest

from agent_runtime.office import PrefabLabelTaken, PrefabStore, shared_prefab_path
from agent_runtime.realm_families import LEVEL_FAMILY, MapStore
from agent_runtime.realm_git import sync_repo_path
from agent_runtime.realm_kit import DocumentStore
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync, realm_sync_status
from agent_runtime.store import RealmStore, WorkspaceStore
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team


def _prefab(label: str) -> bytes:
    return json.dumps({"v": 1, "id": "p", "label": label, "document": {"nodes": []}}).encode()


def _map(name: str) -> bytes:
    return json.dumps({"version": 4, "name": name, "props": []}).encode()


@pytest.fixture
def team(tmp_path, monkeypatch):
    """Alice's realm, with a private prefab and one shared to it. Bob is a member who has pulled."""
    found = _Team(tmp_path, monkeypatch)
    (found.launch_home / "config.yaml").write_text("realm_sync:\n  git_backend: dulwich\n", encoding="utf-8")
    found.realm = found.found("alice", "Team", "srv_team").id
    found.room = WorkspaceStore().create(name="Office", realm_id=found.realm).id
    PrefabStore("alice").write("mine", _prefab("Mine"))
    PrefabStore("alice").write("desks", _prefab("Desks"))
    PrefabStore("alice").share("desks", found.realm)
    PrefabStore("alice").share("mine", "realm_other")
    publish_realm_sync(found.realm)
    found.join("bob", RealmStore().get(found.realm))
    return found


def _published(realm_id: str, kind: str) -> set[str]:
    clone = sync_repo_path(RealmStore().get(realm_id))
    return {path.stem for path in clone.rglob(f"store/{kind}/**/*.json")}


def _shared(realm_id: str) -> list[str]:
    return PrefabStore.shared(realm_id).list_prefab_tokens()


def test_a_publish_sends_only_what_was_shared_to_that_realm(team):
    assert _shared(team.realm) == ["desks"]
    assert PrefabStore.shared(team.realm).read("desks") == _prefab("Desks")
    assert _published(team.realm, "shared_prefabs") == {"desks"}
    assert _published(team.realm, "prefabs") == set()
    assert PrefabStore("alice").list_prefab_tokens() == []  # Bob's computer
    publish_realm_sync(team.realm)
    assert _published(team.realm, "shared_prefabs") == {"desks"}  # Bob's publish carries Alice's on


def test_a_prefab_taken_back_leaves_the_realm_and_stays_on_its_own_shelf(team):
    team.be("alice")
    PrefabStore.shared(team.realm).clear("desks")
    pull_realm_sync(team.realm)
    assert _shared(team.realm) == []  # not published yet, and no pull brings it back
    assert realm_sync_status(team.realm)["prefabs"]["unpublished"] == 1
    publish_realm_sync(team.realm)
    assert realm_sync_status(team.realm)["prefabs"]["unpublished"] == 0
    assert PrefabStore("alice").read("desks") == _prefab("Desks")

    team.be("bob")
    pull_realm_sync(team.realm)
    assert _shared(team.realm) == []
    publish_realm_sync(team.realm)
    assert _published(team.realm, "shared_prefabs") == set()


def test_a_changed_copy_stays_when_the_realm_drops_it(team):
    PrefabStore.shared(team.realm).write("desks", _prefab("Desks, turned"))
    team.be("alice")
    PrefabStore.shared(team.realm).clear("desks")
    publish_realm_sync(team.realm)
    team.be("bob")
    pull_realm_sync(team.realm)
    assert PrefabStore.shared(team.realm).read("desks") == _prefab("Desks, turned")


def test_an_unreadable_copy_here_takes_nothing_from_the_others(team):
    shared_prefab_path(team.realm, "desks").write_bytes(b"{")
    publish_realm_sync(team.realm)
    team.be("alice")
    pull_realm_sync(team.realm)
    assert _shared(team.realm) == ["desks"]


def test_a_prefab_filed_under_another_realm_is_not_taken(team):
    clone = sync_repo_path(RealmStore().get(team.realm))
    [found] = clone.rglob("store/shared_prefabs/*/desks.json")
    planted = found.parent.with_name("realm_other") / "planted.json"
    planted.parent.mkdir()
    planted.write_bytes(_prefab("Planted"))
    told = pull_realm_sync(team.realm)["prefab_sync"]
    assert [row["code"] for row in told["refused"]] == ["prefab_outside_realm"]
    assert _shared("realm_other") == []


def test_a_realm_holds_one_prefab_of_a_name(team):
    PrefabStore("bob").write("other", _prefab("desks"))
    with pytest.raises(PrefabLabelTaken):
        PrefabStore("bob").share("other", team.realm)


def test_a_realm_gets_only_the_maps_its_levels_name(team):
    team.be("alice")
    elsewhere = RealmStore().create(name="Elsewhere").id
    other = WorkspaceStore().create(name="Den", realm_id=elsewhere).id
    for token in ("used", "theirs", "spare"):
        MapStore().write(token, _map(token))
    for room, named in ((team.room, "used"), (other, "theirs")):
        DocumentStore(LEVEL_FAMILY).write(room, json.dumps({"version": 11, "map": named}).encode())
    publish_realm_sync(team.realm)
    assert _published(team.realm, "maps") == {"used"}
    # The realm's sheet and the automatic publish ask the status whether something waits: a map no room uses does not, a
    # changed one a room uses does. MUTATION: leave ``map_row`` out of the status's unpublished rows and the second reddens.
    for token, waits in (("spare", False), ("used", True)):
        MapStore().write(token, _map(f"{token} again"))
        status = realm_sync_status(team.realm)
        assert (status["maps"]["unpublished"], status["unpublished_changes"]) == (int(waits), waits)

    publish_realm_sync(team.realm)
    team.be("bob")
    pull_realm_sync(team.realm)
    assert MapStore().list_tokens() == ["used"]
    MapStore().write("bobs", _map("bobs"))
    publish_realm_sync(team.realm)
    assert _published(team.realm, "maps") == {"used"}

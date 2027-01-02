"""A map, a prefab, a room level and a monitor recipe both members changed: no publish sends one before its person chose."""

from __future__ import annotations

import json
import shutil

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.lens import LENS_RECIPE_FAMILY
from agent_runtime.lens.recipe_shelf import recipe_document, recipe_token
from agent_runtime.office import SHARED_PREFAB_FAMILY
from agent_runtime.realm_families import LEVEL_FAMILY, MAP_FAMILY
from agent_runtime.realm_git import sync_repo_path
from agent_runtime.realm_kit import DocumentStore, RealmSyncError
from agent_runtime.realm_sync import held_documents, names_told, publish_realm_sync, pull_realm_sync
from agent_runtime.realms.membership.requests import local_review
from agent_runtime.store import RealmStore, WorkspaceStore
from tests.agent_runtime.lens.test_lens_recipe_realm_sync import _manifest
from tests.agent_runtime.test_persona_instance_drift import INSTANCE_ID, _local
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

#: A recipe has no words of its own: its check runs at each one's pace.
PACE = {"alice": 7000, "bob": 8000, "bob again": 9000}


@pytest.fixture
def held(tmp_path, monkeypatch):
    """Alice published one document of each kind; Bob had one of the same name with other words, and pulled."""
    team = _Team(tmp_path, monkeypatch)
    (team.launch_home / "config.yaml").write_text("realm_sync:\n  git_backend: dulwich\n", encoding="utf-8")
    team.realm = team.found("alice", "Team", "srv_team")
    team.room = room = WorkspaceStore().create(name="Office", realm_id=team.realm.id).id
    team.documents = {"map": (MAP_FAMILY, "m1"), "prefab": (SHARED_PREFAB_FAMILY, f"{team.realm.id}/p1"), "level": (LEVEL_FAMILY, room),
                      "lens_recipe": (LENS_RECIPE_FAMILY, recipe_token(room, "site-health"))}
    _write(team, "alice")
    publish_realm_sync(team.realm.id)
    team.be("bob")
    _write(team, "bob")
    team.join("bob", team.realm)
    return team


def _write(team, words: str) -> None:
    for kind in team.documents:
        _write_one(team, kind, words)


def _write_one(team, kind: str, words: str) -> None:
    family, token = team.documents[kind]
    raw = json.dumps({"version": 1, "map": "m1", "name": "Name", "label": "Name", "document": {}, "words": words}).encode()
    if family is LENS_RECIPE_FAMILY:
        raw = recipe_document(team.room, _manifest(interval_ms=PACE[words]))
    DocumentStore(family).write(token, raw)


def _said(raw: bytes) -> str:
    return json.loads(raw).get("words") or next(who for who, pace in PACE.items() if str(pace) in raw.decode())


def _words(team) -> dict[str, str]:
    return {kind: _said(DocumentStore(family).read(token)) for kind, (family, token) in team.documents.items()}


def _published(team, kind: str):
    """The document's file in this member's clone of the realm."""
    family, token = team.documents[kind]
    clone = sync_repo_path(RealmStore().get(team.realm.id))
    return next(clone.rglob("store")).parent / family.published_relative_path(token)


def _rows(team) -> dict[str, tuple]:
    """Each kind that waits, with the scope its choice is made in."""
    return {row["family"]: (row, scope) for scope in ({"workspace_id": None}, {"workspace_id": team.room})
            for row in local_review("sync.status", team.realm.id, **scope)["document_holds"]["items"]
            if row["hold_revision"]}


def _choose(team, kind: str, take: str, waiting: dict) -> str:
    """Whose copy was put away."""
    row, scope = waiting[kind]
    done = local_review("sync.resolve", team.realm.id, **scope, family=kind, key=row["key"], take=take, dry_run=False,
                        yes=True, expected_hold_revision=row["hold_revision"])
    return _said((roots.store_root() / done["kept_at"]).read_bytes())


def test_a_held_document_waits_for_the_choice(held):
    publish_realm_sync(held.realm.id)
    assert {_said(_published(held, kind).read_bytes()) for kind in held.documents} == {"alice"}
    assert set(_words(held).values()) == {"bob"}

    waiting = _rows(held)
    assert {kind: row["label"] for kind, (row, _) in waiting.items()} == {
        "map": "Name", "prefab": "Name", "level": "Office", "lens_recipe": "site-health"}
    choice = {"map": "local", "prefab": "remote", "level": "remote", "lens_recipe": "local"}
    assert {kind: _choose(held, kind, take, waiting) for kind, take in choice.items()} == {
        "map": "alice", "prefab": "bob", "level": "bob", "lens_recipe": "alice"}
    assert _rows(held) == {}
    publish_realm_sync(held.realm.id)
    held.be("alice")
    pull_realm_sync(held.realm.id)
    assert _words(held) == {"map": "bob", "prefab": "alice", "level": "alice", "lens_recipe": "bob"}


def test_documents_made_alike_by_hand_wait_no_longer(held):
    _write(held, "alice")
    pull_realm_sync(held.realm.id)
    assert _rows(held) == {}


def test_what_can_go_wrong_with_a_choice(held, monkeypatch):
    # The team took every map away, and its prefab cannot be read: only Bob's own can stand, and does.
    shutil.rmtree(_published(held, "map").parent)
    _published(held, "prefab").write_bytes(b"[]")
    waiting = _rows(held)
    for kind in ("map", "prefab"):
        row = waiting[kind][0]
        assert (row["offers"]["local"]["allowed"], row["offers"]["remote"]["allowed"]) == (True, False)
        with pytest.raises(RealmSyncError) as refused:
            _choose(held, kind, "remote", waiting)
        assert refused.value.code == "hold_unavailable"
    assert _choose(held, "map", "local", waiting) == "alice"

    # Bob saves the level while the choice for the team's is made.
    put_away = held_documents._put_away
    monkeypatch.setattr(held_documents, "_put_away", lambda *args: (put_away(*args), _write_one(held, "level", "bob again"))[0])
    with pytest.raises(RealmSyncError) as refused:
        _choose(held, "level", "remote", waiting)
    assert refused.value.code == "row_changed"
    assert (_words(held)["map"], _words(held)["level"]) == ("bob", "bob again")
    assert set(_rows(held)) == {"prefab", "level", "lens_recipe"}

    # A pull of a realm without any recipe ends the wait of a recipe.
    shutil.rmtree(_published(held, "lens_recipe").parent.parent)
    pull_realm_sync(held.realm.id)
    assert "lens_recipe" not in _rows(held)


def test_a_status_names_what_it_tells_by_id(held):
    _choose(held, "level", "local", _rows(held))
    status = local_review("sync.status", held.realm.id, workspace_id=None)
    assert [row["container"] for row in status["store_drift"]["items"]] == [held.room]
    assert status["names"] == {held.room: "Office"}
    # The pull's account beside it: an agent, its canvas, a prefab; one that is gone from here has no name.
    _local(held.room)
    prefab = held.documents["prefab"][1]
    told = {"held": [INSTANCE_ID, prefab], "refused": [{"key": f"runtime:{INSTANCE_ID}", "code": "gone_agent"}]}
    assert names_told(told) == {INSTANCE_ID: "Neko", f"runtime:{INSTANCE_ID}": "Neko", prefab: "Name"}
    # An id inside a longer key is named by itself: a record's, a desk's surface, a desk, a slot file.
    realm = held.realm.id
    assert names_told([{"key": f"realm:{realm}"}, f"{held.room}:office", "workspace:gone"]) == {realm: "Team", held.room: "Office"}
    assert names_told(f"workspace:{held.room}") == names_told(f"{held.room}.json") == {held.room: "Office"}
    assert names_told(f"{held.room}:actor:{INSTANCE_ID}") == {held.room: "Office", INSTANCE_ID: "Neko"}

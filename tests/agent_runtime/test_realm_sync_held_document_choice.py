"""A map, a prefab, a room level and a monitor recipe both members changed: no publish sends one before its person chose."""

from __future__ import annotations

import json

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.lens import LENS_RECIPE_FAMILY
from agent_runtime.lens.recipe_shelf import recipe_document, recipe_token
from agent_runtime.office import PREFAB_FAMILY
from agent_runtime.realm_families import LEVEL_FAMILY, MAP_FAMILY
from agent_runtime.realm_kit import DocumentStore
from agent_runtime.realm_sync import pull_realm_sync
from agent_runtime.realms.membership.requests import local_review
from agent_runtime.store import WorkspaceStore
from tests.agent_runtime.lens.test_lens_recipe_realm_sync import _manifest
from tests.agent_runtime.test_realm_sync_first_publish_by_two import REALM, _publish, two


@pytest.fixture
def shared(two):
    """Both have one document of each kind; then each changes all four, and Alice publishes first."""
    two.be("alice")
    room = WorkspaceStore().create(name="Office", realm_id=REALM).id
    two.documents = {"map": (MAP_FAMILY, "m1"), "prefab": (PREFAB_FAMILY, "default/p1"), "level": (LEVEL_FAMILY, room),
                     "lens_recipe": (LENS_RECIPE_FAMILY, recipe_token(room, "site-health"))}
    two.room = room
    _write(two, "both")
    _publish()
    two.be("bob")
    DocumentStore(PREFAB_FAMILY).clear("default/p1")
    pull_realm_sync(REALM)
    two.be("alice")
    _write(two, "alice")
    _publish()
    two.be("bob")
    _write(two, "bob")
    return two


#: A recipe has no words of its own: its check runs at each one's pace.
PACE = {"both": 7000, "alice": 8000, "bob": 9000}


def _write(two, words: str) -> None:
    for family, token in two.documents.values():
        raw = json.dumps({"version": 1, "name": "Name", "label": "Name", "document": {}, "words": words}).encode()
        if family is LENS_RECIPE_FAMILY:
            raw = recipe_document(two.room, _manifest(interval_ms=PACE[words]))
        DocumentStore(family).write(token, raw)


def _said(raw: bytes) -> str:
    found = json.loads(raw)
    return found.get("words") or next(who for who, pace in PACE.items() if str(pace) in raw.decode())


def _words(two) -> dict[str, str]:
    return {kind: _said(DocumentStore(family).read(token)) for kind, (family, token) in two.documents.items()}


#: What Bob chooses for each: his own, or the team's.
CHOICE = {"map": "local", "prefab": "remote", "level": "remote", "lens_recipe": "local"}


def _choose(two) -> dict[str, str]:
    """Bob chooses for all four, the level and the recipe in their workspace; answers whose copy was put away."""
    kept = {}
    for scope in ({"workspace_id": None}, {"workspace_id": two.room}):
        for row in local_review("sync.status", REALM, **scope)["document_holds"]["items"]:
            kind, take = row["family"], CHOICE[row["family"]]
            assert row["label"] == {"level": "Office", "lens_recipe": "site-health"}.get(kind, "Name")
            if not row["offers"][take]["allowed"]:
                continue
            done = local_review("sync.resolve", REALM, **scope, family=kind, key=row["key"], take=take, dry_run=False, yes=True,
                                expected_hold_revision=row["hold_revision"])
            kept[kind] = _said((roots.store_root() / done["kept_at"]).read_bytes())
    return kept


@pytest.mark.parametrize("two", ["dulwich"], indirect=True)
def test_a_held_document_waits_for_the_choice(shared):
    pull_realm_sync(REALM)
    _publish()
    shared.be("alice")
    pull_realm_sync(REALM)
    assert set(_words(shared).values()) == {"alice"}

    shared.be("bob")
    assert set(_words(shared).values()) == {"bob"}
    assert _choose(shared) == {"map": "alice", "prefab": "bob", "level": "bob", "lens_recipe": "alice"}
    pull_realm_sync(REALM)  # asks nothing again
    status = local_review("sync.status", REALM, workspace_id=None)
    assert status["document_holds"]["items"] == status["holds"]["items"] == status["prefabs"]["held"] == []
    _publish()
    shared.be("alice")
    pull_realm_sync(REALM)
    assert _words(shared) == {"map": "bob", "prefab": "alice", "level": "alice", "lens_recipe": "bob"}

    # Changed by both again, and made alike by hand: the next pull ends the wait by itself.
    _write(shared, "both")
    _publish()
    shared.be("bob")
    _write(shared, "bob")
    pull_realm_sync(REALM)
    _write(shared, "both")
    pull_realm_sync(REALM)
    assert local_review("sync.status", REALM, workspace_id=shared.room)["document_holds"]["items"] == []

"""`realm sync status` says a workspace slot added, edited or removed waits for the publish.

RT-REALM-SLOTS-ADDED-WAIT-UNSEEN-UNTIL-A-HAND-PUBLISH: the owner added a slot to his shared realm, the
status read ``unpublished_changes: false``, so nothing prompted a publish and his teammate never saw the
slot. Seen live 2026-11-16 (w1115e-rs, staging, two accounts). The status now asks the publish's own
compare (``publish.publish_set_changes``), so every family the publish writes counts. A machine's own
``machines.<id>`` report, re-stamped by every re-probe, does not (owner RULED 2026-11-16).

Pinned through the app's doors: ``runtime.workspace.slots.declare`` and ``runtime.realm.sync.status``.
Killing mutations are named per test.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from tests.agent_runtime.realm_reviews import reviewed
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
from agent_runtime.store import WorkspaceStore
from agent_runtime.workspaces import live_slots, load_document
from tests.agent_runtime.test_workspace_move_leaves_every_realm import _own_realm
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _shared_workspace, _Team

CLONE_URL = "https://github.com/ArcadiaLabsLLC/EterniaLauncher.git"
STAMPS = ("2026-11-16T10:00:00+00:00", "2026-11-16T11:00:00+00:00", "2026-11-16T12:00:00+00:00")


@pytest.fixture
def team(tmp_path, monkeypatch):
    return _Team(tmp_path, monkeypatch)


def _call(method: str, params: dict) -> dict:
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": method, "params": reviewed(method, params)})
    assert "error" not in reply, reply
    return reply["result"]


def _slot(name: str, branch: str = "main") -> dict:
    return {"name": name, "repo": {"clone_url": CLONE_URL, "default_branch": branch}, "context": {"role": "docs"}}


def _declare(workspace_id: str, slots: list[dict], issued_at: str) -> None:
    _call("runtime.workspace.slots.declare", {"workspace_id": workspace_id, "slots": slots, "issued_at": issued_at})


def _slot_waiting(realm_id: str) -> tuple[bool, list[str]]:
    """``(unpublished_changes, the slot documents the next publish would write)`` as the app reads them."""
    status = _call("runtime.realm.sync.status", {"realm_id": realm_id})
    return status["unpublished_changes"], [p for p in status["publish_changes"] if p.startswith("store/workspace_slots/")]


def _reprobe(workspace_id: str) -> None:
    from agent_runtime.workspaces import report

    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stdout=CLONE_URL + "\n", stderr="")

    report(workspace_id, run=runner)


def test_a_slot_added_edited_or_removed_lights_the_flag_until_the_publish(team):
    """One player, her own realm: each slot change lights "unpublished changes", naming the slot document,
    until she publishes; a re-probe alone does not (owner RULED 2026-11-16). Her other realm has nothing to
    publish from it: a slot is in no publish but its own workspace's realm's.

    Mutations: drop ``or publish_changes`` from ``unpublished_changes`` in ``realm_sync_status`` -> the flag
    reads False over the added slot, red (the owner's report); in ``publish_set_changes`` make ``_counts``
    answer True for a slot document -> the re-probe lights the flag, red; publish every workspace's slot
    documents with a realm -> the other realm waits too, red."""
    home = _own_realm(team, "desk", "Home")
    workspace = WorkspaceStore().create(name="Docs", realm_id=home.id)
    away = _own_realm(team, "desk", "Away")
    WorkspaceStore().create(name="Barn", realm_id=away.id)
    publish_realm_sync(away.id)
    publish_realm_sync(home.id)
    assert _slot_waiting(home.id) == (False, [])
    document = f"store/workspace_slots/{workspace.id}.json"

    for stamp, slots in zip(STAMPS, ([_slot("rsdocs")], [_slot("rsdocs", branch="dev")], [])):
        _declare(workspace.id, slots, stamp)
        assert _slot_waiting(home.id) == (True, [document])
        assert _slot_waiting(away.id) == (False, [])
        publish_realm_sync(home.id)
        assert _slot_waiting(home.id) == (False, [])
        _reprobe(workspace.id)
        assert _slot_waiting(home.id) == (False, [])


def test_a_slot_the_owner_adds_reaches_the_member_on_the_next_pull_after_his_publish(team):
    """Alice adds, edits and removes ``rsdocs`` in the shared realm; each waits in her status, and each
    publish carries it to Bob. The team fixture's members share one skills folder, which lights the flag on
    its own, so this one reads the slot paths (the own-realm test above pins the flag).

    Mutation: in ``publish_set_changes`` return ``[]`` -> no slot document named while it waits, red."""
    shared, workspace = _shared_workspace(team)
    document = f"store/workspace_slots/{workspace.id}.json"

    for stamp, slots in zip(STAMPS, ([_slot("rsdocs")], [_slot("rsdocs", branch="dev")], [])):
        team.be("alice")
        _declare(workspace.id, slots, stamp)
        assert _slot_waiting(shared.id)[1] == [document]
        publish_realm_sync(shared.id)
        assert _slot_waiting(shared.id)[1] == []
        team.be("bob")
        pull_realm_sync(shared.id)
        held = live_slots(load_document(workspace.id))
        assert {name: slot["repo"]["default_branch"] for name, slot in held.items()} == {
            slot["name"]: slot["repo"]["default_branch"] for slot in slots}


def test_a_member_s_re_probe_waits_for_nothing_and_the_reports_ride_the_next_real_publish(team):
    """Mutation: in ``publish_set_changes`` make ``_counts`` answer True for a slot document -> Bob's
    re-probe names the slot document as waiting, red."""
    shared, workspace = _shared_workspace(team)
    _declare(workspace.id, [_slot("rsdocs")], STAMPS[0])
    publish_realm_sync(shared.id)
    team.be("bob")
    pull_realm_sync(shared.id)

    for member in ("alice", "bob"):
        team.be(member)
        _reprobe(workspace.id)
        assert load_document(workspace.id).get("machines"), "the re-probe wrote no report"
        assert _slot_waiting(shared.id)[1] == []

    # Alice's report travels with her next real publish, verbatim.
    document = f"store/workspace_slots/{workspace.id}.json"
    team.be("alice")
    _declare(workspace.id, [_slot("rsdocs"), _slot("rsassets")], STAMPS[1])
    publish_realm_sync(shared.id)
    team.be("bob")
    pull_realm_sync(shared.id)
    assert set(live_slots(load_document(workspace.id))) == {"rsdocs", "rsassets"}
    published = json.loads((team.clone("alice", "srv_team") / "realms" / roots.safe_path_token(shared.id)
                            / document).read_text(encoding="utf-8"))
    assert published["machines"], "the real publish did not carry the machine report"


def test_a_member_reads_nothing_waiting_while_the_owner_lists_a_workspace_it_deleted(team):
    """RT-REALM-MEMBER-TOLD-UNPUBLISHED-OVER-A-WORKSPACE-NEVER-SHARED, seen live 2026-11-16: the owner's
    realm record still listed QA Fixture in ``workspace_ids`` while its own delete ledger held it (the
    owner's sheet: "Removed from realm"). The owner's publish shipped that record, the member's pull
    dropped the id (a workspace on the delete ledger is not a member), and the member's status named the
    realm record as waiting after every pull, though the member changed nothing. Bob also pulled a board,
    a card and an office row, and his clone lives at another path: none of it is his change.

    Mutations, each red here:
    * in ``artifacts._published_realm_record`` drop the ``drop_left_workspace_ids`` call -> the published
      record lists QA Fixture;
    * in ``publish._realm_record_waits`` compare the published bytes instead -> Bob's record waits (his
      ``sync_manifest_ref`` and the dropped id);
    * in ``publish_set_changes`` drop the ``counted_elsewhere`` test -> Bob's pulled board, card and office
      rows wait (``updated_by: realm_sync``)."""
    from agent_runtime.store import RealmStore

    shared, _workspace = _shared_workspace(team)
    fixture = WorkspaceStore().create(name="QA Fixture", realm_id=shared.id)
    # The team held QA Fixture before the owner deleted it (as live): a leave the team never held is not
    # published at all (MC-REALM-A-WORKSPACE-THAT-ONLY-PASSED-THROUGH-ASKS-TO-BE-PUBLISHED).
    publish_realm_sync(shared.id)
    realm = RealmStore().get(shared.id)
    if fixture.id not in realm.workspace_ids:
        realm.workspace_ids.append(fixture.id)
    realm.deleted_workspace_ids = [*(realm.deleted_workspace_ids or []), fixture.id]
    RealmStore().save(realm)
    assert fixture.id in RealmStore().get(shared.id).workspace_ids  # the owner's state, as read live
    publish_realm_sync(shared.id)
    record = f"store/realms/{roots.safe_path_token(shared.id)}.json"
    published = json.loads((team.clone("alice", "srv_team") / "realms" / roots.safe_path_token(shared.id)
                            / record).read_text(encoding="utf-8"))
    assert fixture.id not in published.get("workspace_ids", [])
    assert fixture.id in published["deleted_workspace_ids"]

    team.be("bob")
    for _ in range(2):
        pull_realm_sync(shared.id)
        assert _call("runtime.realm.sync.status", {"realm_id": shared.id})["publish_changes"] == []
    team.be("alice")
    assert _call("runtime.realm.sync.status", {"realm_id": shared.id})["publish_changes"] == []

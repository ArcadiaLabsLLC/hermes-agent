"""Machine-local agents stay private through the agents and realms doors."""

from __future__ import annotations

import json

import pytest

from agent_runtime.agents import PersonaInstanceStore, persona_instance_path, scan_instance_visibility
from agent_runtime.vocabulary import is_machine_local_instance
from agent_runtime.flow_charts import FlowGraphStore, parse_flow_graph_doc
from agent_runtime.office import OfficeStore
from agent_runtime.realm_families.flow_graph_sync import flow_graph_baseline_key
from agent_runtime.realm_families import (
    instance_baseline_key,
    read_office_baseline,
    write_flow_graph_baseline,
    write_office_baseline,
    write_persona_instance_baseline,
)
from agent_runtime.realm_sync import publish_realm_sync, resolve_realm_sync_artifacts, store_drift_items
from agent_runtime.realm_families.persona_instance_sync.projection import project_persona_instances
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import PersonaInstancesUnreadable, yaml_io
from tests.agent_runtime.test_persona_instance_publish import _make_realm_workspace, _mint_instance, _payload
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team, _git

PRIVATE = "personainst_qa_agent_01aa88cc"
SHARED = "personainst_dev_agent_9222c0de"
STAMP = "2026-11-21"


def _desk(ws, key, persona, **fields):
    row = _mint_instance(key, persona_id=persona, **fields)
    OfficeStore().upsert_actor(ws, _payload(persona, instance_id=key))
    return row


def _files(realm):
    return {a.relative_path: a.read_bytes() for a in resolve_realm_sync_artifacts(realm)}


def _drift(realm, ws):
    return [item.spec for item in store_drift_items(realm, [WorkspaceStore().get(ws)])]


@pytest.mark.parametrize(("key", "placed", "stamp"), [
    (PRIVATE, True, STAMP),
    (PRIVATE, False, STAMP),
    ("personainst_qa", True, None),
], ids=["stamped-placed", "held-unplaced", "reserved-stale-scope"])
def test_private_desk_and_instance_never_travel_or_drift(key, placed, stamp):
    realm, ws = _make_realm_workspace()
    local = _desk(ws, key, "qa", adopted_from_global=stamp, workspace_id=ws if placed else None)
    public = _desk(ws, SHARED, "dev", workspace_id=ws)
    files = _files(realm)
    assert any(SHARED in path for path in files)
    assert all(key not in path and key.encode() not in data for path, data in files.items())
    assert set(yaml_io.load(files["store/persona_instances.yaml"])["instances"]) == {SHARED}
    drift = _drift(realm, ws)
    assert sum(SHARED in item for item in drift) >= 2
    assert all(key not in item for item in drift)
    assert is_machine_local_instance(local) and not is_machine_local_instance(public)
    assert project_persona_instances([key], records={key: local}).skipped_local == [key]


@pytest.mark.parametrize("failure", ["decode", "misfiled", "listing"])
def test_incomplete_visibility_refuses_export_and_never_invents_removals(monkeypatch, failure):
    realm, ws = _make_realm_workspace()
    _desk(ws, PRIVATE, "qa", workspace_id=ws, adopted_from_global=STAMP)
    write_flow_graph_baseline(realm, {flow_graph_baseline_key("runtime:" + PRIVATE): "old"})
    if failure == "decode":
        persona_instance_path(PRIVATE).write_text("{broken", encoding="utf-8")
    elif failure == "misfiled":
        path = persona_instance_path(PRIVATE)
        body = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**body, "id": SHARED}), encoding="utf-8")
    else:
        def unreadable(_store):
            raise PermissionError("listing failed")
        monkeypatch.setattr(PersonaInstanceStore, "scan_all", unreadable)
    with pytest.raises(RealmSyncError) as caught:
        _files(realm)
    assert caught.value.code == "instance_visibility_unknown"
    assert all(PRIVATE not in item for item in _drift(realm, ws))
    with pytest.raises(PersonaInstancesUnreadable):
        scan_instance_visibility()


def test_retired_private_key_is_absent_from_surface_and_stale_removals():
    realm, ws = _make_realm_workspace()
    _desk(ws, PRIVATE, "qa", workspace_id=ws, adopted_from_global=STAMP)
    _desk(ws, SHARED, "dev", workspace_id=ws)
    PersonaInstanceStore().retire(PRIVATE)
    OfficeStore().remove_actor(ws, SHARED)
    assert PRIVATE in OfficeStore().get_surface(ws).archived_actor_keys
    write_office_baseline(realm, {f"{ws}:actor:{key}": "old" for key in (PRIVATE, SHARED)})
    write_persona_instance_baseline(realm, {instance_baseline_key(PRIVATE): "old"})
    write_flow_graph_baseline(realm, {flow_graph_baseline_key("runtime:" + PRIVATE): "old"})
    surface = json.loads(next(data for path, data in _files(realm).items() if path.endswith("/office.json")))
    assert surface["archived_actor_keys"] == [SHARED]
    drift = _drift(realm, ws)
    assert any(SHARED in item for item in drift)
    assert all(PRIVATE not in item for item in drift)
    assert PRIVATE in OfficeStore().get_surface(ws).archived_actor_keys


def test_a_shared_child_keeps_only_public_references_in_the_published_git_tree(tmp_path, monkeypatch):
    team = _Team(tmp_path, monkeypatch)
    realm = team.found("alice", "Team", "srv_privacy")
    ws = WorkspaceStore().create(name="Shared", realm_id=realm.id).id
    _desk(ws, PRIVATE, "qa", workspace_id=ws, adopted_from_global=STAMP)
    parent = "personainst_dev_agent_1130bc01"
    _desk(ws, parent, "dev", workspace_id=ws)
    _desk(ws, SHARED, "dev", workspace_id=ws, steered_by=[PRIVATE, parent], spawned_by=PRIVATE)
    for owner in (PRIVATE, SHARED):
        FlowGraphStore().set_doc(parse_flow_graph_doc({
            "graph_id": "runtime:" + owner,
            "nodes": [{"id": "a", "agent": PRIVATE}, {"id": "b", "agent": SHARED}],
            "edges": [{"from": "a", "to": "b"}],
        }))
    assert publish_realm_sync(realm.id)["state"] == "published"
    remote = team.remote(realm.server_id)
    names = _git(remote, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert all(PRIVATE not in path for path in names)
    data = {path: _git(remote, "show", "main:" + path) for path in names if path.endswith((".json", ".yaml"))}
    assert all(PRIVATE not in content for content in data.values())
    body = yaml_io.load(next(v for k, v in data.items() if k.endswith("/persona_instances.yaml")))
    assert body["instances"][SHARED]["steered_by"] == [parent]
    assert "spawned_by" not in body["instances"][SHARED]
    graph = yaml_io.load(next(v for k, v in data.items() if k.endswith("/flow_graphs.yaml")))
    drawing, = graph["graphs"].values()
    assert drawing["edges"] == [] and [n["agent"] for n in drawing["nodes"]] == [SHARED]
    assert all(PRIVATE not in key for key in read_office_baseline(realm.id))
    assert all(PRIVATE not in item and SHARED not in item for item in _drift(realm.id, ws))
    assert PersonaInstanceStore().get(SHARED).steered_by == [PRIVATE, parent]


@pytest.mark.usefixtures("persisted_persona_samples")
def test_private_channels_remain_local_on_the_peer_doors():
    from agent_runtime.chat_turn import resolve_mission_chat_persona_id
    from agent_runtime.workspaces import DEFAULT_WORKSPACE_ID, ensure_default_scope
    from agent_runtime.devices import peer_roster_projection, read_chat_lane_tail

    ensure_default_scope(boot=True)
    key = "personainst_neko_supervisor"
    chat = f"persona_chat_{key}_0123456789ab"
    _desk(DEFAULT_WORKSPACE_ID, key, "neko_supervisor", workspace_id=DEFAULT_WORKSPACE_ID,
          default_chat_session_id=chat, adopted_from_global=STAMP)
    _desk(DEFAULT_WORKSPACE_ID, SHARED, "dev", workspace_id=DEFAULT_WORKSPACE_ID)
    handles = {row["handle"] for row in peer_roster_projection(scope_workspace_id=DEFAULT_WORKSPACE_ID, resolve_persona=resolve_mission_chat_persona_id)["rows"]}
    assert SHARED in handles and key not in handles
    from agent_runtime.vocabulary import session_belongs_to_chat_lane
    from agent_runtime.running_work import resolve_chat_lane_target

    rules = {"resolve_target": resolve_chat_lane_target, "session_in_lane": session_belongs_to_chat_lane}
    refused = read_chat_lane_tail(key, session_id=chat, peer=True, **rules)
    assert refused["ok"] is False and refused["error_kind"] == "unsupported_persona"
    assert read_chat_lane_tail(key, session_id=chat, **rules).get("error_kind") != "unsupported_persona"


def test_unreadable_archive_cannot_authorize_a_tombstone():
    realm, ws = _make_realm_workspace()
    _desk(ws, PRIVATE, "qa", workspace_id=ws, adopted_from_global=STAMP)
    store = PersonaInstanceStore()
    store.retire(PRIVATE)
    store.retired_instance_archive_path(PRIVATE).write_text("{", encoding="utf-8")
    with pytest.raises(RealmSyncError, match="private"):
        _files(realm)
    assert not _drift(realm, ws)

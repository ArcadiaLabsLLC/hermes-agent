"""The office push without the frame: ``runtime.office.subscribe``, then an office write, then one
``runtime.office.patch`` ``{workspace_id}`` to that workspace's subscribers only (row
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL)."""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from agent_runtime.office import OfficeStore, office_conflict_path
from agent_runtime.realm_families.office_sync import apply_office_pull
from agent_runtime.serve import OFFICE_SUBSCRIPTIONS
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods.serve_rpc.protocol import RpcContext
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.test_office_sync import _make_realm_workspace, _payload, _remote_actor, _write_remote_office

WATCHED = "ws_office_push_watched"
OTHER = "ws_office_push_other"
QA_INSTANCE = "personainst_qa_agent_9c8a382f"


@pytest.fixture(autouse=True)
def _released():
    yield
    for key in ("conn-a", "conn-b"):
        OFFICE_SUBSCRIPTIONS.release(key)


def _actor(x: float) -> dict:
    return {
        "persona_id": "qa",
        "persona_instance_id": QA_INSTANCE,
        "items": [{"item_id": QA_INSTANCE, "kind": "agent", "persona_id": "qa", "position": [x, 2.0], "scale": 1.0}],
    }


def _seed(store, workspace_id: str) -> None:
    seed_workspace_record(workspace_id)
    store.ensure_surface(workspace_id, created_by="seed")
    store.upsert_actor_outcome(workspace_id, _actor(1.0), updated_by="seed")


def _subscribe(workspace_id: str, key: str, sent: list, **extra) -> dict:
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "s", "method": "runtime.office.subscribe",
         "params": {"workspace_id": workspace_id, **extra}},
        RpcContext(emit=sent.append, connection_key=key),
    )


def test_an_office_write_pushes_one_patch_to_its_workspaces_subscriber_only():
    store = OfficeStore()
    _seed(store, WATCHED)
    _seed(store, OTHER)
    watched, other = [], []
    reply = _subscribe(WATCHED, "conn-a", watched, fold_entities=["office_actor", "incident"])
    assert reply["result"]["workspace_id"] == WATCHED
    assert reply["result"]["fold_entities"] == ["incident", "office_actor"]
    assert reply["result"]["replaced"] is False
    assert _subscribe(OTHER, "conn-b", other)["result"]["fold_entities"] == []

    # The write ``runtime.office.upsert`` makes.
    store.upsert_actor_outcome(WATCHED, _actor(5.0), updated_by="operator")

    assert watched == [{"jsonrpc": "2.0", "method": "runtime.office.patch", "params": {"workspace_id": WATCHED}}]
    assert other == []


def _call(method: str, workspace_id: str, **params) -> dict:
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "r", "method": method, "params": {"workspace_id": workspace_id, **params}},
    )["result"]


def _notice(workspace_id: str) -> dict:
    return {"jsonrpc": "2.0", "method": "runtime.office.patch", "params": {"workspace_id": workspace_id}}


def _conflicts(result: dict) -> tuple:
    return result["conflict_actor_keys"], result["conflict_guessed_keys"], result["conflict_kinds"]


def _divergent_office(subtree, *, remote_removed: bool = False) -> tuple[str, str]:
    realm_id, workspace_id = _make_realm_workspace()
    _write_remote_office(subtree, workspace_id, [_remote_actor(workspace_id, "dev", x=1.0)])
    apply_office_pull(realm_id, subtree)
    payload = _payload()
    payload["items"][0]["position"] = [7.0, 7.0]
    OfficeStore().upsert_actor(workspace_id, payload)
    remote = [] if remote_removed else [_remote_actor(workspace_id, "dev", x=9.0)]
    _write_remote_office(subtree, workspace_id, remote)
    return realm_id, workspace_id


def test_a_pull_wakes_only_its_office_watchers_and_keep_local_clears_the_hold(tmp_path):
    realm_id, workspace_id = _divergent_office(tmp_path)
    _seed(OfficeStore(), OTHER)
    watched, other = [], []
    assert _conflicts(_subscribe(workspace_id, "conn-a", watched)["result"]) == ([], [], {})
    _subscribe(OTHER, "conn-b", other)

    apply_office_pull(realm_id, tmp_path)
    assert watched == [_notice(workspace_id)]
    assert other == []
    read = _call("runtime.office.get", workspace_id)
    assert _conflicts(read) == (["dev"], [], {"dev": "changed"})
    baseline = _subscribe(workspace_id, "conn-b", other)["result"]
    assert {key: baseline[key] for key in read} == read

    result = _call("runtime.office.resolve_conflict", workspace_id, actor_key="dev", take="local",
                   review_version=read["conflict_review_versions"]["dev"])
    assert result["take"] == "local"
    assert watched == [_notice(workspace_id), _notice(workspace_id)]
    assert other == [_notice(workspace_id)]
    cleared = _call("runtime.office.get", workspace_id)
    assert _conflicts(cleared) == ([], [], {})
    assert cleared["items"] == read["items"]


def test_the_baseline_marks_a_filename_guess_and_a_remote_removal(tmp_path):
    realm_id, workspace_id = _divergent_office(tmp_path, remote_removed=True)
    apply_office_pull(realm_id, tmp_path)
    corrupt = office_conflict_path(workspace_id, "cannot-decode")
    corrupt.write_text("{", encoding="utf-8")

    watched = []
    result = _subscribe(workspace_id, "conn-a", watched)["result"]
    assert _conflicts(result) == (["cannot-decode", "dev"], ["cannot-decode"], {"dev": "removed"})
    assert _call("runtime.office.resolve_conflict", workspace_id, actor_key="dev", take="remote",
                   review_version=result["conflict_review_versions"]["dev"]) == {
        "actor_key": "dev", "take": "remote", "state": "archived",
    }
    assert watched and all(frame == _notice(workspace_id) for frame in watched)
    after = _call("runtime.office.get", workspace_id)
    assert after["items"] == []
    assert _conflicts(after) == (["cannot-decode"], ["cannot-decode"], {})


def test_a_pull_that_retires_a_hold_wakes_the_map_with_an_empty_ledger(tmp_path):
    realm_id, workspace_id = _divergent_office(tmp_path, remote_removed=True)
    apply_office_pull(realm_id, tmp_path)
    watched = []
    assert _conflicts(_subscribe(workspace_id, "conn-a", watched)["result"])[0] == ["dev"]

    _write_remote_office(tmp_path, workspace_id, [_remote_actor(workspace_id, "dev", x=1.0)])
    apply_office_pull(realm_id, tmp_path)
    assert watched == [_notice(workspace_id)]
    assert _conflicts(_call("runtime.office.get", workspace_id)) == ([], [], {})


def test_subscribe_registers_before_the_baseline_lock_and_get_takes_the_same_lock(tmp_path, monkeypatch):
    from agent_runtime.rpc_methods import office_read
    from agent_runtime.store import office_lock

    realm_id, workspace_id = _divergent_office(tmp_path)
    lock_entries = []

    @contextmanager
    def lock_at_rpc_boundary(requested_workspace):
        lock_entries.append(requested_workspace)
        if len(lock_entries) == 1:
            apply_office_pull(realm_id, tmp_path)
        with office_lock(requested_workspace):
            yield

    monkeypatch.setattr(office_read, "office_lock", lock_at_rpc_boundary)
    watched = []
    baseline = _subscribe(workspace_id, "conn-a", watched)["result"]
    assert watched == [_notice(workspace_id)]
    assert _conflicts(baseline) == (["dev"], [], {"dev": "changed"})
    assert _conflicts(_call("runtime.office.get", workspace_id)) == _conflicts(baseline)
    assert lock_entries == [workspace_id, workspace_id]


def test_a_failed_park_over_an_existing_hold_is_reported_without_a_push(tmp_path, monkeypatch):
    from agent_runtime.store import conflicts

    realm_id, workspace_id = _divergent_office(tmp_path)
    apply_office_pull(realm_id, tmp_path)
    sidecar = office_conflict_path(workspace_id, "dev")
    watched = []
    assert _conflicts(_subscribe(workspace_id, "conn-a", watched)["result"])[2] == {"dev": "changed"}
    _write_remote_office(tmp_path, workspace_id, [])
    write_json = conflicts.write_side_file

    def fail_sidecar(path, *args, **kwargs):
        if path == sidecar:
            raise OSError("test sidecar write fault")
        return write_json(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(conflicts, "write_side_file", fail_sidecar)
        summary = apply_office_pull(realm_id, tmp_path).as_dict()
        assert summary["conflicts"] == 0
        assert summary["held"] == []
        assert summary["holds_failed"] == [
            {"workspace_id": workspace_id, "actor_key": "dev", "kind": "edit_vs_remove"},
        ]
        assert watched == []

    apply_office_pull(realm_id, tmp_path)
    assert watched == [_notice(workspace_id)]
    assert _conflicts(_call("runtime.office.get", workspace_id)) == (["dev"], [], {"dev": "removed"})

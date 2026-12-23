"""A concurrent realm archive and workspace create or assignment cannot both win."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import file_locks
from agent_runtime.store import RealmStore, WorkspaceStore


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params})


@pytest.mark.parametrize("operation", ["create", "assign_realm"])
@pytest.mark.parametrize("archive_first", [True, False], ids=["archive-first", "workspace-first"])
def test_archive_serializes_with_workspace_membership(monkeypatch, operation, archive_first):
    realms = RealmStore()
    home = realms.create(name="Home")
    realms.set_active(home.id)
    target = realms.create(name="Destination")
    existing = None
    if operation == "assign_realm":
        existing = WorkspaceStore().create(name="Unassigned")
        params = {"workspace_id": existing.id, "realm_id": target.id}
        workspace_write = "save"
    else:
        params = {"name": "New workspace", "idempotency_key": "first", "realm_id": target.id}
        workspace_write = "create"
    archive = ("runtime.realm.archive", {"realm_id": target.id})
    membership = (f"runtime.workspace.{operation}", params)
    first, second = (archive, membership) if archive_first else (membership, archive)
    store, method = (RealmStore, "archive") if archive_first else (WorkspaceStore, workspace_write)
    write = getattr(store, method)
    acquire = file_locks.try_lock_exclusive
    first_at_write = Event()
    second_contended_or_finished = Event()

    def pause_before_write(*args, **kwargs):
        first_at_write.set()
        assert second_contended_or_finished.wait(10), "second request never contended or finished"
        return write(*args, **kwargs)

    def observe_contention(handle):
        try:
            acquire(handle)
        except file_locks.LockUnavailable:
            second_contended_or_finished.set()
            raise

    monkeypatch.setattr(store, method, pause_before_write)
    monkeypatch.setattr(file_locks, "try_lock_exclusive", observe_contention)
    with ThreadPoolExecutor(max_workers=2) as pool:
        winning = pool.submit(_rpc, first[0], **first[1])
        assert first_at_write.wait(10), "first request never reached its write"
        losing = pool.submit(_rpc, second[0], **second[1])
        # Without the admission lock the second request completes during the gap. With the lock
        # its actual contention releases the first writer; neither order depends on a sleep.
        losing.add_done_callback(lambda _: second_contended_or_finished.set())
        accepted = winning.result()["result"]
        rejected = losing.result()

    assert "error" in rejected, rejected
    refusal = rejected["error"]["data"]
    stored = realms.get(target.id)
    if archive_first:
        assert accepted["changed"] and stored.archived
        assert refusal["reason"] == "realm_archived"
        assert stored.workspace_ids == []
        assert WorkspaceStore().list_all(include_archived=True) == ([existing] if existing else [])
    else:
        assert refusal == {"reason": "realm_not_empty", "workspace_ids": [accepted["id"]]}
        assert not stored.archived
        assert stored.workspace_ids == [accepted["id"]]
        assert WorkspaceStore().get(accepted["id"]).realm_id == target.id


def test_create_joins_the_realm_without_overwriting_an_intervening_settings_change(monkeypatch):
    realms = RealmStore()
    realm = realms.create(name="Destination")
    create = WorkspaceStore.create

    def create_and_edit_settings(*args, **kwargs):
        workspace = create(*args, **kwargs)
        realms.set_agent_selection(realm.id, mode="selected", selection=["collaborator-edit"])
        return workspace

    monkeypatch.setattr(WorkspaceStore, "create", create_and_edit_settings)
    reply = _rpc("runtime.workspace.create", name="Joining", idempotency_key="join", realm_id=realm.id)
    stored = realms.get(realm.id)
    assert stored.workspace_ids == [reply["result"]["id"]]
    assert stored.agent_selection == ["collaborator-edit"]

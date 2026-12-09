"""Overlapping public creates and archives leave a workspace in a live realm, or no workspace."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from agent_runtime import locks, serve_rpc
from agent_runtime.store import RealmStore, WorkspaceStore


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params})


@pytest.mark.parametrize("first", ["archive", "create"])
def test_create_and_archive_serialize_their_decision_and_write(monkeypatch, first):
    realms = RealmStore()
    home = realms.create(name="Home")
    realms.set_active(home.id)
    target = realms.create(name="Destination")
    methods = {
        "create": ("runtime.workspace.create",
                   {"name": "New workspace", "idempotency_key": "first", "realm_id": target.id}),
        "archive": ("runtime.realm.archive", {"realm_id": target.id}),
    }
    second = "create" if first == "archive" else "archive"
    store, method = (RealmStore, "archive") if first == "archive" else (WorkspaceStore, "create")
    write = getattr(store, method)
    acquire = locks._try_acquire
    first_at_write = Event()
    second_contended_or_finished = Event()

    def pause_before_write(*args, **kwargs):
        first_at_write.set()
        assert second_contended_or_finished.wait(10), "second request never contended or finished"
        return write(*args, **kwargs)

    def observe_contention(handle):
        try:
            acquire(handle)
        except OSError:
            second_contended_or_finished.set()
            raise

    monkeypatch.setattr(store, method, pause_before_write)
    monkeypatch.setattr(locks, "_try_acquire", observe_contention)
    with ThreadPoolExecutor(max_workers=2) as pool:
        def submit(operation):
            verb, params = methods[operation]
            return pool.submit(_rpc, verb, **params)

        winning = submit(first)
        assert first_at_write.wait(10), "first request never reached its write"
        losing = submit(second)
        # Without the admission lock the second request completes during the gap. With the lock
        # its actual contention releases the first writer; neither order depends on a sleep.
        losing.add_done_callback(lambda _: second_contended_or_finished.set())
        accepted = winning.result()["result"]
        rejected = losing.result()

    assert "error" in rejected, rejected
    refusal = rejected["error"]["data"]
    stored = realms.get(target.id)
    if first == "archive":
        assert accepted["changed"] and stored.archived
        assert refusal["reason"] == "realm_archived"
        assert stored.workspace_ids == []
        assert WorkspaceStore().list_all(include_archived=True) == []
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
        realms.set_skill_selection(realm.id, mode="selected", selection=["collaborator-edit"])
        return workspace

    monkeypatch.setattr(WorkspaceStore, "create", create_and_edit_settings)
    reply = _rpc("runtime.workspace.create", name="Joining", idempotency_key="join", realm_id=realm.id)
    stored = realms.get(realm.id)
    assert stored.workspace_ids == [reply["result"]["id"]]
    assert stored.skill_selection == ["collaborator-edit"]

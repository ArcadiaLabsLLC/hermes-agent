"""The store door (``agent_runtime/store/__init__.py``): what its consumers get through it.

Upstream fork lines, fork features and RPC methods reach the stores only by the door's names; these pin the
end effect a consumer relies on.
"""

from __future__ import annotations

import errno


def test_an_upstream_seam_gets_the_host_store_secret_files_module():
    # MUTATION: lazy_door's submodule rule back to direct-child-only (source == f"{module}.{name}") -> red
    from agent_runtime.store import secret_files

    assert secret_files.__name__ == "agent_runtime.store.host_store.secret_files"
    assert callable(secret_files.bound) and callable(secret_files.view)


def test_a_patch_on_the_config_sub_facade_reaches_a_door_caller(monkeypatch):
    # MUTATION: _LAZY_EXPORTS maps load_agent_runtime_config to "agent_runtime.store.config.loader" -> red
    import agent_runtime.store as store

    def stub(*args, **kwargs):
        return "stubbed"

    monkeypatch.setattr("agent_runtime.store.config.load_agent_runtime_config", stub)

    assert store.load_agent_runtime_config() == "stubbed"


def test_each_os_error_class_gets_its_own_reason_specific_before_general():
    # MUTATION: an (OSError, "unwritable") row on top of _OS_ERROR_REASONS (general first) -> red
    from agent_runtime.store import os_error_reason

    assert os_error_reason(PermissionError(errno.EACCES, "x")) == "permission_denied"
    assert os_error_reason(FileNotFoundError(errno.ENOENT, "x")) == "root_missing"
    assert os_error_reason(NotADirectoryError(errno.ENOTDIR, "x")) == "root_not_a_directory"
    assert os_error_reason(OSError(errno.EIO, "x")) == "unwritable"


def test_store_counts_status_is_the_wire_dict(isolate_agent_runtime_root):
    # MUTATION: drop "archive_batches" from store_counts_status's counts -> red
    from agent_runtime.install_roots import paths
    from agent_runtime.store import store_counts_status

    root = paths.store_root()
    (root / "agents").mkdir(parents=True)
    (root / "agents" / "a.json").write_text("{}")
    (root / "agents" / "b.json").write_text("{}")
    (root / "runs").mkdir()
    (root / "runs" / "r.json").write_text("{}")
    (root / "deleted_archive" / "batch-1").mkdir(parents=True)

    assert store_counts_status() == {
        "current_schema_version": 1,
        "pending": False,
        "safe_to_run": True,
        "store_root": str(root),
        "counts": {"runs": 1, "agents": 2, "incidents": 0, "archive_batches": 1},
        "actions": [],
    }


def test_a_workspace_activation_writes_the_scope_row_just_before_its_event(monkeypatch):
    # MUTATION: base._emit_active_scope_patch returns before calling emit_scope_patch -> red
    from agent_runtime.store import (
        SCOPE_ENTITY,
        STATE_PATCHED_EVENT_TYPE,
        EventLog,
        RealmStore,
        WorkspaceStore,
        load_agent_runtime_config,
    )

    def patches_on(*args, **kwargs):
        cfg = load_agent_runtime_config(*args, **kwargs)
        cfg.read_model.delta_patches = True
        return cfg

    monkeypatch.setattr("agent_runtime.store.state_patch_rows.load_root_runtime_config", patches_on)
    log = EventLog()
    realms = RealmStore(event_log=log)
    workspaces = WorkspaceStore(event_log=log)
    realm = realms.create(name="Realm")
    space = workspaces.create(name="Space", realm_id=realm.id)
    realms.set_active(realm.id)
    before = len(log.tail(200))

    workspaces.set_active(space.id)

    switch = log.tail(200)[before:]
    assert [event.type for event in switch] == [STATE_PATCHED_EVENT_TYPE, "workspace.activated"]
    assert switch[0].payload["entity"] == SCOPE_ENTITY
    assert switch[0].payload["changed"] == {"active_workspace_id": space.id, "active_realm_id": realm.id}

"""The store door (``agent_runtime/store/__init__.py``): what its consumers get through it.

Upstream fork lines, fork features and RPC methods reach the stores only by the door's names; these pin the
end effect a consumer relies on.
"""

from __future__ import annotations

import errno
from tests.agent_runtime.event_rows import newest_events


def test_each_os_error_class_gets_its_own_reason_specific_before_general():
    # MUTATION: an (OSError, "unwritable") row on top of _OS_ERROR_REASONS (general first) -> red
    from agent_runtime.vocabulary import os_error_reason

    assert os_error_reason(PermissionError(errno.EACCES, "x")) == "permission_denied"
    assert os_error_reason(FileNotFoundError(errno.ENOENT, "x")) == "root_missing"
    assert os_error_reason(NotADirectoryError(errno.ENOTDIR, "x")) == "root_not_a_directory"
    assert os_error_reason(OSError(errno.EIO, "x")) == "unwritable"


def test_a_workspace_activation_appends_its_event_after_the_pointer_lands():
    from agent_runtime.store import EventLog, RealmStore, WorkspaceStore

    log = EventLog()
    realms = RealmStore(event_log=log)
    workspaces = WorkspaceStore(event_log=log)
    realm = realms.create(name="Realm")
    space = workspaces.create(name="Space", realm_id=realm.id)
    realms.set_active(realm.id)
    before = len(newest_events(200))

    workspaces.set_active(space.id)

    switch = newest_events(200)[before:]
    assert [event.type for event in switch] == ["workspace.activated"]
    assert switch[0].payload["workspace_id"] == space.id
    assert workspaces.active_id() == space.id

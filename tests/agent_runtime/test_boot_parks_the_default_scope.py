"""A store only a serve start made opens its realm's default workspace by itself.

Read the way Eternia reads it: a real serve boots, then ``runtime.realm.list`` and
``runtime.workspace.list`` over the loopback socket name the open realm and workspace
(RT-PKG-A-FRESH-INSTALL-OPENS-ITS-REALMS-DEFAULT-WORKSPACE-ITSELF). A workspace the
operator chose before the boot is never moved. That an older ``use`` intent still wins
over the boot's park is ``test_scope_use_serve_acceptance``'s owner test.
"""

from __future__ import annotations

from agent_runtime.chat_turn import DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID
from agent_runtime.store import RealmStore, WorkspaceStore
from tests.agent_runtime.test_serve_gateway_lane import _rpc, loopback_client, running_serve


def _open_scope() -> tuple[str | None, str | None]:
    with running_serve() as handle, loopback_client(handle) as connection:
        realms = _rpc(connection, "runtime.realm.list")["result"]
        workspaces = _rpc(connection, "runtime.workspace.list")["result"]
    return realms["active_realm_id"], workspaces["active_workspace_id"]


def test_a_serve_start_on_an_empty_store_opens_the_default(isolate_agent_runtime_root):
    assert _open_scope() == (DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID)


def test_a_workspace_chosen_before_the_boot_stays_open(isolate_agent_runtime_root):
    realm = RealmStore().create(name="Synced realm")
    chosen = WorkspaceStore().create(name="Chosen", realm_id=realm.id)
    WorkspaceStore().set_active(chosen.id)

    assert _open_scope() == (None, chosen.id)

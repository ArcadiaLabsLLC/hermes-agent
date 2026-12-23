"""A store only a serve start made opens its realm's default workspace by itself.

Read the way Eternia reads it: a real serve boots, then ``runtime.realm.list`` and
``runtime.workspace.list`` over the loopback socket name the open realm and workspace
(RT-PKG-A-FRESH-INSTALL-OPENS-ITS-REALMS-DEFAULT-WORKSPACE-ITSELF). A workspace the
operator chose before the boot is never moved, and an older local realm named Default is
an ordinary realm beside the fixed-id one, not adopted or refused
(RT-PKG-THE-DEFAULT-SCOPE-REPAIR-FOR-OLDER-DUPLICATE-SCOPES-IS-DELETED). That an older
``use`` intent still wins over the boot's park is ``test_scope_use_serve_acceptance``'s
owner test.
"""

from __future__ import annotations

import pytest

from agent_runtime.agents import AgentStore
from agent_runtime.serve_process.boot_sweeps import run_boot_sweeps
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.workspaces import DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID
from agent_runtime.store import RealmStore, WorkspaceStore
from hermes_cli.profiles import get_profile_dir
from tests.agent_runtime.test_serve_gateway_lane import _rpc, loopback_client, running_serve

pytestmark = pytest.mark.timeout(30)


def _open_scope(realm_ids: list[str] | None = None) -> tuple[str | None, str | None]:
    with running_serve() as handle, loopback_client(handle) as connection:
        realms = _rpc(connection, "runtime.realm.list")["result"]
        workspaces = _rpc(connection, "runtime.workspace.list")["result"]
    if realm_ids is not None:
        realm_ids.extend(sorted(row["id"] for row in realms["realms"]))
    return realms["active_realm_id"], workspaces["active_workspace_id"]


def test_a_serve_start_on_an_empty_store_opens_the_default(isolate_agent_runtime_root):
    assert _open_scope() == (DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID)


def test_a_workspace_chosen_before_the_boot_stays_open(isolate_agent_runtime_root):
    realm = RealmStore().create(name="Synced realm")
    chosen = WorkspaceStore().create(name="Chosen", realm_id=realm.id)
    WorkspaceStore().set_active(chosen.id)

    assert _open_scope() == (None, chosen.id)


def test_an_older_realm_named_default_stays_beside_the_default(isolate_agent_runtime_root):
    older = RealmStore().create(name="default")
    WorkspaceStore().create(name="default", realm_id=older.id)
    realm_ids: list[str] = []

    assert _open_scope(realm_ids) == (DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID)
    assert realm_ids == sorted([DEFAULT_REALM_ID, older.id])


def _agents_after_a_start() -> list[str]:
    run_boot_sweeps(lambda _step: None)
    return sorted(persona.id for persona in AgentStore().list_all())


def test_a_folder_without_agents_gets_the_shipped_ones_at_its_first_start():
    """A second account's folder, never given ``init``. MUTATION: drop ``_place_shipped_agents`` and it lists none."""
    assert _agents_after_a_start() == ["base", "neko_supervisor"] == WorkspaceStore().get(DEFAULT_WORKSPACE_ID).agent_ids
    WorkspaceStore().remove_agent(DEFAULT_WORKSPACE_ID, "neko_supervisor")
    held = [AgentStore().get(agent) for agent in ("base", "neko_supervisor")]

    assert _agents_after_a_start() == ["base", "neko_supervisor"]
    assert held == [AgentStore().get(agent) for agent in ("base", "neko_supervisor")]
    assert WorkspaceStore().get(DEFAULT_WORKSPACE_ID).agent_ids == ["base"]  # what a person took off stays off


def test_a_persons_own_neko_profile_keeps_neko_out_at_a_start_too():
    home = get_profile_dir("neko")
    home.mkdir(parents=True)
    (home / "SOUL.md").write_text("the person's own", encoding="utf-8")

    assert _agents_after_a_start() == _agents_after_a_start() == ["base"]
    assert [path.name for path in home.iterdir()] == ["SOUL.md"]


def test_a_folder_that_holds_an_agent_is_left_as_it_is():
    AgentStore().save(AgentPersona("someone", "Someone", "agent"))

    assert _agents_after_a_start() == ["someone"]

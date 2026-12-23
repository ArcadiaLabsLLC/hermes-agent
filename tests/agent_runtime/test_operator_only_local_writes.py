"""Only this computer's operator changes a workspace no account owns (owner ruling 2026-12-18, row
``RT-PKG-ONLY-THIS-COMPUTERS-OPERATOR-CHANGES-A-WORKSPACE-NO-ACCOUNT-OWNS``), and being the operator is a fact
about the caller's connection, never about a parameter (revision 24).

Through the real stores and the one access rule (``workspaces.AccessCheck``): a local workspace, an agent placed
nowhere, and a workspace in a server realm whose backend answers ``pull`` and ``publish`` to its member (stood in
at its one HTTP call). A flow chart is written through ``runtime.flow.apply`` (a local-console verb: Eternia's
desktop names the account it is signed in as); an agent's files are written only under the roots the
context-file save asks for (``agent_tree.context_project_roots(..., write=True)``). A paired device's reader is
the one the dispatcher builds for its connection (``artifact_readers.artifact_reader``).
"""

from __future__ import annotations
from agent_runtime.chat_binding import add_instance

import json
import zlib

import pytest

from agent_runtime import vocabulary
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.flow_charts.flow_graph import ingest_flow_graph
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.rpc_methods.artifact_readers import artifact_reader
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.workspace_access import AccessReader, OPERATOR
from agent_runtime.agent_views import agent_tree
from tests.agent_runtime.peer_calls._bound_computer import caller_context
from tests.agent_runtime.test_agent_files import INSTANCE, _agent, _folder
from tests.agent_runtime.test_flow_chart_and_steering_reads import _chart
from tests.agent_runtime.test_serve_rpc_agent_create import dev_persona  # noqa: F401  (a fixture)

MEMBER, STRANGER = "a" * 64, "b" * 64


@pytest.fixture
def world(tmp_path, monkeypatch, dev_persona):  # noqa: F811
    """``local`` holds the files agent and two charted agents; ``team`` is a server realm's workspace with two."""

    folder = _folder(tmp_path, "app", {"AGENTS.md": "rules\n"})
    local = _agent(tmp_path, {"app": folder})
    store = PersonaInstanceStore()

    def agent(name, workspace_id=None):
        return add_instance(store, persona_id="dev", placement_id=f"dev_agent_{zlib.crc32(name.encode()):08x}",
                                  display_name=name,
                                  workspace_id=workspace_id).id

    team = WorkspaceStore().create(name="Team").id
    realm = RealmStore().create(name="Team", server_id="server")
    realm.workspace_ids = [team]
    RealmStore().save(realm)
    row = WorkspaceStore().get(team)
    row.realm_id = realm.id
    WorkspaceStore().save(row)
    credential = tmp_path / "bound.json"
    credential.write_text(json.dumps(dict(client_scope=MEMBER, realm_id=realm.id, api_base="https://example.invalid",
        api_token="test", git_authorization="test", git_url="https://example.invalid/test",
        expires_at="2099-01-01T00:00:00Z", schema_version=1)), encoding="utf-8")
    monkeypatch.setenv(realm_membership.CREDENTIAL_ENV_VAR, str(credential))

    def backend_answer(method, url, **kw):
        if url.endswith("=pull") or url.endswith("=publish"):
            return 200, {"allowed": True}
        raise RealmSyncError("sync_remote_unreachable", "unexpected", retryable=True)

    monkeypatch.setattr(realm_membership, "_request_json", backend_answer)
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", device_id))
    return {"folder": folder, "local": local, "team": team, "realm": realm.id,
            "local_chart": _chart(agent("lead", local), agent("dev", local)),
            "loose_chart": _chart(agent("loose_lead"), agent("loose_dev")),
            "team_chart": _chart(agent("team_lead", team), agent("team_dev", team))}


def _apply(chart, account=None, context=None):
    """``runtime.flow.apply`` from this computer's console (signed in as *account*, or as none) or *context*."""

    params = {"graph": chart, "expected_revision": None, **({"client_scope": account} if account else {})}
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": "runtime.flow.apply", "params": params},
                                    context=context or caller_context(vocabulary.LOCAL_CONSOLE))


def _phone(account):
    """A paired device's connection, its pairing bound to *account*."""

    return RpcContext(caller=vocabulary.RpcCaller(kind=vocabulary.CALLER_DEVICE, device_id=account,
                                                  device_tier="console", connection_key=account, transport="gateway"),
                      connection_key=account)


def _ingest(chart, reader):
    """The write ``runtime.flow.apply`` makes, as *reader*."""

    return ingest_flow_graph(json.dumps(chart), requested_by="operator", reader=reader, expected_revision=None,
                             store=PersonaInstanceStore())


def _refusal(frame):
    """What a refused write tells its caller: the code, the message and the reason."""

    error = frame["error"]
    return error["code"], error["message"], error["data"]["reason"]


def _write_roots(instance, reader):
    return agent_tree.context_project_roots(instance, reader, write=True)


@pytest.mark.parametrize("account", [MEMBER, STRANGER], ids=["realm member", "no realm"])
def test_an_account_changes_no_local_agents_chart_or_files_and_is_told_so_as_of_a_missing_one(world, account):
    """A paired device signed in as *account*: its reader, the refusal it is answered, and where it may write.

    MUTATION (``AccessCheck.workspace``): drop the no-account-owns arm and every local write here applies.
    MUTATION (``AccessCheck.placed``): let an account write a thing placed nowhere and the loose chart applies.
    MUTATION (``AccessCheck.workspace``): answer that arm ARCHIVED and the refusal is told apart from a missing one."""

    reader = artifact_reader({"client_scope": account}, _phone(account))
    assert (reader.scope, reader.operator) == (account, False)
    missing = _ingest(_chart("personainst_nobody_here", "personainst_nobody_either"), reader)
    assert missing == {"ok": False, "reason": "scope_denied"}
    for chart in (world["local_chart"], world["loose_chart"]):
        assert _ingest(chart, reader) == missing
    assert _write_roots(INSTANCE, reader) == () == _write_roots("personainst_nobody_here", reader)
    # It still reads them (owner ruling of the same day).
    assert agent_tree.context_project_roots(INSTANCE, reader, write=False) == (world["folder"],)
    # And the verb itself is this computer's console's alone: the device never reaches the rule through it.
    assert "error" in _apply(world["local_chart"], context=_phone(account))


@pytest.mark.parametrize("account", [None, MEMBER, STRANGER], ids=["signed out", "realm member", "no realm"])
def test_the_operators_local_write_applies_signed_in_or_not(world, account):
    """This computer's console is the operator whatever account it names (row decision 2026-12-18).

    MUTATION (``AccessCheck.workspace``): route the operator's write through the account arm and it is refused.
    MUTATION (``artifact_reader``): make the operator ``local and scope is None`` again and the signed-in desktop
    is refused its local chart."""

    for chart in (world["local_chart"], world["loose_chart"]):
        assert _apply(chart, account)["result"]["stored"] is True
    desktop = artifact_reader({"client_scope": account} if account else {}, caller_context(vocabulary.LOCAL_CONSOLE))
    assert (desktop.scope, desktop.operator) == (account, True)
    assert _write_roots(INSTANCE, desktop) == (world["folder"],)


def test_a_paired_device_is_never_the_operator_and_no_parameter_makes_one(world):
    """MUTATION (``artifact_reader``): let a missing ``client_scope`` make the operator and the device below reads
    as the operator."""

    for params in ({}, {"client_scope": MEMBER}):
        reader = artifact_reader(params, _phone(MEMBER))
        assert not reader.operator and not reader.unbounded
        assert _ingest(world["local_chart"], reader) == {"ok": False, "reason": "scope_denied"}


def test_a_realm_member_changes_its_realm_workspace_and_a_stranger_does_not(world):
    assert _apply(world["team_chart"], MEMBER)["result"]["stored"] is True
    assert _refusal(_apply(world["team_chart"], STRANGER))[2] == "scope_denied"
    workspace = WorkspaceStore().get(world["local"])
    workspace.realm_id = world["realm"]
    WorkspaceStore().save(workspace)
    realm = RealmStore().get(world["realm"])
    realm.workspace_ids = [world["team"], world["local"]]
    RealmStore().save(realm)
    assert _write_roots(INSTANCE, AccessReader(MEMBER, False)) == (world["folder"],)
    assert _write_roots(INSTANCE, AccessReader(STRANGER, False)) == ()


def test_an_archived_local_workspace_tells_the_operator_it_is_archived(world):
    workspace = WorkspaceStore().get(world["local"])
    workspace.archived = True
    WorkspaceStore().save(workspace)
    assert _refusal(_apply(world["local_chart"]))[2] == "workspace_archived"
    assert _write_roots(INSTANCE, OPERATOR) == ()
    # The signed-in desktop is the operator: told it is archived. An account is answered as of a missing workspace.
    assert _refusal(_apply(world["local_chart"], MEMBER))[2] == "workspace_archived"
    assert _ingest(world["local_chart"], artifact_reader({}, _phone(MEMBER))) == {"ok": False, "reason": "scope_denied"}

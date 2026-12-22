"""In a shared realm read only means read only (owner ruling 2026-12-18, row
RT-PKG-A-REALM-MEMBER-WHO-MAY-ONLY-PULL-STARTS-NO-DISCUSSION-RUN-ON-THE-REALMS-AGENTS).

Through the serve's own door: a realm member who may only pull reads the workspace's discussions but places no
record and starts or commands no run; a member who may publish does; a paired account still runs in a local
instance. Only the realm stores and the backend's membership answer are stood in for; the rule decides.
"""
from types import SimpleNamespace

import pytest

from agent_runtime.discussions import NativeContext
from agent_runtime.serve import RpcContext, handle_request
from agent_runtime.vocabulary import STDIO_OWNER
from tests.agent_runtime.test_discussion_definitions import table_value
from tests.agent_runtime.test_discussion_runtime import engine, wait_until  # noqa: F401 (fixture)

PULLER, PUSHER = "a" * 64, "c" * 64


@pytest.fixture
def realm(engine, monkeypatch):  # noqa: F811
    from agent_runtime import realm_kit, realm_membership
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import NotFound

    service, context = engine
    workspace = SimpleNamespace(id="ws", name="Workspace", created_at=1, realm_id="r", archived=False)
    server = SimpleNamespace(id="r", server_id="server", archived=False, workspace_ids={"ws"},
                             deleted_workspace_ids=set())
    state = SimpleNamespace(publishers={PUSHER}, demoted_in_background=set())

    def get_workspace(self, key):
        if key != "ws":
            raise NotFound(key)
        return workspace

    def provider(realm_row, scope):
        def authorize(_realm, action):
            import threading
            demoted = scope in state.demoted_in_background and threading.current_thread().name.startswith(
                "native-discussion")
            return SimpleNamespace(allowed=action == "pull" or (scope in state.publishers and not demoted),
                                   code=None if action == "pull" else "role_insufficient")
        return SimpleNamespace(authorize=authorize)

    monkeypatch.setattr(WorkspaceStore, "get", get_workspace)
    monkeypatch.setattr(RealmStore, "get", lambda self, key: server)
    monkeypatch.setattr(realm_kit, "read_realm_revocation", lambda key: None)
    monkeypatch.setattr(realm_membership, "load_realm_sync_credential", lambda *, expected_scope: expected_scope)
    monkeypatch.setattr(realm_membership, "select_membership_provider", provider)
    # The rule answers, not the suite's stand-in context.
    for name in ("authorized_workspaces", "workspace_current"):
        monkeypatch.setattr(context, name, getattr(NativeContext, name).__get__(context))
    state.workspace = workspace
    return service, context, state


def _call(service, operation, owner, **values):
    """This computer's console naming *owner* (the operator answers a realm by its account, revision 24)."""
    context = RpcContext(caller=STDIO_OWNER, discussions=lambda: service)
    reply = handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion." + operation,
                            "params": {"workspace_id": "ws", "client_scope": owner, **values}}, context)
    return reply.get("result"), (reply.get("error") or {}).get("data", {}).get("reason")


def _start(service, owner, key):
    saved, refused = _call(service, "table.save", owner, table_id=key, expect_revision=0, idempotency_key=key,
                           spec=table_value(2))
    if refused:
        return None, refused
    run, refused = _call(service, "run.start", owner, table_id=key, expect_revision=saved["record"]["revision"],
                         idempotency_key=key + "-run", topic="Review the design")
    return (run or {}).get("run"), refused


def test_a_pull_only_member_reads_a_realm_workspaces_discussions_and_runs_none(realm):
    service, context, state = realm
    # MUTATION (``definition_rpc.workspace_access``): ask read intent and the pull-only member saves and starts.
    assert _start(service, PULLER, "puller") == (None, "workspace_not_found")
    listed, refused = _call(service, "table.list", PULLER)
    assert refused is None and listed["records"] == []
    run, refused = _start(service, PUSHER, "pusher")
    assert refused is None and run["workspace_id"] == "ws"
    wait_until(lambda: context.calls)


def test_a_member_demoted_to_pull_reads_its_run_and_commands_it_no_more(realm):
    service, _, state = realm
    state.publishers.add(PULLER)
    own, refused = _start(service, PULLER, "own")
    assert refused is None
    state.publishers.discard(PULLER)
    view, refused = _call(service, "run.get", PULLER, run_id=own["run_id"])
    assert refused is None and view["run"]["run_id"] == own["run_id"]
    # MUTATION (``definition_rpc.workspace_access``): ask read intent and the demoted member stops the run.
    stopped = _call(service, "run.stop", PULLER, run_id=own["run_id"], expect_revision=view["run"]["revision"],
                    idempotency_key="stop")
    assert stopped == (None, "workspace_not_found")


def test_a_member_demoted_to_pull_sets_no_agent_working_on_the_next_turn(realm):
    service, context, state = realm
    state.demoted_in_background.add(PUSHER)
    run, refused = _start(service, PUSHER, "demoted")
    assert refused is None
    # MUTATION (``native.NativeTurns`` turn recheck): ask read intent and the demoted member's room takes a turn.
    wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "paused" or context.calls)
    assert not context.calls
    assert any(row["receipt"]["status"] == "cancelled" for row in service.attempts.rows(run["run_id"]))


def test_a_paired_account_still_runs_in_a_local_instance(realm):
    service, context, state = realm
    state.workspace.realm_id = None
    # MUTATION (``definition_rpc.workspace_access``): ask write intent and the account starts nothing locally.
    run, refused = _start(service, PULLER, "local")
    assert refused is None and run["workspace_id"] == "ws"
    wait_until(lambda: context.calls)


@pytest.fixture
def own(realm, monkeypatch):
    """The namespace belongs to PULLER's account: the one its introduced device names."""
    from agent_runtime.devices import own_account

    monkeypatch.setattr(own_account, "_in_an_accounts_namespace", lambda: True)
    monkeypatch.setattr(own_account, "_introduced", lambda: [SimpleNamespace(client_scope=PULLER, device_id="phone")])
    return realm


def test_the_namespaces_own_account_runs_in_a_realm_nobody_here_can_ask_about(own, monkeypatch):
    from agent_runtime import realm_membership
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_membership import remember_publish_rights
    from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller

    def nobody(realm_row, scope):
        raise RealmSyncError("sync_auth_failed", "no credential")

    monkeypatch.setattr(realm_membership, "select_membership_provider", nobody)
    remember_publish_rights(PULLER, {"r": True})  # what this computer's Eternia said
    service, context, _ = own
    assert _start(service, PUSHER, "other") == (None, "workspace_not_found")
    run, refused = _start(service, PULLER, "mine")
    assert refused is None and run["workspace_id"] == "ws"
    # MUTATION (``native_context.run_reader``): answer ``own`` False and the admitted run takes no turn.
    wait_until(lambda: context.calls)
    # A device that states the same account unproven (a typed code) reaches neither the run nor the workspace.
    typed = RpcContext(discussions=lambda: service, connection_key="typed", caller=RpcCaller(
        kind=CALLER_DEVICE, device_id="typed", device_tier="console", device_kind="device", transport="gateway"))
    monkeypatch.setattr("agent_runtime.serve.rpc.serve_rpc.caller_scope.device_identity", lambda _id: ("typed", PULLER))
    for operation, params in (("run.get", {"run_id": run["run_id"]}), ("table.list", {}), ("roster", {"purpose": "room"})):
        reply = handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion." + operation,
                                "params": {"workspace_id": "ws", **params}}, typed)
        assert reply["error"]["data"]["reason"] == "workspace_not_found", operation


def test_the_console_runs_there_with_no_device_ever_paired(own, monkeypatch):
    from agent_runtime import realm_membership
    from agent_runtime.devices import own_account
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_membership import remember_publish_rights

    def nobody(realm_row, scope):
        raise RealmSyncError("sync_auth_failed", "no credential")

    monkeypatch.setattr(realm_membership, "select_membership_provider", nobody)
    remember_publish_rights(PULLER, {"r": True})  # what this computer's Eternia said
    monkeypatch.setattr(own_account, "_introduced", lambda: [])
    service, context, _ = own
    run, refused = _start(service, PULLER, "mine")
    assert refused is None and run["workspace_id"] == "ws"
    wait_until(lambda: context.calls)


def test_the_own_account_the_backend_holds_to_pull_still_runs_nothing(own):
    service, _, _ = own
    # MUTATION (``AccessCheck._own``): answer ALLOWED always and the pull-only member's own computer starts a run.
    assert _start(service, PULLER, "puller") == (None, "workspace_not_found")
    listed, refused = _call(service, "table.list", PULLER)
    assert refused is None and listed["records"] == []


def test_with_nobody_to_ask_eternias_word_decides_the_run_and_silence_starts_none(own, monkeypatch):
    from agent_runtime import realm_membership
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_membership import remember_publish_rights

    def nobody(realm_row, scope):
        raise RealmSyncError("sync_auth_failed", "no credential")

    monkeypatch.setattr(realm_membership, "select_membership_provider", nobody)
    service, context, _ = own
    call = {"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion.table.save", "params": {
        "workspace_id": "ws", "client_scope": PULLER, "table_id": "t", "expect_revision": 0, "idempotency_key": "t",
        "spec": table_value(2)}}
    error = handle_request(call, RpcContext(caller=STDIO_OWNER, discussions=lambda: service))["error"]
    assert error["data"]["reason"] == "membership_unavailable"  # Eternia words it (``discussionRefusalMessage``)
    remember_publish_rights(PULLER, {"r": False})
    assert _start(service, PULLER, "mine") == (None, "workspace_not_found")  # as a pull-only member is told
    remember_publish_rights(PULLER, {"r": True})
    run, refused = _start(service, PULLER, "mine")
    assert refused is None
    wait_until(lambda: context.calls)

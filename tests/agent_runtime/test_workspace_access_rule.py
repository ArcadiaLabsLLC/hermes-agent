"""THE workspace access rule (``agent_runtime/workspace_access/access.py``), owner ruling 2026-12-18.

Only the realm stores and the backend's membership answer are stood in for; every decision is the rule's.
"""
from types import SimpleNamespace

import pytest

from agent_runtime.workspace_access import (
    Access,
    AccessCheck,
    AccessReader,
    Intent,
    OPERATOR,
    WorkspaceAccessUnknown,
    account_workspaces,
)

MEMBER, STRANGER, PUSHER = "a" * 64, "b" * 64, "c" * 64


@pytest.fixture
def world(monkeypatch):
    from agent_runtime import realm_kit, realm_membership
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import NotFound

    def ws(key, realm=None, archived=False):
        return SimpleNamespace(id=key, name=key, created_at=1, realm_id=realm, archived=archived)

    workspaces = {w.id: w for w in (ws("local"), ws("local_old", archived=True), ws("shared", "r"),
                                    ws("shared_old", "r", archived=True), ws("removed", "r"), ws("home", "lr"),
                                    ws("shelved", "gone"))}
    server = SimpleNamespace(id="r", server_id="server", archived=False, workspace_ids=set(workspaces),
                             deleted_workspace_ids={"removed"})
    local_realm = SimpleNamespace(id="lr", server_id=None, archived=False, workspace_ids={"home"},
                                  deleted_workspace_ids=set())
    archived_realm = SimpleNamespace(id="gone", server_id="server", archived=True, workspace_ids={"shelved"},
                                     deleted_workspace_ids=set())
    realm_rows = {r.id: r for r in (server, local_realm, archived_realm)}

    def get_workspace(self, key):
        if key not in workspaces:
            raise NotFound(key)
        return workspaces[key]

    def get_realm(self, key):
        if key not in realm_rows:
            raise NotFound(key)
        return realm_rows[key]

    monkeypatch.setattr(WorkspaceStore, "get", get_workspace)
    monkeypatch.setattr(WorkspaceStore, "list_all", lambda self, *, include_archived=False: list(workspaces.values()))
    monkeypatch.setattr(WorkspaceStore, "scan_all", lambda self: (list(workspaces.values()), []))
    monkeypatch.setattr(RealmStore, "get", get_realm)
    monkeypatch.setattr(RealmStore, "list_all", lambda self, *, include_archived=False: list(realm_rows.values()))
    monkeypatch.setattr(RealmStore, "scan_all", lambda self: (list(realm_rows.values()), []))
    state = SimpleNamespace(revoked=set(), asked=[], backend="up")

    def credential(*, expected_scope):
        if expected_scope not in (MEMBER, PUSHER):
            raise RealmSyncError("sync_auth_failed", "No credential bound to this account.",
                                 safe_details={"bound_to": "another_account"})  # as RealmSyncCredential.load does
        return expected_scope

    def provider(realm, scope):
        def authorize(realm, action):
            state.asked.append((realm.id, action))
            if state.backend == "down":
                return SimpleNamespace(allowed=False, code="sync_remote_unreachable")
            allowed = action == "pull" or scope == PUSHER
            return SimpleNamespace(allowed=allowed, code=None if allowed else "role_insufficient")
        return SimpleNamespace(authorize=authorize)

    monkeypatch.setattr(realm_kit, "read_realm_revocation", lambda key: {"reason": "x"} if key in state.revoked else None)
    monkeypatch.setattr(realm_membership, "load_realm_sync_credential", credential)
    monkeypatch.setattr(realm_membership, "select_membership_provider", provider)
    return state


def _answers(reader, *, write=False, intent=None):
    check = AccessCheck(reader, intent=intent or (Intent.WRITE if write else Intent.READ))
    return {key: check.workspace(key) for key in ("local", "local_old", "shared", "shared_old", "removed", "home",
                                                  "shelved", "nowhere")}


A, D, U, R, M = Access.ALLOWED, Access.DENIED, Access.UNKNOWN, Access.ARCHIVED, Access.MISSING


def test_who_may_read_each_kind_of_workspace(world):
    member, stranger = AccessReader(MEMBER, False), AccessReader(STRANGER, False)
    assert _answers(OPERATOR) == dict(local=A, local_old=A, shared=A, shared_old=A, removed=A, home=A, shelved=A,
                                      nowhere=M)
    assert _answers(member) == dict(local=A, local_old=A, shared=A, shared_old=A, removed=D, home=A, shelved=D,
                                    nowhere=M)
    # A paired account reads every local workspace; a realm workspace only as the realm's member.
    assert _answers(stranger) == dict(local=A, local_old=A, shared=D, shared_old=D, removed=D, home=A, shelved=D,
                                      nowhere=M)
    assert set(_answers(AccessReader(None, False)).values()) == {D, M}


def test_a_write_needs_publish_and_an_archived_workspace_refuses_it_to_whoever_may_read_it(world):
    member, stranger = AccessReader(MEMBER, False), AccessReader(STRANGER, False)
    # MUTATION: deny the operator a local workspace and the first line reddens.
    assert _answers(OPERATOR, write=True) == dict(local=A, local_old=R, shared=A, shared_old=R, removed=A, home=A,
                                                  shelved=A, nowhere=M)
    # The member pulls but may not publish; the archived row is ARCHIVED (read was allowed), never "denied".
    # A workspace no account owns (``local``, ``local_old``, ``home`` in a realm with no server) is the operator's
    # to change: an account's write is DENIED, as a missing one is (row
    # RT-PKG-ONLY-THIS-COMPUTERS-OPERATOR-CHANGES-A-WORKSPACE-NO-ACCOUNT-OWNS).
    assert _answers(member, write=True) == dict(local=D, local_old=D, shared=D, shared_old=R, removed=D, home=D,
                                                shelved=D, nowhere=M)
    assert _answers(stranger, write=True) == dict(local=D, local_old=D, shared=D, shared_old=D, removed=D, home=D,
                                                  shelved=D, nowhere=M)


def test_the_operator_naming_an_account_answers_by_it_and_changes_what_no_account_owns(world):
    """The operator is a connection fact (revision 24): this computer's console signed in as an account reads and
    publishes by that account's membership, and still changes the workspaces no account owns."""

    desktop = AccessReader(MEMBER, True)
    assert _answers(desktop) == _answers(AccessReader(MEMBER, False))
    # MUTATION: leave ``not self.reader.operator`` out of the no-account-owns arm and local/home read DENIED here.
    assert _answers(desktop, write=True) == dict(local=A, local_old=R, shared=D, shared_old=R, removed=D, home=A,
                                                 shelved=D, nowhere=M)
    assert _answers(AccessReader(STRANGER, True)) == _answers(AccessReader(STRANGER, False))
    assert [AccessCheck(desktop, intent=Intent.WRITE).placed(key) for key in (None, "nowhere")] == [A, A]
    assert AccessCheck(desktop).realm("r") is A and AccessCheck(AccessReader(STRANGER, True)).realm("r") is D


def test_running_needs_publish_in_a_server_realm_and_reading_in_a_local_instance(world):
    """Owner ruling 2026-12-18 (RT-PKG-A-REALM-MEMBER-WHO-MAY-ONLY-PULL-STARTS-NO-DISCUSSION-RUN-ON-THE-REALMS-AGENTS):
    placing a discussion or starting or commanding a run (Intent.RUN) needs the realm's ``publish`` where the realm
    has a server; where no account owns the workspace every reader runs; an archived workspace refuses it."""

    member, pusher, stranger = (AccessReader(key, False) for key in (MEMBER, PUSHER, STRANGER))
    run = Intent.RUN
    # MUTATION: set ``self.write`` only for Intent.WRITE and the pull-only member's ``shared`` reads A here.
    assert _answers(member, intent=run) == dict(local=A, local_old=R, shared=D, shared_old=R, removed=D, home=A,
                                                shelved=D, nowhere=M)
    assert ("r", "publish") in world.asked
    assert _answers(pusher, intent=run) == dict(local=A, local_old=R, shared=A, shared_old=R, removed=D, home=A,
                                                shelved=D, nowhere=M)
    # MUTATION: ask ``self.write`` in the no-account-owns arm and every account's ``local``/``home`` read D here.
    assert _answers(stranger, intent=run) == dict(local=A, local_old=R, shared=D, shared_old=D, removed=D, home=A,
                                                  shelved=D, nowhere=M)
    assert _answers(OPERATOR, intent=run) == _answers(OPERATOR, write=True)
    assert _answers(AccessReader(MEMBER, True), intent=run) == _answers(member, intent=run)
    assert [AccessCheck(member, intent=run).placed(key) for key in (None, "nowhere")] == [A, A]
    assert set(account_workspaces(member, intent=run)) == {"local", "local_old", "shared_old", "home"}


def test_a_thing_placed_nowhere_is_read_by_every_account_and_changed_by_the_operator(world):
    member = AccessReader(MEMBER, False)
    assert [AccessCheck(member).placed(key) for key in (None, "nowhere", "local")] == [A, A, A]
    # MUTATION: answer ALLOWED to an account's write in ``placed`` and these read allowed.
    assert [AccessCheck(member, intent=Intent.WRITE).placed(key) for key in (None, "nowhere", "local")] == [D, D, D]
    assert [AccessCheck(OPERATOR, intent=Intent.WRITE).placed(key) for key in (None, "nowhere", "local_old")] == [A, A, R]


def test_revocation_and_an_unreachable_backend(world):
    member = AccessReader(MEMBER, False)
    world.revoked.add("r")
    assert AccessCheck(member).workspace("shared") is D
    world.revoked.clear()
    world.backend = "down"
    # MUTATION: _membership answering DENIED for an unreachable backend reddens this line.
    assert AccessCheck(member).workspace("shared") is U
    assert AccessCheck(member).realm("r") is U
    assert AccessCheck(member).workspace("local") is A


def test_one_operation_asks_each_realm_once_and_lists_say_when_they_are_incomplete(world):
    member = AccessReader(MEMBER, False)
    check = AccessCheck(member)
    readable = check.readable()
    assert readable.ids == {"local", "local_old", "shared", "shared_old", "home"} and not readable.unknown
    assert world.asked == [("r", "pull")]
    assert AccessCheck(OPERATOR).readable().ids is None
    world.backend = "down"
    short = AccessCheck(member).readable()
    assert short.unknown and "shared" not in short.ids and "local" in short.ids


def test_realms_follow_the_same_membership(world):
    member, stranger = AccessReader(MEMBER, False), AccessReader(STRANGER, False)
    assert [AccessCheck(member).realm(key) for key in ("r", "lr", "gone", "nope")] == [A, A, D, M]
    assert [AccessCheck(stranger).realm(key) for key in ("r", "lr", "gone", "nope")] == [D, A, D, M]
    assert AccessCheck(OPERATOR).realm("gone") is A


def test_the_listing_form_keeps_archived_rows_and_never_hides_an_unknown(world):
    member, stranger = AccessReader(MEMBER, False), AccessReader(STRANGER, False)
    visible = account_workspaces(member)
    assert set(visible) == {"local", "local_old", "shared", "shared_old", "home"}
    assert visible["shared"].server_id == "server" and visible["shared"].current(write=False)
    assert set(account_workspaces(stranger)) == {"local", "local_old", "home"}
    assert set(account_workspaces(member, workspace_id="shared_old", intent=Intent.WRITE)) == {"shared_old"}
    assert account_workspaces(stranger, workspace_id="shared") == {}
    assert account_workspaces(member, workspace_id="nowhere") == {}
    assert len(account_workspaces(OPERATOR)) == 7
    # No account and no operator's connection reads nothing (no missing scope makes a caller the operator).
    assert account_workspaces(AccessReader(None, False)) == {}
    world.backend = "down"
    # MUTATION: drop account_workspaces' raise and the discussions list silently loses "shared" here.
    with pytest.raises(WorkspaceAccessUnknown):
        account_workspaces(member)

"""The two scope pointers never straddle realms: the newest explicit gesture wins both (owner 2026-09-01).

The stamps are in 2099 because a write with no basis is stamped ``now()``: against past stamps a mutant that
drops the basis would pass for the wrong reason.
"""

from __future__ import annotations

import pytest

from agent_runtime.store import EventLog
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.workspace_admin import activate_realm, activate_workspace
from agent_runtime.store import RealmStore, WorkspaceStore
from tests.agent_runtime.event_rows import newest_events


def _stamp(second: int) -> str:
    return f"2099-01-01T00:00:{second:02d}+00:00"


#: T0 < T1 < T1_5 < T2 < T3, all strictly after any wall clock this suite runs
#: on. Every write in this file presents one: an unstamped write is stamped
#: ``now()`` by the store, which against these would read as ANCIENT and be
#: refused — a trap worth naming rather than discovering.
T0, T1, T1_5, T2, T3 = (_stamp(second) for second in (0, 10, 15, 20, 30))


@pytest.fixture()
def scope(isolate_agent_runtime_root):
    """Two realms; realm A holds TWO workspaces.

    The second one in A is what makes order A observable: a workspace selection
    inside the realm the pointer already holds does not move the realm pointer,
    so the realm pointer keeps an OLDER basis than the workspace pointer — which
    is the only arrangement in which a late realm switch can win the realm CAS
    and then lose the reconcile.
    """

    realms = RealmStore()
    workspaces = WorkspaceStore()
    realm_a = realms.create(name="Realm A")
    realm_b = realms.create(name="Realm B")
    return {
        "realm_a": realm_a,
        "realm_b": realm_b,
        "ws_a1": workspaces.create(name="WS A1", realm_id=realm_a.id),
        "ws_a2": workspaces.create(name="WS A2", realm_id=realm_a.id),
        "ws_b": workspaces.create(name="WS B", realm_id=realm_b.id),
    }


def _pointers() -> tuple[str | None, str | None]:
    return WorkspaceStore().active_id(), RealmStore().active_id()


# ── the two race orders ──────────────────────────────────────────────────────


def test_order_a_a_late_realm_switch_loses_the_scope_to_a_newer_workspace_selection(scope):
    """The filed hole, driven end to end.

    The realm pointer is parked at T0, an explicit workspace selection inside
    that same realm lands at T2, and the realm switch to B arrives late carrying
    T1. It wins the realm CAS (T1 > T0) and then loses the reconcile (T1 < T2) —
    the exact interleaving that used to straddle.
    """

    RealmStore().set_active(scope["realm_a"].id, issued_at=T0)
    assert activate_workspace(scope["ws_a2"].id, issued_at=T2)["applied"] is True

    row = activate_realm(scope["realm_b"].id, issued_at=T1)

    # Both pointers in the NEWER gesture's realm, and the loser says so.
    assert _pointers() == (scope["ws_a2"].id, scope["realm_a"].id)
    assert row["applied"] is False
    assert row["reason"] == "superseded"
    assert row["superseded"] is True
    assert row["id"] == scope["realm_a"].id
    assert row["requested_realm_id"] == scope["realm_b"].id


def test_order_b_a_workspace_selection_after_a_realm_switch_pulls_the_realm_with_it(scope):
    """The other order: the realm switch applies in full first — reconcile and
    all — and the newer workspace selection lands after it, pointing into
    another realm. Nothing would reconcile again, so the workspace door carries
    the follow arm."""

    assert activate_realm(scope["realm_b"].id, issued_at=T1)["applied"] is True
    assert _pointers() == (scope["ws_b"].id, scope["realm_b"].id)

    row = activate_workspace(scope["ws_a1"].id, issued_at=T2)

    assert row["applied"] is True
    assert _pointers() == (scope["ws_a1"].id, scope["realm_a"].id)


# ── the basis each healing write carries ─────────────────────────────────────


def test_the_healed_realm_pointer_carries_the_winning_gestures_basis(scope):
    """Not just "the pointer moved" — it moved under the WINNING gesture's
    stamp. An intent issued between the loser (T1) and the winner (T2) must
    still lose, because the workspace gesture at T2 owns the whole scope. A heal
    that re-parked under the realm intent's own basis, or under none, would let
    T1_5 back in and straddle the pointers a second time."""

    RealmStore().set_active(scope["realm_a"].id, issued_at=T0)
    activate_workspace(scope["ws_a2"].id, issued_at=T2)
    activate_realm(scope["realm_b"].id, issued_at=T1)

    later_but_still_older = activate_realm(scope["realm_b"].id, issued_at=T1_5)

    assert later_but_still_older["applied"] is False
    assert later_but_still_older["reason"] == "superseded"
    assert _pointers() == (scope["ws_a2"].id, scope["realm_a"].id)


def test_the_followed_realm_pointer_carries_the_selecting_gestures_basis(scope):
    """The follow arm's twin claim, for the same reason and with the same
    probe."""

    activate_realm(scope["realm_b"].id, issued_at=T1)
    activate_workspace(scope["ws_a1"].id, issued_at=T2)

    assert activate_realm(scope["realm_b"].id, issued_at=T1_5)["applied"] is False
    assert _pointers() == (scope["ws_a1"].id, scope["realm_a"].id)


# ── the arms that must NOT fire ──────────────────────────────────────────────


def test_a_cleared_workspace_selection_does_not_move_the_realm_pointer(scope):
    """``workspace use --clear`` has no realm to follow — there is no workspace
    to read one off. A follow arm that fired here would have to invent a realm.
    """

    activate_realm(scope["realm_b"].id, issued_at=T1)

    row = activate_workspace(None, issued_at=T2)

    assert row == {"id": None, "name": None, "applied": True}
    assert _pointers() == (None, scope["realm_b"].id)


def test_an_ordinary_switch_inside_one_realm_leaves_the_realm_pointer_alone(scope):
    """The non-race path, and the reason the follow arm reads the pointer before
    writing: without that check every ordinary workspace switch would emit a
    second ``realm.activated`` for a pointer that never changed."""

    activate_realm(scope["realm_a"].id, issued_at=T0)
    log = EventLog()
    before = len(newest_events(200))

    assert activate_workspace(scope["ws_a2"].id, issued_at=T2)["applied"] is True

    emitted = [event.type for event in newest_events(200)][before:]
    assert "realm.activated" not in emitted
    assert _pointers() == (scope["ws_a2"].id, scope["realm_a"].id)


def test_a_declined_workspace_selection_moves_neither_pointer(scope):
    """A gesture that lost the workspace pointer must not move the realm one:
    the follow arm is on the APPLIED path only."""

    activate_workspace(scope["ws_b"].id, issued_at=T2)
    before = _pointers()

    row = activate_workspace(scope["ws_a1"].id, issued_at=T1)

    assert row["applied"] is False
    assert row["reason"] == "superseded"
    assert _pointers() == before


def test_a_realm_switch_that_loses_its_own_pointer_never_reaches_the_heal(scope):
    """The first arm still short-circuits: a realm intent older than the one
    that owns the realm pointer is refused before any reconcile runs, so the
    heal cannot fire on a switch that never happened."""

    activate_realm(scope["realm_b"].id, issued_at=T2)
    before = _pointers()

    row = activate_realm(scope["realm_a"].id, issued_at=T1)

    assert row["applied"] is False
    assert row["reason"] == "superseded"
    assert row["id"] == scope["realm_b"].id
    assert _pointers() == before


# ── the reconcile's own arms, unchanged by the ruling ────────────────────────


def test_a_realm_switch_whose_workspace_already_belongs_still_answers_applied(scope):
    """The kept arm, read from the CALLER: the most ordinary realm switch there
    is — one whose active workspace already belongs to the realm being asked for
    — still answers ``applied: true`` and moves nothing.
    """

    activate_workspace(scope["ws_a1"].id, issued_at=T0)
    RealmStore().set_active(scope["realm_b"].id, issued_at=T1)

    row = activate_realm(scope["realm_a"].id, issued_at=T2)

    assert row["applied"] is True
    assert row["id"] == scope["realm_a"].id
    assert _pointers() == (scope["ws_a1"].id, scope["realm_a"].id)


def test_a_realm_switch_into_an_empty_realm_clears_rather_than_heals(scope):
    """The heal's cleared-pointer arm: a reconcile that CLEARED the workspace
    pointer applied, so there is no winning workspace and no straddle — the
    realm switch keeps its ``applied: true`` answer."""

    empty = RealmStore().create(name="Realm Empty")
    activate_workspace(scope["ws_a1"].id, issued_at=T0)

    row = activate_realm(empty.id, issued_at=T1)

    assert row["applied"] is True
    assert _pointers() == (None, empty.id)


def _use(kind: str, item_id: str, issued_at: str | None = None) -> dict:
    """The registered ``runtime.<kind>.use``, as Eternia calls it."""

    params = {f"{kind}_id": item_id, **({"issued_at": issued_at} if issued_at else {})}
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": f"runtime.{kind}.use", "params": params})


def test_a_selection_older_than_the_realms_keeps_both_pointers(scope):
    """Killing mutation: ``activate_together`` reads the first pointer's answer alone -> workspace B under realm A."""

    _use("workspace", scope["ws_a1"].id, T1)
    _use("realm", scope["realm_b"].id, T1_5)
    _use("realm", scope["realm_a"].id, T3)
    before = _pointers()

    row = _use("workspace", scope["ws_b"].id, T2)["result"]

    assert (row["applied"], row["reason"], row["requested_workspace_id"]) == (False, "superseded", scope["ws_b"].id)
    assert _pointers() == before


def test_every_event_of_a_selection_is_told_with_both_pointers_settled(scope, monkeypatch):
    """Killing mutation: emit inside the write loop -> the first event is told with workspace B under realm A."""

    from agent_runtime.store import base

    _use("workspace", scope["ws_a1"].id)
    seen, emit = [], base.emit_store_event
    monkeypatch.setattr(base, "emit_store_event",
                        lambda log, kind, *a, **k: (seen.append((kind, _pointers())), emit(log, kind, *a, **k)))

    _use("workspace", scope["ws_b"].id)
    _use("realm", scope["realm_a"].id)

    b = (scope["ws_b"].id, scope["realm_b"].id)
    assert seen[:2] == [("workspace.activated", b), ("realm.activated", b)]
    assert [kind for kind, _ in seen[2:]] == ["realm.activated", "workspace.activated"]
    assert seen[2][1] == seen[3][1] and seen[3][1][1] == scope["realm_a"].id


def test_a_workspace_whose_realm_has_no_record_still_opens_and_can_be_moved(scope):
    """A re-key stopped between its steps leaves one. Killing mutations: let ``NotFound`` through -> it cannot be
    opened; leave the realm pointer -> it opens under realm A."""

    from agent_runtime.store.locations import realm_path

    _use("workspace", scope["ws_a1"].id)
    realm_path(scope["realm_b"].id).unlink()

    row = _use("workspace", scope["ws_b"].id)["result"]

    assert (row["applied"], row["missing_realm_id"]) == (True, scope["realm_b"].id)
    assert _pointers() == (scope["ws_b"].id, None)
    moved = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.workspace.move_realm", "params": {
        "workspace_id": scope["ws_b"].id, "realm_id": scope["realm_a"].id}})
    assert "error" not in moved, moved
    assert "missing_realm_id" not in _use("workspace", scope["ws_b"].id)["result"]
    assert _pointers() == (scope["ws_b"].id, scope["realm_a"].id)


def test_a_realm_opens_on_its_default_then_its_first_ordered_workspace(scope):
    """Killing mutation: drop the default from ``_workspace_under``'s order -> the second switch opens A2."""

    realm = RealmStore().get(scope["realm_a"].id)
    for changes, opened in (({"workspace_ids": [scope["ws_a2"].id, scope["ws_a1"].id]}, scope["ws_a2"].id),
                            ({"default_workspace_id": scope["ws_a1"].id}, scope["ws_a1"].id)):
        for name, value in changes.items():
            setattr(realm, name, value)
        realm = RealmStore().save(realm)
        _use("realm", scope["realm_b"].id)
        _use("realm", realm.id)
        assert _pointers() == (opened, realm.id)

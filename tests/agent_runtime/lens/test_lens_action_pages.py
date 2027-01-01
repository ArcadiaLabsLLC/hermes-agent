"""The actions RPC owns proposal selection, continuation and answer deadlines."""

import pytest

from agent_runtime.lens import store_actions
from agent_runtime.lens.store import LensStore
from agent_runtime.lens.store_schema import kept_open
from test_lens_workspace_scope import _monitor, _rpc


def _record(result, created_ms, *, monitor="here", episode="a" * 64):
    return store_actions.record_action(
        LensStore(), episode_id=episode, monitor_id=monitor, turn_id="turn", tool="write_file",
        arguments={}, verdict=None, decided_by="owner", result=result, why=None,
        undoable=False, created_ms=created_ms,
    )["action_id"]


@pytest.mark.parametrize("scope", [{}, {"workspace_id": "ws_a"}, {"episode_id": "a" * 64}])
def test_pending_behind_a_full_page_of_completed_actions(monkeypatch, scope):
    now = 2 * store_actions.PROPOSAL_TTL_MS
    monkeypatch.setattr(store_actions, "wall_ms", lambda: now)
    _monitor("here", "ws_a")
    proposal = _record("proposed", now - 300)
    with kept_open():
        for age in range(256):
            _record("ran", now - age)
    params = {**scope, "limit": 256}
    ordinary = _rpc("runtime.lens.actions", params)
    assert len(ordinary["actions"]) == 256
    assert all(row["result"] == "ran" for row in ordinary["actions"])
    page = _rpc("runtime.lens.actions", {**params, "filter": "pending_proposals"})
    assert [(row["action_id"], row["answerable"]) for row in page["actions"]] == [(proposal, True)]
    assert page["next_cursor"] is None


def test_history_continues_through_ties_and_uses_one_server_deadline(monkeypatch):
    now = store_actions.PROPOSAL_TTL_MS * 2
    monkeypatch.setattr(store_actions, "wall_ms", lambda: now)
    _monitor("here", "ws_a")
    _monitor("there", "ws_b")
    deadline = now - store_actions.PROPOSAL_TTL_MS
    expired = _record("proposed", deadline)
    approved = _record("approved", deadline + 1)
    open_id = _record("proposed", deadline + 1)
    denied = _record("denied", deadline + 1)
    _record("approved", now, monitor="there")
    _record("ran", now)
    request = {"filter": "proposal_history", "workspace_id": "ws_a", "limit": 2}
    first = _rpc("runtime.lens.actions", request)
    assert [(r["action_id"], r["answerable"]) for r in first["actions"]] == [(denied, False), (open_id, True)]
    newest = _record("proposed", now)  # a new head must not shift the continuation
    second = _rpc("runtime.lens.actions", {**request, "cursor": first["next_cursor"]})
    assert [(r["action_id"], r["answerable"]) for r in second["actions"]] == [(approved, False), (expired, False)]
    assert second["next_cursor"] is None
    pending = _rpc("runtime.lens.actions", {**request, "filter": "pending_proposals"})
    assert [r["action_id"] for r in pending["actions"]] == [newest, open_id]
    assert pending["next_cursor"] is None


@pytest.mark.parametrize("scope", [{}, {"workspace_id": "ws_a"}, {"episode_id": "a" * 64}])
def test_pending_cursor_survives_its_proposal_being_answered(monkeypatch, scope):
    now = store_actions.PROPOSAL_TTL_MS
    monkeypatch.setattr(store_actions, "wall_ms", lambda: now)
    _monitor("here", "ws_a")
    _monitor("there", "ws_b")
    other = _record("proposed", now, monitor="there", episode="b" * 64)
    older = _record("proposed", now)
    anchor = _record("proposed", now)
    params = {**scope, "filter": "pending_proposals", "limit": 1}
    first = _rpc("runtime.lens.actions", params)
    assert [r["action_id"] for r in first["actions"]] == [anchor]
    _rpc("runtime.lens.proposal.answer", {"action_id": anchor, "decision": "deny"})
    _record("proposed", now)
    second = _rpc("runtime.lens.actions", {**params, "cursor": first["next_cursor"]})
    assert [r["action_id"] for r in second["actions"]] == [older]
    if scope:
        assert second["next_cursor"] is None
    else:
        third = _rpc("runtime.lens.actions", {**params, "cursor": second["next_cursor"]})
        assert [r["action_id"] for r in third["actions"]] == [other]
        assert third["next_cursor"] is None

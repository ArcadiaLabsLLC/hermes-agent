"""Lens account isolation through the served door, including effects beyond the reply."""

from datetime import UTC, datetime

import pytest

from test_lens_workspace_scope import T0, _episode, _manifest

from agent_runtime.lens import store_actions
from agent_runtime.lens.artifacts import write_reply_report
from agent_runtime.lens.budget import record_spend
from agent_runtime.lens.store import LensStore
from agent_runtime.lens.store_values import to_ms
from agent_runtime.lens.undo import BeforeImage, keep_image


A, B = "a" * 64, "b" * 64
TEAM = "ws_team"


def _request(account, verb, **params):
    from agent_runtime.serve_methods import serve_rpc

    if account is not None:
        params["client_scope"] = account
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.lens." + verb, "params": params})


def _ok(account, verb, **params):
    frame = _request(account, verb, **params)
    assert "result" in frame, frame
    return frame["result"]


def _refused(account, verb, reason, **params):
    frame = _request(account, verb, **params)
    assert "error" in frame, frame
    assert frame["error"]["data"]["reason"] == reason, frame


def _seed(account, monitor_id, tokens=1):
    _ok(account, "create", manifest=_manifest(monitor_id), workspace_id=TEAM)
    _ok(account, "seal", monitor_id=monitor_id)
    _ok(account, "enable", monitor_id=monitor_id)
    episode = _episode(monitor_id)
    store = LensStore()
    store.record(monitor_id, "latency", observed_at=T0, received_at=T0, value=float(tokens), reason="ok")
    # Distinct timestamps put the private receipt ahead of the visible one.
    started = to_ms(datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)) + tokens
    assert store.save_receipt({"episode_id": episode.id, "monitor_id": monitor_id, "turn_id": "turn_" + monitor_id,
                               "session_id": "session_" + monitor_id, "started_ms": started, "outcome": "forged",
                               "tool_admission": "read_only"})
    record_spend(store, episode_id=episode.id, monitor_id=monitor_id, started_ms=started, summary={"tokens_used": tokens})
    return episode


def _action(episode, *, image=None):
    return store_actions.record_action(
        LensStore(), episode_id=episode.id, monitor_id=episode.monitor_id, turn_id="turn_" + episode.monitor_id,
        tool="write_file", arguments={"path": "private_" + episode.monitor_id}, verdict=None, decided_by="owner",
        result="proposed" if image is None else "ran", why=None, undoable=image is not None,
        undo_handle=None if image is None else image.handle(), created_ms=store_actions.wall_ms())["action_id"]


def test_account_filter_precedes_counts_limits_and_cursor_lookup():
    own = _seed(B, "beta", 2)
    other = _seed(A, "alpha", 7)
    mine, foreign = _action(own), _action(other)
    for filters in ({}, {"workspace_id": TEAM}):
        receipts = _ok(B, "receipts", limit=1, **filters)["receipts"]
        assert [row["episode_id"] for row in receipts] == [own.id]
        assert [row["id"] for row in _ok(B, "episodes", **filters)["episodes"]] == [own.id]
        fold = _ok(B, "fold", **filters)
        assert fold["monitors_enabled"] == 1
        assert [row["id"] for row in fold["open_episodes"]] == [own.id]
        assert [row["value"] for row in fold["latest"]] == [2.0]
        assert fold["last_receipt"]["episode_id"] == own.id
        page = _ok(B, "actions", limit=1, filter="pending_proposals", **filters)
        assert [row["action_id"] for row in page["actions"]] == [mine]
        assert page["next_cursor"] is None
        assert _ok(B, "actions", cursor=foreign, **filters)["actions"] == []
    assert _ok(B, "actions", episode_id=other.id)["actions"] == []
    assert _ok(None, "actions", cursor=foreign)["actions"][0]["action_id"] == mine


def test_budget_is_private_and_only_the_operator_can_change_shared_limits():
    _seed(B, "beta", 2)
    _seed(A, "alpha", 7)
    assert _ok(B, "budget.get")["lens"]["today"] == {"tokens": 2, "turns": 1}
    assert _ok(None, "budget.get")["lens"]["today"] == {"tokens": 9, "turns": 2}
    _refused(B, "budget.get", "monitor_not_found", monitor_id="alpha")
    _refused(B, "budget.set", "monitor_not_found", scope="monitor", monitor_id="alpha", limits={"episode_calls": 5})
    _refused(B, "budget.set", "lens_operator_required", scope="workspace", workspace_id=TEAM, limits={"episode_calls": 5})
    _refused(B, "budget.set", "lens_operator_required", scope="lens", limits={"daily_turns": 1})
    with LensStore().connection() as conn:
        assert not conn.execute("SELECT * FROM budget_limits").fetchall()
    _ok(A, "budget.set", scope="monitor", monitor_id="alpha", limits={"episode_calls": 5})
    stored = _ok(A, "budget.get", monitor_id="alpha")["monitor"]
    assert stored["limits"]["episode_calls"] == {"value": 5, "source": "monitor"}
    assert stored["today"] == {"tokens": 7}


def test_guessed_episode_and_monitor_ids_disclose_no_receipt_artifact_or_series():
    episode = _seed(A, "alpha", 7)
    assert write_reply_report(episode.id, "private")
    with LensStore().connection() as conn:
        conn.execute("INSERT INTO receipt_rollups VALUES (?, ?, ?, ?)", ("alpha", 0, "forged", 42))
    series = dict(monitor_id="alpha", feed_id="latency", start_ms=to_ms(T0), end_ms=to_ms(T0) + 1000)
    _refused(B, "latest", "monitor_not_found", monitor_id="alpha")
    _refused(B, "range", "monitor_not_found", **series)
    _refused(B, "receipt", "receipt_not_found", episode_id=episode.id)
    _refused(B, "artifact", "artifact_not_found", episode_id=episode.id, name="report.md")
    page = _ok(B, "receipts", monitor_id="alpha")
    assert page["rollups"] == page["receipts"] == []
    assert _ok(A, "receipts", monitor_id="alpha")["rollups"][0]["count"] == 42
    assert _ok(A, "range", **series)["observations"][0]["value"] == 7.0
    assert _ok(A, "latest", monitor_id="alpha")["latest"][0]["value"] == 7.0
    for account in (A, None):
        assert _ok(account, "receipt", episode_id=episode.id)["session_id"] == "session_alpha"
        assert _ok(account, "artifact", episode_id=episode.id, name="report.md")["content"] == "private"


def test_decision_single_and_bulk_orphan_closure_cannot_change_another_accounts_episode():
    episode = _seed(A, "alpha")
    _ok(A, "pause", monitor_id="alpha")
    _refused(B, "episode.decide", "episode_not_found", episode_id=episode.id, decision="dismiss")
    _refused(B, "episode.close", "episode_not_found", episode_id=episode.id, workspace_id=TEAM)
    assert _ok(B, "episodes.close_orphans", workspace_id=TEAM)["closed"] == []
    assert _ok(B, "episodes.close_orphans")["closed"] == []
    assert LensStore().episode_by_id(episode.id) == episode
    assert _ok(A, "episode.close", episode_id=episode.id)["closed"][0]["id"] == episode.id


def test_detached_data_stays_operator_only_even_if_an_account_tries_to_reuse_the_id():
    detached = _episode("detached")
    assert write_reply_report(detached.id, "operator only")
    _refused(B, "create", "monitor_not_found", manifest=_manifest("detached"), workspace_id=TEAM)
    assert _ok(B, "episodes")["episodes"] == []
    _refused(B, "artifact", "artifact_not_found", episode_id=detached.id, name="report.md")
    assert _ok(None, "artifact", episode_id=detached.id, name="report.md")["content"] == "operator only"


@pytest.mark.parametrize("decision", ["approve", "deny"])
def test_proposal_answer_checks_owner_before_the_write_or_follow_up(decision):
    action_id = _action(_seed(A, "alpha"))
    store = LensStore()
    before = store_actions.action(store, action_id)
    frame = _request(B, "proposal.answer", action_id=action_id, decision=decision)
    assert store_actions.action(store, action_id) == before
    assert store_actions.claim_follow_ups(store) == []
    assert frame["error"]["data"]["reason"] == "proposal_not_found"
    accepted = _ok(A, "proposal.answer", action_id=action_id, decision=decision)
    assert accepted["result"] == ("approved" if decision == "approve" else "denied")
    claimed = store_actions.claim_follow_ups(store)
    assert [row["action_id"] for row in claimed] == ([action_id] if decision == "approve" else [])
    assert store_actions.claim_follow_ups(store) == []


def test_undo_checks_owner_before_claiming_a_receipt_or_touching_the_file(tmp_path):
    path = tmp_path / "private"
    path.write_bytes(b"after")
    image = BeforeImage(str(path), True, b"before")
    action_id = _action(_seed(A, "alpha"), image=image)
    store = LensStore()
    keep_image(store, action_id, image)
    before = store_actions.action_page(store, {})
    frame = _request(B, "undo", action_id=action_id)
    assert path.read_bytes() == b"after"
    assert store_actions.action_page(store, {}) == before
    assert frame["error"]["data"]["reason"] == "action_not_found"
    restored = _ok(A, "undo", action_id=action_id)
    assert path.read_bytes() == b"before"
    assert restored["receipt"]["result"] == "ran"
    assert store_actions.action(store, action_id)["undone_by"] == restored["receipt"]["action_id"]

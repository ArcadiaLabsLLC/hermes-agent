"""First durable draft through replay. Inspect the committed row even on a refused RPC."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from agent_runtime.lens import LensStore, sources
from agent_runtime.lens.recipe_shelf import recipe_document, write_recipe
from agent_runtime.lens.tool import handle_lens_propose, handle_lens_read
from agent_runtime.serve import LENS_CHANGED_METHOD
from agent_runtime.serve_methods.serve_rpc.registry import method_names
from tests.agent_runtime.lens.test_lens_pull_door import _proposal
from tests.agent_runtime.test_events_after import _episode
from tests.agent_runtime.test_lens_changed_push import _manifest
from tests.agent_runtime.test_subscription_account_filter import (
    ACCOUNT_A, ACCOUNT_B, _subscribe_all, connections,
)

TARGET = {"monitor_id": "status"}
SHELF = {"workspace_id": "ws_team", "recipe_id": "status"}


def _ok(connection, verb, **params):
    frame = connection.call("runtime.lens." + verb, params)
    assert "result" in frame, frame
    return frame["result"]


def _row(monitor_id="status"):
    with LensStore().connection() as conn:
        conn.row_factory = sqlite3.Row
        return dict(conn.execute("SELECT * FROM monitors WHERE monitor_id = ?", (monitor_id,)).fetchone())


def test_first_draft_names_its_account_and_only_that_account_hears_it(connections):
    _subscribe_all(connections, "runtime.lens.subscribe")
    a, b, operator = connections.values()
    frame = a.call("runtime.lens.create", {"manifest": _manifest()})
    assert _row()["client_scope"] == ACCOUNT_A
    assert frame["result"]["draft"]["monitor_id"] == "status"
    assert _ok(a, "get", **TARGET)["draft"] == _ok(operator, "get", **TARGET)["draft"]
    assert [n["monitor_id"] for n in a.heard(LENS_CHANGED_METHOD)] == ["status"]
    assert [n["monitor_id"] for n in operator.heard(LENS_CHANGED_METHOD)] == ["status"]
    assert b.heard(LENS_CHANGED_METHOD) == []


def test_only_one_simultaneous_creator_can_commit_or_hear_the_draft(connections):
    barrier = Barrier(2)
    _subscribe_all(connections, "runtime.lens.subscribe")

    def attempt(account):
        manifest = _manifest()
        manifest["feeds"][0]["interval_ms"] = 5000 if account == "a" else 60000
        barrier.wait(timeout=10)
        return account, connections[account].call("runtime.lens.create", {"manifest": manifest})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(pool.map(attempt, ("a", "b")))
    winner, = [key for key, frame in results.items() if "result" in frame]
    loser = "b" if winner == "a" else "a"
    assert results[loser]["error"]["data"]["reason"] == "monitor_not_found"
    assert _row()["client_scope"] == winner * 64
    assert json.loads(_row()["draft"]) == results[winner]["result"]["draft"]
    assert len(connections[winner].heard(LENS_CHANGED_METHOD)) == 1
    assert connections[loser].heard(LENS_CHANGED_METHOD) == []


def test_replacement_and_lifecycle_denied_before_commit(connections):
    a, b, _ = connections.values()
    _ok(a, "create", manifest=_manifest())
    _subscribe_all(connections, "runtime.lens.subscribe")
    before = _row()
    for verb in ("create", "get", "preview", "seal", "draft.drop", "clock.dismiss", "enable", "pause", "retire", "latest",
                 "recipe.share"):
        params = {"manifest": _manifest() | {"monitor_id": "status"}} if verb in ("create", "preview") else TARGET
        if "manifest" in params:
            params["manifest"]["feeds"][0]["interval_ms"] = 60000
        frame = b.call("runtime.lens." + verb, params)
        assert _row() == before, verb
        assert frame["error"]["data"]["reason"] == "monitor_not_found", (verb, frame)
    assert not any(c.heard(LENS_CHANGED_METHOD) for c in connections.values())


def test_an_unattributed_draft_can_never_be_taken_over_at_seal(connections):
    a, b, operator = connections.values()
    _subscribe_all(connections, "runtime.lens.subscribe")
    _ok(operator, "create", manifest=_manifest())
    before = _row()
    refusal = a.call("runtime.lens.seal", TARGET)
    assert _row() == before and before["client_scope"] is None
    assert refusal["error"]["data"]["reason"] == "monitor_not_found"
    _ok(operator, "seal", **TARGET)
    assert _ok(a, "list")["monitors"] == []
    assert not a.heard(LENS_CHANGED_METHOD) and not b.heard(LENS_CHANGED_METHOD)
    assert len(operator.heard(LENS_CHANGED_METHOD)) == 2


def test_operator_edits_and_reseals_without_changing_the_owner(connections):
    a, b, operator = connections.values()
    _ok(a, "create", manifest=_manifest())
    _ok(operator, "seal", **TARGET)
    _subscribe_all(connections, "runtime.lens.subscribe")
    _ok(operator, "create", manifest=_manifest())
    _ok(operator, "seal", **TARGET)
    assert _row()["client_scope"] == ACCOUNT_A
    assert _ok(a, "get", **TARGET)["sealed"]["revision"] == 2
    assert len(a.heard(LENS_CHANGED_METHOD)) == 2 and not b.heard(LENS_CHANGED_METHOD)


def test_live_tool_proposal_uses_the_verified_turn_before_preview(monkeypatch, connections):
    from agent_runtime import chat_turn

    previews = []
    monkeypatch.setattr(sources, "preview_reads", lambda *args, owner, **kw: previews.append(owner) or {})
    monkeypatch.setattr(chat_turn, "lens_turn_scope", lambda: None)
    assert json.loads(handle_lens_propose(_proposal()))["error"] == "lens_turn_unbound"
    monkeypatch.setattr(chat_turn, "lens_turn_scope", lambda: (ACCOUNT_A,))
    _subscribe_all(connections, "runtime.lens.subscribe")
    mid = json.loads(handle_lens_propose(_proposal()))["monitor_id"]
    assert _row(mid)["client_scope"] == ACCOUNT_A
    assert connections["a"].heard(LENS_CHANGED_METHOD)[0]["monitor_id"] == mid
    assert not connections["b"].heard(LENS_CHANGED_METHOD)
    monkeypatch.setattr(chat_turn, "lens_turn_scope", lambda: (ACCOUNT_B,))
    assert json.loads(handle_lens_propose(_proposal()))["error"] == "monitor_not_found"
    assert json.loads(handle_lens_read({"monitor": mid}))["error"] == "monitor_not_found"
    assert previews == [ACCOUNT_A]


def test_recipe_adoption_is_private_and_cannot_replace_another_draft(connections):
    a, b, operator = connections.values()
    write_recipe(recipe_document("ws_team", _manifest()))
    _subscribe_all(connections, "runtime.lens.subscribe")
    _ok(a, "recipe.add", **SHELF)
    assert _row()["client_scope"] == ACCOUNT_A
    assert a.heard(LENS_CHANGED_METHOD) and not b.heard(LENS_CHANGED_METHOD)
    _ok(a, "seal", **TARGET)
    # Adoption alone does not confer the remote publisher's authority.
    assert "error" in a.call("runtime.lens.recipe.share", TARGET)
    assert "error" in a.call("runtime.lens.recipe.withdraw", SHELF)
    peer = _ok(b, "recipe.list", workspace_id="ws_team")["recipes"][0]
    assert peer["state"] == "not_added" and not peer["changed_here"]
    before = _row()
    for verb in ("add", "withdraw"):
        denied = b.call("runtime.lens.recipe." + verb, SHELF)
        assert _row() == before
        assert "error" in denied, denied
    assert _ok(operator, "recipe.withdraw", **SHELF)["state"] == "withdrawn"


def test_a_local_publisher_can_withdraw_and_republish(connections):
    a, b, _ = connections.values()
    _ok(a, "create", manifest=_manifest(), workspace_id="ws_team")
    _ok(a, "seal", **TARGET)
    assert _ok(a, "recipe.share", **TARGET)["state"] == "added"
    assert "error" in b.call("runtime.lens.recipe.withdraw", SHELF)
    assert _ok(a, "recipe.withdraw", **SHELF)["state"] == "withdrawn"
    assert _ok(a, "recipe.share", **TARGET)["state"] == "added"


def test_workspace_is_never_an_owner_or_a_home_wide_counter(connections):
    a, b, operator = connections.values()
    workspace = {"workspace_id": "ws_team"}
    before = _ok(b, "list", **workspace)
    start = _ok(a, "list")["store_revision"]
    _ok(a, "create", manifest=_manifest(), **workspace)
    assert _ok(b, "list", **workspace) == before
    assert _ok(a, "list")["store_revision"] > start
    assert len(_ok(operator, "list", **workspace)["monitors"]) == 1
    assert _ok(operator, "list", client_scope=ACCOUNT_B)["monitors"] == []


def test_replay_filters_before_page_limit_and_omits_global_revision(connections):
    a, b, _ = connections.values()
    _ok(a, "create", manifest=_manifest())
    method = "runtime.events.after"
    cursor = a.call(method, {})["result"]["next_cursor"]
    _episode(1, store_revision=123)
    page = {"cursor": cursor, "limit": 1}
    assert b.call(method, page)["result"]["events"] == []
    event = a.call(method, page)["result"]["events"][0]
    assert event["payload"]["monitor_id"] == "status" and "store_revision" not in event["payload"]


def test_no_lens_verb_accepts_an_invalid_local_scope(connections):
    operator = connections["operator"]
    methods = [name for name in method_names() if name.startswith("runtime.lens.")]
    assert "runtime.lens.subscribe" in methods and "runtime.lens.recipe.add" in methods
    for name in methods:
        frame = operator.call(name, {"client_scope": "bogus"})
        assert frame["error"]["data"]["reason"] == "invalid_client_scope", (name, frame)

"""Reviewed office writes through the real RPC dispatcher and disk store."""

import json
from contextlib import contextmanager

import pytest

from agent_runtime.office import OfficeStore, office_conflict_path, office_content_hash
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import OfficeActor, sync_content_hash
from tests.agent_runtime.test_serve_rpc_office_resolve import (
    QA_INSTANCE, WORKSPACE, _actor_bytes, _seed, _seed_conflict,
)


def _office(verb, **params):
    return serve_rpc.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": f"runtime.office.{verb}",
        "params": {"workspace_id": WORKSPACE, **params},
    })


def _version():
    return _office("get")["result"]["conflict_review_versions"][QA_INSTANCE]


def _submit(version, take="remote"):
    return _office("resolve_conflict", actor_key=QA_INSTANCE, take=take, review_version=version)


def test_cold_read_uses_the_actor_not_the_persona_or_desk_shape():
    store = _seed()
    for key, kind in (("desk_owner", "persona"), ("table", "furniture")):
        store.upsert_actor(WORKSPACE, {
            "persona_id": key, "actor_kind": kind,
            "items": [{"item_id": key, "kind": "desk", "position": [2, 3], "folder": "Desks"}],
        })
    # A new store and fresh RPC read have no create receipt to consult.
    rows = _office("get")["result"]["items"]
    bindings = {(r["actor_key"], r["actor_kind"]) for r in rows}
    assert any(r["persona_id"] != QA_INSTANCE and r["actor_key"] == QA_INSTANCE for r in rows)
    assert bindings == {(QA_INSTANCE, "persona"), ("desk_owner", "persona"), ("table", "furniture")}


def test_an_unknown_kind_does_not_change_the_realm_baseline():
    from agent_runtime.vocabulary import to_jsonable

    actor = OfficeActor("qa", WORKSPACE, "qa")
    fields = to_jsonable(actor)
    assert fields.pop("actor_kind") is None
    assert office_content_hash(actor) == sync_content_hash(fields)


@pytest.mark.parametrize("take", ["local", "remote"])
def test_replaced_review_refuses_then_resolves_once(take):
    _seed()
    _seed_conflict()
    first = _version()
    before = _actor_bytes()
    _seed_conflict(persona_id="different")
    current = _version()
    assert current != first
    stale = _submit(first, take)["error"]
    assert stale["code"] == 4090
    assert stale["data"]["reason"] == "stale_review_version"
    assert stale["data"]["current_review_version"] == current
    assert _actor_bytes() == before and _version() == current
    assert _submit(current, take)["result"]["take"] == take
    after = _actor_bytes()
    assert (after != before) == (take == "remote")
    assert _submit(current, take)["error"]["data"]["reason"] == "sync_conflict"
    assert _actor_bytes() == after


def test_reparking_an_identical_tombstone_rejects_the_consumed_version():
    store = _seed()
    hold = dict(kind="edit_vs_remove", remote_actor=None, local_hash=None, remote_hash=None)
    assert store.park_hold(WORKSPACE, QA_INSTANCE, **hold)
    reviewed = _version()
    assert _submit(reviewed, "local")["result"]["state"] == "active"
    assert OfficeStore().park_hold(WORKSPACE, QA_INSTANCE, **hold)
    assert _submit(reviewed)["error"]["data"]["current_review_version"] == _version()
    assert _actor_bytes() is not None


def test_no_version_or_missing_remote_field_cannot_authorize_removal():
    _seed()
    _seed_conflict()
    before = _actor_bytes()
    version = _version()
    assert _office("resolve_conflict", actor_key=QA_INSTANCE, take="remote")["error"]["code"] == -32602
    for invalid in (None, " ", 1):
        assert _submit(invalid)["error"]["data"]["reason"] == "review_version_required"
    path = office_conflict_path(WORKSPACE, QA_INSTANCE)
    path.write_text(json.dumps({"workspace_id": WORKSPACE, "actor_key": QA_INSTANCE}), encoding="utf-8")
    assert _submit(version)["error"]["data"]["current_review_version"] is None
    assert _office("get")["result"]["conflict_review_versions"] == {}
    assert path.exists() and _actor_bytes() == before


def test_replacement_at_lock_entry_cannot_slip_past_review(monkeypatch):
    from agent_runtime.office import conflicts

    _seed()
    _seed_conflict()
    reviewed = _version()
    original_lock = conflicts.office_lock

    @contextmanager
    def park_before_acquisition(workspace):
        _seed_conflict(remote_key=None)
        with original_lock(workspace):
            yield

    monkeypatch.setattr(conflicts, "office_lock", park_before_acquisition)
    before = _actor_bytes()
    reply = _submit(reviewed)
    assert reply["error"]["data"]["current_review_version"] == _version() != reviewed
    assert _actor_bytes() == before

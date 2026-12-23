"""Force a second client into the gap between a decision and its disk mutation."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
import utils

from agent_runtime.office import PREFAB_FAMILY
from agent_runtime.realm_families import LevelStore, MapStore
from agent_runtime.realm_kit import apply_document_pull
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import file_locks
from tests.agent_runtime.office_seed import seed_workspace_record


@pytest.fixture(params=[LevelStore.family, MapStore.family, PREFAB_FAMILY], ids=["level", "map", "prefab"])
def document(request):
    family = request.param
    seed_workspace_record("scene")
    return family, {"level": "scene", "map": "scene", "prefab": "alice/scene"}[family.noun]


def _scene(value):
    return json.dumps({"name": "Tree", "version": 1, "label": "Tree", "document": {"x": value}})


def _write(document, value, expected):
    family, _ = document
    address = {"level": {"workspace_id": "scene"}, "map": {"map_id": "scene"},
               "prefab": {"profile": "alice", "prefab_id": "scene"}}[family.noun]
    params = dict(address, expect_sha256=expected)
    if value is not None:
        params["document"] = _scene(value)
    verb = "clear" if value is None else "set"
    return serve_rpc.handle_request({
        "jsonrpc": "2.0", "id": value or 42,
        "method": f"runtime.{family.noun}.{verb}", "params": params,
    })


def _race(monkeypatch, target, first, second, *, clearing=False):
    """Release the first writer only after actual contention or a lockless completion."""
    at_disk, resume, competed = Event(), Event(), Event()
    owner, name = (Path, "unlink") if clearing else (utils, "atomic_write_bytes")
    original = getattr(owner, name)
    acquire = file_locks.try_lock_exclusive

    def pause(path, *args, **kwargs):
        if path == target and not at_disk.is_set():
            at_disk.set()
            assert resume.wait(10)
        return original(path, *args, **kwargs)

    def observe(handle):
        try:
            acquire(handle)
        except file_locks.LockUnavailable:
            competed.set()
            raise

    monkeypatch.setattr(owner, name, pause)
    monkeypatch.setattr(file_locks, "try_lock_exclusive", observe)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(first)
        try:
            assert at_disk.wait(5), a.result() if a.done() else "first writer did not reach disk"
            b = pool.submit(second)
            b.add_done_callback(lambda _: competed.set())
            assert competed.wait(5)
        finally:
            resume.set()
        return a.result(), b.result()


@pytest.mark.parametrize(("first", "second"), [(1, 2), (None, 2), (1, None)])
def test_one_winner_for_a_shared_base(document, monkeypatch, first, second):
    family, token = document
    target = family.document_path(token)
    base = _write(document, 0, None)["result"]["sha256"]
    won, lost = _race(monkeypatch, target, lambda: _write(document, first, base),
                      lambda: _write(document, second, base), clearing=first is None)
    assert "result" in won and "error" in lost, (won, lost)
    assert lost["error"]["code"] == 4090
    data = lost["error"]["data"]
    assert data["reason"] == "sha256_mismatch"
    if first is None:
        assert not target.exists() and data["current_sha256"] is None
    else:
        assert target.read_bytes() == _scene(first).encode()
        assert data["current_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()


@pytest.mark.parametrize("pull_first", [False, True])
def test_save_racing_pull_never_loses_an_accepted_save(document, tmp_path, monkeypatch, pull_first):
    family, token = document
    remote = tmp_path / family.published_relative_path(token)
    remote.parent.mkdir(parents=True, exist_ok=True)
    remote.write_bytes(_scene(9).encode())
    target = family.document_path(token)

    def pull():
        return apply_document_pull(family, "team", tmp_path)

    def save():
        return _write(document, 1, None)

    if pull_first:
        summary, reply = _race(monkeypatch, target, pull, save)
        assert summary.adopted == [token]
        assert reply.get("error", {}).get("data", {}).get("reason") == "sha256_mismatch", reply
        assert target.read_bytes() == remote.read_bytes()
    else:
        reply, summary = _race(monkeypatch, target, save, pull)
        assert "result" in reply and summary.held == [token]
        assert target.read_bytes() == _scene(1).encode()
        parked = json.loads(family.conflict_path("team", token).read_bytes())
        assert parked["remote_document"] == _scene(9)


def test_unreadable_is_never_an_empty_slot(document, tmp_path, monkeypatch):
    family, token = document
    target = family.document_path(token)
    _write(document, 1, None)
    remote = tmp_path / family.published_relative_path(token)
    remote.parent.mkdir(parents=True, exist_ok=True)
    remote.write_bytes(_scene(9).encode())
    read = Path.read_bytes

    def blocked(path):
        if path == target:
            raise PermissionError("unreadable")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", blocked)
    assert "error" in _write(document, 2, None)
    summary = apply_document_pull(family, "team", tmp_path)
    assert summary.refused[0]["code"] == family.refusal_unreadable_local
    assert read(target) == _scene(1).encode()

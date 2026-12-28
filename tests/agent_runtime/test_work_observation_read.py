"""RT-WORK-OBSERVATION-READ: ``observe: true`` on capabilities / list / inspect reads Work without acting.

The ruled lifecycle (create and promote the workspace brain; sync hermes's worktrees) stays on the
ordinary calls. An observation call must make ZERO logical writes: every mutating door is replaced by a
tripwire, and the store's bytes are compared before and after.
"""
from __future__ import annotations
from tests.agent_runtime.work_store.work_store_support import list_with_times
from tests.serve_authority import minted

import hashlib

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.work import default_brain_dir
from agent_runtime.office import office_surface_path
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.store import WorkspaceStore
from agent_runtime.work import service
from agent_runtime.work import default_brain
from agent_runtime.work import Writer


def _workspace():
    ws = WorkspaceStore().create(name="Desk").id
    surface = office_surface_path(ws)
    surface.parent.mkdir(parents=True, exist_ok=True)
    surface.write_text("{}", encoding="utf-8")
    ensure_install_identity(roots.store_root())
    return ws


def _tree_digest():
    root = roots.store_root()
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "receipts" not in p.parts):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _tripwires(monkeypatch):
    def refuse(name):
        def _raise(*_a, **_k):
            raise AssertionError(f"observation read called the mutating door {name}")
        return _raise

    monkeypatch.setattr(default_brain, "ensure_default_brain", refuse("ensure_default_brain"))
    monkeypatch.setattr(Writer, "sync", refuse("Writer.sync"))
    monkeypatch.setattr(Writer, "apply", refuse("Writer.apply"))
    monkeypatch.setattr(Writer, "_ensure_worktree", refuse("Writer._ensure_worktree"))


def _scope(caps, ws):
    owner = next(row for row in caps["owners"] if row["workspace_id"] == ws)
    return {"install_id": caps["install_id"], "owner": owner["owner"], "client_scope": "account"}


def test_observed_capabilities_on_a_fresh_workspace_say_missing_and_create_nothing(monkeypatch):
    ws = _workspace()
    _tripwires(monkeypatch)
    before = _tree_digest()

    caps = service.work_request("capabilities", {"observe": True}, minted("runtime.work.capabilities", caller=STDIO_OWNER))

    assert caps["observe"] == ["capabilities", "list", "inspect"]
    assert caps["default_brain"][ws] == {"state": "missing"}
    assert not (default_brain_dir(ws) / ".git").exists()
    assert _tree_digest() == before


def test_a_multiplexed_passive_work_read_lists_both_boards(tmp_path, monkeypatch):
    from agent import secret_scope
    from agent_runtime.work.boards.work_store.git_host_account import reset_connected_cache
    from agent_runtime.workspaces import bind
    from agent_runtime.workspace_admin.workspace_slot_declare import declare

    ws = _workspace()
    issued = "2026-12-11T10:00:00+00:00"
    default_brain.ensure_default_brain(ws, issued_at=issued)
    default_brain.ensure_default_brain("personal", issued_at=issued)
    repos = {"local": {"local": True}, "shared": {"clone_url": "https://example.invalid/board.git"}}
    brain_dir = "Fixture_Brain/20 — Active Initiatives"
    declare(ws, [{"name": slot, "repo": repo} for slot, repo in repos.items()], issued_at=issued, machine="test")
    for slot in repos:
        checkout = tmp_path / slot
        (checkout / brain_dir).mkdir(parents=True)
        bind(ws, slot, str(checkout), issued_at=issued)

    _tripwires(monkeypatch)
    reset_connected_cache()
    token = secret_scope.set_multiplex_context(True)
    try:
        caps = service.work_request("capabilities", {"observe": True}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
        listing = service.work_request("list", {**_scope(caps, ws), "observe": True}, minted("runtime.work.list", caller=STDIO_OWNER))
    finally:
        secret_scope.reset_multiplex_context(token)

    assert caps["slot_brains"] == {}
    assert caps["personal_board"] == {"state": "present"}
    assert caps["default_brain"][ws] == {"state": "present"}
    assert {(board["slot"], board["local"]) for board in listing["boards"] if board["brain_dir"] == brain_dir} == {
        ("local", True), ("shared", False),
    }


def test_observed_list_and_inspect_read_the_rows_and_write_nothing(monkeypatch):
    ws = _workspace()
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    scope = _scope(caps, ws)
    service.work_request("create_brain", {**scope, "request_id": "setup"}, minted("runtime.work.create_brain", caller=STDIO_OWNER))
    task_id = service.work_request("start", {**scope, "request_id": "request-1", "title": "Review"},
                              minted("runtime.work.start", caller=STDIO_OWNER))["task"]["id"]
    full = list_with_times(lambda: service.work_request("list", scope, minted("runtime.work.list", caller=STDIO_OWNER)))

    _tripwires(monkeypatch)
    before = _tree_digest()
    caps_seen = service.work_request("capabilities", {"observe": True}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    listing = service.work_request("list", {**scope, "observe": True}, minted("runtime.work.list", caller=STDIO_OWNER))
    (board,) = listing["boards"]
    task = service.work_request("inspect", {**scope, "observe": True, "slot": board["slot"], "task_id": task_id},
                           minted("runtime.work.inspect", caller=STDIO_OWNER))["task"]

    assert caps_seen["default_brain"][ws]["state"] == "present"
    assert board["readable"] is True and listing["stale"] is False
    assert [row["id"] for q in board["queues"] for row in q["rows"]] == [task_id]
    assert board["queues"] == full["boards"][0]["queues"]
    assert task["id"] == task_id
    assert _tree_digest() == before


def test_an_unread_board_is_listed_unreadable_and_stale_not_silently_empty(monkeypatch):
    ws = _workspace()
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    scope = _scope(caps, ws)
    default_brain.ensure_default_brain(ws, issued_at="2026-12-23T10:00:00+00:00")
    _tripwires(monkeypatch)  # no full read has cut hermes's worktree yet

    listing = service.work_request("list", {**scope, "observe": True}, minted("runtime.work.list", caller=STDIO_OWNER))

    (board,) = listing["boards"]
    assert board["readable"] is False and board["queues"] == []
    assert listing["stale"] is True


def test_a_new_board_reads_empty_at_once(monkeypatch):
    ws = _workspace()
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    scope = _scope(caps, ws)
    service.work_request("create_brain", {**scope, "request_id": "setup"}, minted("runtime.work.create_brain", caller=STDIO_OWNER))
    _tripwires(monkeypatch)

    listing = service.work_request("list", {**scope, "observe": True}, minted("runtime.work.list", caller=STDIO_OWNER))

    (board,) = listing["boards"]
    assert (board["readable"], listing["stale"]) == (True, False)
    assert not [row for queue in board["queues"] for row in queue.get("rows") or ()]


def test_ordinary_discovery_is_passive():
    ws = _workspace()
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    assert caps["default_brain"][ws]["state"] == "missing"
    assert not default_brain_dir(ws).exists()


@pytest.mark.parametrize("value", ["true", 1, None])
def test_no_observe_value_provisions_a_brain(value):
    ws = _workspace()
    caps = service.work_request("capabilities", {"observe": value}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    assert caps["default_brain"][ws]["state"] == "missing"


class _Recording(dict):
    """A params mapping that remembers every key a handler reads, by any spelling."""

    def __init__(self, values):
        super().__init__(values)
        self.asked: set[str] = set()

    def get(self, key, default=None):  # type: ignore[override]
        self.asked.add(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.asked.add(key)
        return super().__getitem__(key)

    def __contains__(self, key):
        self.asked.add(key)
        return super().__contains__(key)


def test_the_manifest_publishes_observe_and_every_key_the_read_methods_honour():
    """RT-WORK-OBSERVE-MANIFEST-PARAMS: a passive reader gates on the greeting before its first call.
    The recorded reads are the positive control: a key a handler honours that the manifest does not
    publish reds, so the published tuples cannot drift behind the handlers."""
    from agent_runtime.serve_methods import serve_rpc

    ws = _workspace()
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    scope = _scope(caps, ws)
    service.work_request("create_brain", {**scope, "request_id": "setup"}, minted("runtime.work.create_brain", caller=STDIO_OWNER))
    task_id = service.work_request("start", {**scope, "request_id": "request-m", "title": "Review"},
                              minted("runtime.work.start", caller=STDIO_OWNER))["task"]["id"]
    published = serve_rpc.manifest()["params"]
    (board,) = service.work_request("list", {**scope, "observe": True}, minted("runtime.work.list", caller=STDIO_OWNER))["boards"]
    calls = {"capabilities": {"observe": True},
             "list": {**scope, "observe": True, "conversation": None, "status": None, "assignee": None,
                      "view": "all", "stale_ok": False, "slot": None},
             "inspect": {**scope, "observe": True, "task_id": task_id, "stale_ok": False,
                         "slot": board["slot"]}}
    for operation, values in calls.items():
        values.pop("conversation", None)  # a conversation needs a live chat; its key is still recorded below
        keys = set(published["runtime.work." + operation])
        assert "observe" in keys
        for observe in (True, False):  # each arm reads its own keys (stale_ok only off the observe path)
            recorded = _Recording({**values, "observe": observe})
            service.work_request(operation, recorded, minted(f"runtime.work.{operation}", caller=STDIO_OWNER))
            assert recorded.asked <= keys, (operation, observe, recorded.asked - keys)

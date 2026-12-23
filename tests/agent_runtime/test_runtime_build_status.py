"""``runtime.build.status``: is the serve running the code that is installed, in one read.

Row ``RT-PKG-ETERNIA-TELLS-WHEN-THE-RUNNING-AGENT-SERVICE-IS-OLDER-THAN-THE-INSTALLED-ONE``. The running
side is the process's boot stamp; the installed side is the same checkout read at call time. Each test
stamps a real temporary checkout as "the code this serve loaded", then moves the checkout under it, the
way a landing moves the install under a running serve. Driven at the ``install_roots`` door and through
``handle_request`` (the serve dispatcher's entry).
"""

from __future__ import annotations

import subprocess

import pytest

from agent_runtime.build_identity import checkout_probe
from agent_runtime.build_identity import build_stamp, running_build_status
from agent_runtime.build_identity.process_stamp import reset_build_stamp_cache
from agent_runtime.serve_methods import DEFERRED, RpcContext, handle_request
from agent_runtime.rpc_methods import build_status as family
from agent_runtime.vocabulary import STDIO_OWNER


@pytest.fixture(autouse=True)
def _fresh_stamp():
    reset_build_stamp_cache()
    yield
    reset_build_stamp_cache()


def _git(root, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, text=True, encoding="utf-8", timeout=30, check=True
    )
    return completed.stdout.strip()


def _commit(root, path: str, body: str) -> str:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body.encode("utf-8"))
    _git(root, "add", path)
    _git(root, "commit", "-qm", path)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def install(tmp_path, monkeypatch):
    """A real checkout with one code file, stamped as the running serve's build."""

    root = tmp_path / "hermes-agent"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "build@test")
    _git(root, "config", "user.name", "build")
    _commit(root, "agent_runtime/core.py", "one = 1\n")
    monkeypatch.setattr(checkout_probe, "repo_root_for", lambda *a, **k: root)
    build_stamp(refresh=True)
    return root


def _rpc(params: dict | None = None, context: RpcContext | None = None) -> dict:
    request = {"jsonrpc": "2.0", "id": "b1", "method": "runtime.build.status", "params": params or {}}
    return handle_request(request, context or RpcContext(caller=STDIO_OWNER))


def test_a_landing_under_a_running_serve_reads_behind_through_the_rpc(install):
    # The row's done-when. MUTATION: answer ``current`` whenever the running commit resolved (skip the
    # installed HEAD read) and this reddens on state, stale and the installed commit.
    running = _git(install, "rev-parse", "HEAD")
    _commit(install, "agent_runtime/core.py", "one = 2\n")
    _commit(install, "docs/notes.md", "prose\n")
    installed = _commit(install, "agent_runtime/more.py", "two = 2\n")

    result = _rpc()["result"]

    assert (result["contract"], result["ok"]) == (family.BUILD_STATUS_CONTRACT, True)
    assert (result["state"], result["stale"], result["reason"]) == ("behind", True, "")
    assert result["compared_by"] == "code_tree"
    assert (result["running"]["commit"], result["installed"]["commit"]) == (running, installed)
    assert (result["running"]["commit_short"], result["installed"]["commit_short"]) == (running[:7], installed[:7])
    # MUTATION: count every changed path (drop the code-tree rule filter) and the docs file counts too:
    # two code files over three commits.
    assert (result["commits_since"], result["code_changes"]) == (3, 2)
    assert result["running"]["since"] and result["checked_at"]


def test_the_same_commit_reads_current_and_not_stale(install):
    status = running_build_status()

    assert (status.state, status.stale, status.compared_by) == ("current", False, "code_tree")
    assert status.installed.commit == status.running.commit
    assert (status.commits_since, status.code_changes) == (None, None)


def test_a_docs_only_landing_reads_same_code_and_not_stale(install):
    # MUTATION: compare commits only (drop the code-tree branch) and this reads behind.
    _commit(install, "docs/notes.md", "prose\n")
    _commit(install, "README.md", "prose\n")

    status = running_build_status()

    assert (status.state, status.stale) == ("same_code", False)
    assert status.installed.code_tree == status.running.code_tree


def test_a_checkout_moved_back_reads_ahead(install):
    # MUTATION: swap the two ancestry asks in ``_relation`` and this reads behind.
    _commit(install, "agent_runtime/core.py", "one = 2\n")
    build_stamp(refresh=True)
    _git(install, "reset", "-q", "--hard", "HEAD~1")

    status = running_build_status()

    assert (status.state, status.stale, status.code_changes, status.commits_since) == ("ahead", True, 1, None)


def test_a_checkout_on_another_branch_reads_differs(install):
    base = _git(install, "rev-parse", "HEAD")
    _commit(install, "agent_runtime/core.py", "one = 2\n")
    build_stamp(refresh=True)
    _git(install, "checkout", "-q", "-b", "other", base)
    _commit(install, "agent_runtime/core.py", "one = 3\n")

    status = running_build_status()

    assert (status.state, status.stale, status.code_changes) == ("differs", True, 1)


def test_a_serve_with_no_checkout_reads_unknown_never_current(tmp_path, monkeypatch):
    # MUTATION: drop the ``running_not_git`` guard and a baked build would be read against nothing.
    monkeypatch.setattr(checkout_probe, "repo_root_for", lambda *a, **k: None)
    monkeypatch.setattr(checkout_probe, "fallback_repo_root", lambda: tmp_path)
    (tmp_path / ".hermes_build_sha").write_bytes(b"a" * 40 + b"\n")
    build_stamp(refresh=True)

    status = running_build_status()

    assert (status.state, status.stale, status.compared_by) == ("unknown", False, None)
    assert status.reason == "running_not_git:build_sha_file"
    assert status.installed.commit is None


def test_the_read_takes_no_params(install):
    reply = _rpc({"filter": "x"})

    assert reply["error"]["data"]["reason"] == family.BUILD_STATUS_UNEXPECTED_PARAMS_REASON


def test_the_read_runs_on_the_read_lane_when_the_transport_has_one(install):
    builds: list = []

    frame = _rpc(context=RpcContext(caller=STDIO_OWNER, spawn_reply=lambda build: builds.append(build) or True))

    assert frame is DEFERRED
    assert builds.pop()()["result"]["state"] == "current"

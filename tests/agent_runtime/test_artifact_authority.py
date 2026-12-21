"""End-to-end sensitive file authority through the dispatcher and real chat, prompt and skill stores."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agent_runtime import chat_turn, prompt_observability
from agent_runtime.chat_turn.engine.operator_turn_agent import build_turn_state
from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn
from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest
from agent_runtime.chat_media import digests
from agent_runtime.prompt_observability.context_store import persist_context_row
from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.skill_review import review_changes
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_DEVICE, LOCAL_CONSOLE, RpcCaller, bind_persona_turn_agent
from persistence.conversation.sessions import NewSession
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime import test_agent_files as project
from tests.agent_runtime.test_operator_conversation_attachment import fixture
from tests.agent_runtime.test_review_skill_changes import _agent, _patch_skill
from tests.agent_runtime.test_review_skill_pending_door import _stage, SKILL_MD

A, B = "a" * 64, "b" * 64
INDEX, GET, WRITE = "runtime.media.index", "runtime.media.get", "runtime.media.context_file.write"
PENDING = "runtime.skills.pending."
CHANGES = "runtime.skills.changes.list"
BODY = "--- a\n+++ b\n+private patch\n"


def call(account, method, **params):
    context = RpcContext() if account is None else RpcContext(caller=RpcCaller(
        kind=CALLER_DEVICE, device_id=account, device_tier="console"))
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method=method, params=params), context)


@pytest.fixture
def shared(tmp_path, monkeypatch):
    import hermes_constants

    home = tmp_path / "home"
    target = fixture(home, monkeypatch, "Shared")
    monkeypatch.setattr(hermes_constants, "_default_hermes_root_memo", None, raising=False)
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("device", device_id))
    monkeypatch.delenv("HERMES_REALM_SYNC_CREDENTIAL", raising=False)
    ids = [target["session_id"], target["session_id"][:-12] + "bbbbbbbbbbbb",
           target["session_id"][:-12] + "cccccccccccc"]
    with closing(open_test_store(home / "state.db")) as db:
        for i in ids[1:]:
            db.sessions.create(NewSession(session_id=i, source="mission_chat"))
        for session, account in zip(ids, [A, B]):
            session_store(db).sessions.patch_model_config(session, {"client_scope": account})
    digests.MEMO.clear()
    return ids


def rows(account):
    return call(account, INDEX)["result"]["artifacts"]


def address(row):
    return {"handle": row["handle"], "resource_id": row["resource_id"]}


def context(name, session, files, instance="personainst_builder"):
    persist_context_row(dict(context_id=name, session_id=session, persona_instance_id=instance, profile="default",
                             context_files=[{"path": str(path), "included": True} for path in files]),
                        store_catalog=lambda ref, items: None)


def patch(session, body=BODY):
    answer = chat_turn.record_patch_diff({"diff": body}, root_session_id=session)
    return Path(answer["patch_artifact"])


def test_restart_keeps_only_the_captured_root(shared, monkeypatch):
    a, b, _ = shared
    emitted = []
    request = AgentRunRequest(profile=None, root_chat_session_id=a, session_id=b, progress_callback=emitted.append)
    turn = OperatorTurn(None, None, request)
    build_turn_state(turn)
    finish = turn.turn_state["tool_complete_callback"]
    finish("id", "patch", {}, json.dumps({"diff": BODY, "root_session_id": b}), root_session_id=b)
    assert emitted
    # Empty process memory and reopen the persisted evidence and session store.
    script = """
from tests.agent_runtime.test_artifact_authority import caller_scope, rows, A, B
caller_scope.device_identity = lambda device_id: ("device", device_id)
assert len(rows(A)) == 1 and not rows(B)
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=45)
    digests.MEMO.clear()
    [row] = rows(A)
    assert row["kind"] == "diff" and not row["writable"]
    assert row["handle"] == "sha256:" + hashlib.sha256(BODY.encode()).hexdigest()
    assert base64.b64decode(call(A, GET, handle=row["handle"])["result"]["data"]) == BODY.encode()
    assert rows(B) == []
    assert "error" in call(B, GET, handle=row["handle"])
    assert "error" in call(B, GET, **address(row))
    assert "error" in call(B, INDEX, client_scope=A)


def test_identical_diff_references_and_owners_survive(shared, monkeypatch):
    monkeypatch.setattr(chat_turn.patch_diff_artifacts, "_utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
    a, b, _ = shared
    first, second = patch(a), patch(b)
    assert first != second
    assert {item["reference"] for item in rows(None)} == {str(first), str(second)}
    [own], [other] = rows(A), rows(B)
    assert own["handle"] == other["handle"] and own["resource_id"] != other["resource_id"]
    assert "error" in call(B, GET, **address(own))
    assert "result" in call(B, GET, **address(other))


def test_missing_untagged_corrupt_and_reassigned_evidence(shared, tmp_path):
    a, b, untagged = shared
    patch(None)
    patch(untagged)
    patch("missing")
    patch(a).with_suffix(".json").write_text("{", encoding="utf-8")
    copied = patch(b, "different")
    copied.with_suffix(".json").write_text(json.dumps({"root_session_id": a}), encoding="utf-8")
    assert len(rows(None)) == 5
    assert not rows(A) and not rows(B)
    live = patch(a, "revocable")
    [row] = rows(A)
    assert row["reference"] == str(live)
    with closing(open_test_store(tmp_path / "home/state.db")) as db:
        session_store(db).sessions.patch_model_config(a, {"client_scope": B})
    assert "error" in call(A, GET, **address(row))
    assert rows(B) == [row]


def test_context_visibility_precedes_frame_cap_and_dedup(shared, tmp_path):
    a, b, _ = shared
    soul = tmp_path / "home/SOUL.md"
    soul.write_bytes(b"private")
    context("owned", a, [soul])
    os.utime(prompt_observability.prompt_observability_dir() / "owned.json", (100, 100))
    for i in range(53):
        context(f"other{i}", b, [], instance=f"personainst_other{i}")
    [row] = rows(A)
    assert not row["writable"]
    assert "result" in call(A, GET, **address(row))
    assert not rows(B)
    assert "error" in call(B, GET, handle=row["handle"])
    for account in (A, B):
        assert "error" in call(account, WRITE, **address(row), text="wrong")
    assert soul.read_bytes() == b"private"


def test_archive_and_agent_projections_are_scoped(shared):
    a, _, _ = shared
    context("private", a, [])
    for method in ("runtime.prompt_observability.agent", "runtime.prompt_observability.revision"):
        own = call(A, method, instance_id="personainst_builder")
        assert "private" in str(own), own
        refused = call(B, method, instance_id="personainst_builder")
        assert a not in str(refused) and "private" not in str(refused)
    show = "runtime.prompt_context.show"
    path = prompt_observability.prompt_observability_dir() / "private.json"
    archive = prompt_observability.prompt_observability_archive_dir()
    archive.mkdir(parents=True, exist_ok=True)
    for archived in (False, True):
        if archived:
            path.replace(archive / path.name)
        assert call(A, show, context_id="private")["result"]["session_id"] == a
        assert call(B, show, context_id="private")["result"]["found"] is False


@pytest.fixture
def membership(shared, tmp_path, monkeypatch):
    root = tmp_path / "shared"
    root.mkdir()
    for folder in ("first", "last"):
        (root / folder).mkdir()
        (root / folder / "AGENTS.md").write_bytes(b"hello")
    workspace_id = project._agent(tmp_path, {"app": str(root)})
    realm = RealmStore().create(name="Test", server_id="server")
    realm.workspace_ids = [workspace_id]
    RealmStore().save(realm)
    workspace = WorkspaceStore().get(workspace_id)
    workspace.realm_id = realm.id
    WorkspaceStore().save(workspace)
    credential = tmp_path / "bound.json"
    credential.write_text(json.dumps(dict(client_scope=A, realm_id=realm.id, api_base="https://example.invalid",
        api_token="test", git_authorization="test", git_url="https://example.invalid/test",
        expires_at="2099-01-01T00:00:00Z", schema_version=1)), encoding="utf-8")
    monkeypatch.setenv(realm_membership.CREDENTIAL_ENV_VAR, str(credential))
    rights = {"pull"}
    monkeypatch.setattr(realm_membership, "_request_json", lambda method, url, **kw:
                        (200, {"allowed": url.split("=")[-1] in rights}))
    return root, rights


def test_membership_read_write_and_revocation(shared, membership):
    root, rights = membership
    target = {"persona_instance_id": project.INSTANCE}
    path = "app/first/AGENTS.md"
    for verb, args, evidence in (("tree", {"depth": 1}, "app"), ("read", {"path": path}, "hello"),
                                 ("grep", {"pattern": "hello"}, path)):
        method = "runtime.agent.files." + verb
        allowed = call(A, method, **target, **args)
        assert evidence in str(allowed["result"]), allowed
        assert evidence not in str(call(B, method, **target, **args))
    file = root / "first/AGENTS.md"
    context("project", shared[0], [file], project.INSTANCE)
    [row] = rows(A)
    assert not row["writable"]
    assert "error" in call(A, WRITE, **address(row), text="forbidden")
    rights.add("publish")
    assert rows(A)[0]["writable"]
    assert "error" in call(B, WRITE, **address(row), text="forbidden")
    rights.clear()
    assert not rows(A)
    assert "error" in call(A, WRITE, **address(row), text="revoked")
    assert "error" in call(A, "runtime.agent.files.read", **target, path=path)
    assert file.read_bytes() == b"hello"


def test_equal_content_is_not_a_write_address(shared, membership):
    root, rights = membership
    rights.add("publish")
    first, last = root / "first/AGENTS.md", root / "last/AGENTS.md"
    context("both", shared[0], [first, last], project.INSTANCE)
    one, two = rows(A)
    assert one["handle"] == two["handle"] and one["resource_id"] != two["resource_id"]
    assert "error" in call(A, WRITE, handle=one["handle"], text="ambiguous")
    assert "error" in call(A, WRITE, **address(two), text="wrong", client_scope=B)
    assert "result" in call(A, WRITE, **address(two), text="updated")
    assert "error" in call(A, WRITE, **address(two), text="stale")
    assert first.read_bytes() == b"hello" and last.read_bytes() == b"updated"


def test_pending_review_needs_chat_and_administration(shared, tmp_path):
    home = tmp_path / "home"
    record = _stage(home, {"action": "create", "name": "door-demo", "content": SKILL_MD})
    params = {"id": record["id"], "profile": "default"}
    assert not call(A, PENDING + "list")["result"]["pending"]
    assert not call(B, PENDING + "list")["result"]["pending"]
    assert "error" in call(B, PENDING + "approve", **params, admin=True)
    assert "error" in call(B, PENDING + "reject", **params, admin=True)
    with bind_persona_turn_agent(_agent(chat_session_id=shared[0], turn_id="first")):
        review_changes.record_staged(record["id"], ["door-demo"], "create")
    [visible] = call(A, PENDING + "list")["result"]["pending"]
    assert visible["id"] == record["id"]
    assert call(B, PENDING + "list")["result"] == {"pending": [], "count": 0, "profiles_scanned": []}
    assert not call(B, CHANGES)["result"]["staged"]
    for account in (B, A):
        for action in ("approve", "reject"):
            assert "error" in call(account, PENDING + action, **params)
            assert call(None, PENDING + "list")["result"]["pending"] == [visible]
            assert not (home / "skills/door-demo/SKILL.md").exists()
    assert call(None, PENDING + "reject", **params)["result"]["rejected"]


def test_applied_review_is_filtered_before_limit(shared, tmp_path):
    from tools import skill_ledger

    for i, session in enumerate(shared[:2]):
        _patch_skill(tmp_path / "home", "before", f"private-{i}")
        entry = skill_ledger.list_entries()[0]
        review_changes._append_change_row({"kind": "applied", "ledger_entries": [entry["id"]],
                                          "turn": {"chat_session_id": session, "turn_id": str(i)}})
    for i, account in enumerate((A, B)):
        answer = call(account, CHANGES, skill="git", limit=1)["result"]
        [change] = answer["changes"]
        assert f"private-{i}" in change["diff"] and not answer["truncated"]
        assert f"private-{1-i}" not in str(answer)


def test_shared_root_never_grants_another_chats_evidence(shared, membership, tmp_path):
    root, rights = membership
    rights.add("publish")
    patch(shared[0])
    first, last = root / "first/AGENTS.md", root / "last/AGENTS.md"
    context("mine", shared[0], [first], project.INSTANCE)
    context("other", shared[1], [last], project.INSTANCE)
    [mine] = [item for item in rows(A) if item["kind"] == "context_file"]
    credential = tmp_path / "bound.json"
    value = json.loads(credential.read_text(encoding="utf8"))
    value["client_scope"] = B
    credential.write_text(json.dumps(value), encoding="utf8")
    [other] = rows(B)
    assert other["handle"] == mine["handle"] and other["writable"]
    assert "error" in call(B, GET, **address(mine))
    assert "error" in call(B, WRITE, **address(mine), text="wrong")
    assert first.read_bytes() == last.read_bytes() == b"hello"


def test_save_rechecks_bytes_even_if_file_stats_are_unchanged(shared, membership):
    root, rights = membership
    rights.add("publish")
    path = root / "first/AGENTS.md"
    context("mine", shared[0], [path], project.INSTANCE)
    [mine] = rows(A)
    stamp = path.stat().st_mtime_ns
    path.write_bytes(b"other")
    os.utime(path, ns=(stamp, stamp))
    assert "error" in call(A, WRITE, **address(mine), text="wrong")
    assert path.read_bytes() == b"other"


def test_no_virtual_authority_from_console_tier(shared):
    for method, verb in (("virtual", "tree"), ("virtual.write", "patch")):
        reply = call(A, "runtime.agent.files." + method, verb=verb, args={})
        assert reply["error"]["data"]["reason"] == "not_found", reply


def test_unverified_permission_denies_even_with_credential(membership, monkeypatch):
    monkeypatch.setattr(realm_membership, "_request_json", lambda *a, **kw: (200, {"allowed": "false"}))
    result = call(A, "runtime.agent.files.tree", persona_instance_id=project.INSTANCE)
    assert result["result"]["entries"] == []


def test_bound_credential_missing_or_wrong_scope_never_authorizes(shared, membership, tmp_path):
    credential = tmp_path / "bound.json"
    value = json.loads(credential.read_text(encoding="utf8"))
    target = {"persona_instance_id": project.INSTANCE}
    for scope in (None, B):
        value["client_scope"] = scope
        credential.write_text(json.dumps(value), encoding="utf8")
        assert call(A, "runtime.agent.files.tree", **target)["result"]["entries"] == []
        assert call(None, "runtime.agent.files.tree", **target)["result"]["entries"]


def test_catalog_requires_visible_context_and_valid_bytes(shared):
    prompt_observability.persist_prompt_observability_context({
        "session_id": shared[0], "persona_instance_id": "personainst_builder", "context_id": "private",
        "accessible_skills": [{"name": "private-skill"}],
    })
    row = call(A, "runtime.prompt_context.show", context_id="private")["result"]
    digest = row["accessible_skills_ref"]
    method = "runtime.skills.catalog"
    assert call(A, method, content_hash=digest)["result"]["skills"] == [{"name": "private-skill"}]
    assert not call(B, method, content_hash=digest)["result"]["found"]
    path = prompt_observability.prompt_observability_catalogs_dir() / f"{digest}.json"
    path.write_bytes(b"[]")
    assert not call(A, method, content_hash=digest)["result"]["found"]


def test_the_signed_in_desktop_reads_a_chats_evidence_as_its_account(shared):
    """This computer's console is the operator by its connection; naming an account, a chat's evidence answers by
    that account (revision 24), and only the console naming none reads every chat's.

    MUTATION (``agent_section.prompt_observability_for_instance``): give the operator's connection the operator's section and the
    desktop signed in as B reads A's context.
    MUTATION (``console_operations.skills_catalog``): materialize for the connection and B reads A's catalog."""
    a, _, _ = shared

    def desktop(account, method, **params):
        request = dict(jsonrpc="2.0", id=1, method=method, params=dict(params, client_scope=account))
        return serve_rpc.handle_request(request, RpcContext(caller=LOCAL_CONSOLE))

    prompt_observability.persist_prompt_observability_context({
        "session_id": a, "persona_instance_id": "personainst_builder", "context_id": "private",
        "accessible_skills": [{"name": "private-skill"}],
    })
    agent = "runtime.prompt_observability.agent"
    assert "private" in str(desktop(A, agent, instance_id="personainst_builder"))
    refused = desktop(B, agent, instance_id="personainst_builder")
    assert a not in str(refused) and "private" not in str(refused), refused
    digest = desktop(A, "runtime.prompt_context.show", context_id="private")["result"]["accessible_skills_ref"]
    catalog = "runtime.skills.catalog"
    assert desktop(A, catalog, content_hash=digest)["result"]["skills"] == [{"name": "private-skill"}]
    assert desktop(B, catalog, content_hash=digest)["result"] == {"hash": digest, "found": False, "skills": []}


def test_unattributed_and_unrelated_profile_files_are_never_remote(shared, tmp_path):
    soul = tmp_path / "home/SOUL.md"
    soul.write_bytes(b"operator")
    impostor = tmp_path / "SOUL.md"
    impostor.write_bytes(b"different")
    context("untagged", shared[2], [soul])
    context("unrelated", shared[0], [impostor])
    assert len(rows(None)) == 2
    assert not rows(A) and not rows(B)
    for row in rows(None):
        assert "error" in call(A, GET, **address(row))
        assert "error" in call(A, WRITE, **address(row), text="denied")


def test_no_review_attribution_means_local_only(shared, tmp_path):
    _patch_skill(tmp_path / "home", "old", "operator-only")
    assert call(None, CHANGES, skill="git")["result"]["changes"]
    for account in (A, B):
        assert call(account, CHANGES, skill="git")["result"] == {
            "changes": [], "staged": [], "profiles_scanned": [], "truncated": False,
        }

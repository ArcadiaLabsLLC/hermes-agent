"""End-to-end sensitive file authority through the dispatcher and real chat, prompt and skill stores."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agent_runtime import chat_media, prompt_observability
from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.turn_run.operator_turn_agent import build_turn_state
from agent_runtime.turn_run.operator_turn_policy import OperatorTurn
from agent_runtime.turn_run.profile_runner.models import AgentRunRequest
from agent_runtime.chat_media import digests
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_DEVICE, LOCAL_CONSOLE, AgentPersona, RpcCaller
from hermes_cli.profiles import get_profile_dir
from persistence.conversation.sessions import NewSession
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime import test_agent_files as project
from tests.agent_runtime.chat_seed import fixture
from tests.agent_runtime.chat_seed import old_prompt_row

A, B = "a" * 64, "b" * 64
INDEX, GET, WRITE = "runtime.media.index", "runtime.media.get", "runtime.media.context_file.write"
BODY = "--- a\n+++ b\n+private patch\n"


def call(account, method, **params):
    context = RpcContext() if account is None else RpcContext(caller=RpcCaller(
        kind=CALLER_DEVICE, device_id=account, device_tier="console"))
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method=method, params=params), context)


@pytest.fixture
def shared(tmp_path, monkeypatch):
    import hermes_constants

    FRAMES.clear()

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


#: Which files an agent of a chat loads, told by a test that is about the rules below that answer.
FRAMES = []


def context(session, files, instance="personainst_builder"):
    FRAMES.append(dict(session_id=session, persona_instance_id=instance, profile="default",
                       context_files=[{"path": str(path), "included": True} for path in files]))


@pytest.fixture
def told(monkeypatch):
    monkeypatch.setattr(prompt_observability, "live_context_frames", lambda reader, readable: list(FRAMES))


def agents_chat(tmp_path, instance, persona, account, profile="default"):
    """A chat of *account* with that agent, its persona saved."""
    chat = f"persona_chat_{instance}_123456abcdef"
    AgentStore().save(AgentPersona(id=persona, display_name=persona, role=persona, hermes_profile=profile))
    with closing(open_test_store(tmp_path / "home/state.db")) as db:
        db.sessions.create(NewSession(session_id=chat, source="agent_runtime_persona_chat"))
        session_store(db).sessions.patch_model_config(chat, {"client_scope": account})
    return chat


def patch(session, body=BODY):
    answer = chat_media.record_patch_diff({"diff": body}, root_session_id=session)
    return Path(answer["patch_artifact"])


def test_restart_keeps_only_the_captured_root(shared, monkeypatch):
    a, b, _ = shared
    request = AgentRunRequest(profile=None, root_chat_session_id=a, session_id=b)
    turn = OperatorTurn(None, None, request)
    build_turn_state(turn)
    finish = turn.turn_state["tool_complete_callback"]
    finish("id", "patch", {}, json.dumps({"diff": BODY, "root_session_id": b}), root_session_id=b)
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
    monkeypatch.setattr(chat_media.patch_diff_artifacts, "_utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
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


def test_a_saved_capture_is_read_by_its_chats_account_alone(shared):
    a, _, _ = shared
    old_prompt_row(dict(context_id="private", session_id=a, persona_instance_id="personainst_builder"))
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


def test_membership_read_write_and_revocation(shared, membership, told):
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
    context(shared[0], [file], project.INSTANCE)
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


def test_equal_content_is_not_a_write_address(shared, membership, told):
    root, rights = membership
    rights.add("publish")
    first, last = root / "first/AGENTS.md", root / "last/AGENTS.md"
    context(shared[0], [first, last], project.INSTANCE)
    one, two = rows(A)
    assert one["handle"] == two["handle"] and one["resource_id"] != two["resource_id"]
    assert "error" in call(A, WRITE, handle=one["handle"], text="ambiguous")
    assert "error" in call(A, WRITE, **address(two), text="wrong", client_scope=B)
    assert "result" in call(A, WRITE, **address(two), text="updated")
    assert "error" in call(A, WRITE, **address(two), text="stale")
    assert first.read_bytes() == b"hello" and last.read_bytes() == b"updated"


def test_shared_root_never_grants_another_chats_evidence(shared, membership, told, tmp_path):
    root, rights = membership
    rights.add("publish")
    patch(shared[0])
    first, last = root / "first/AGENTS.md", root / "last/AGENTS.md"
    context(shared[0], [first], project.INSTANCE)
    context(shared[1], [last], project.INSTANCE)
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


def test_save_rechecks_bytes_even_if_file_stats_are_unchanged(shared, membership, told):
    root, rights = membership
    rights.add("publish")
    path = root / "first/AGENTS.md"
    context(shared[0], [path], project.INSTANCE)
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


def _folders_refused(account):
    """For the Files card of an agent on another device: why it was refused, told as for an agent nobody has."""
    def ask(agent):
        error = call(account, "runtime.agent.files.tree", persona_instance_id=agent)["error"]
        return json.loads(json.dumps(error).replace(agent, "<the id asked>"))

    refused = ask(project.INSTANCE)
    if refused["data"]["reason"] == "instance_not_found":
        # MUTATION (``agent_tree.agent_roots``): answer a reason of its own and a stranger learns the agent exists.
        assert refused == ask("personainst_nobody")
    return refused["data"]["reason"]


def test_folders_nobody_may_show_are_refused_and_never_called_none(membership, monkeypatch):
    monkeypatch.setattr(realm_membership, "_request_json", lambda *a, **kw: (200, {"allowed": "false"}))
    assert _folders_refused(A) == "instance_not_found"

    def unreachable(*a, **kw):
        raise RealmSyncError("sync_remote_unreachable", "down", retryable=True)

    monkeypatch.setattr(realm_membership, "_request_json", unreachable)
    # MUTATION (``agent_tree.agent_roots``): drop the UNKNOWN arm and a member reads that the agent has no folders.
    assert _folders_refused(A) == "membership_unavailable"


def test_bound_credential_missing_or_wrong_scope_never_authorizes(shared, membership, tmp_path):
    credential = tmp_path / "bound.json"
    value = json.loads(credential.read_text(encoding="utf8"))
    target = {"persona_instance_id": project.INSTANCE}
    for scope in (None, B):
        value["client_scope"] = scope
        credential.write_text(json.dumps(value), encoding="utf8")
        assert _folders_refused(A) == "instance_not_found"
        assert call(None, "runtime.agent.files.tree", **target)["result"]["entries"]


def test_an_agents_prompt_and_skills_are_read_live_by_whoever_may_read_the_chat(shared, tmp_path):
    """Nothing stores a prompt: the read builds it, for one chat with that agent, under that chat's own access.

    MUTATION (``agent_section.prompt_observability_for_instance``): skip ``reader.admits`` and B reads A's chat; skip
    the agent's check and the builder answers for the reviewer's chat; answer the whole section and a device counts the
    install's catalogs. MUTATION (``instance_history._newest_chats``): drop the owner and the stranger's newest chat is B's.
    MUTATION (``own_chats_skills_catalog``): build every agent and the stranger reads the skill lists."""
    a, b, _ = shared
    store, stranger, other = PersonaInstanceStore(), "c" * 64, "persona_chat_personainst_reviewer_123456abcdef"
    AgentStore().save(AgentPersona(id="builder", display_name="Builder", role="builder"))
    store.write(replace(store.get("personainst_builder"), id="personainst_reviewer", default_chat_session_id=other))
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.sessions.create(NewSession(session_id=other, source="agent_runtime_persona_chat"))
        session_store(db).sessions.patch_model_config(other, {"client_scope": A})
        session_store(db).sessions.patch_model_config(b, {  # as the session owner stamps one
            "client_scope": B, "persona_id": "builder", "persona_instance_id": "personainst_builder", "mission_chat_root_id": b})

    def console(account, method, **params):  # this computer's own, naming an account: it answers as that account
        return serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method=method, params=dict(params, client_scope=account)),
                                        RpcContext(caller=LOCAL_CONSOLE))

    def shown(account, chat=None, ask=call):
        named = {} if chat is None else {"session_id": chat}
        answer = ask(account, "runtime.prompt_observability.agent", instance_id="personainst_builder", **named)["result"]
        if not answer["found"]:
            assert answer == {"found": False, "instance_id": "personainst_builder"}
            return None
        [row] = answer["chat_contexts"]
        assert account is None or set(answer) == {"found", "instance_id", "chat_contexts"}
        return row

    for ask in (call, console):
        assert shown(A, ask=ask)["session_id"] == shown(A, a, ask)["session_id"] == a
        assert shown(B, ask=ask)["session_id"] == b
        assert [shown(*asked, ask) for asked in ((B, a), (A, b), (A, other), (A, "no such chat"), (stranger, None))] == [None] * 5
    row = shown(None, a)
    assert row["session_id"] == a and shown(None, b)["session_id"] == b and shown(None, other) is None
    assert "Shared message 43" in str(row["chat_history_context"]) and shown(A)["prompt_layers"] == row["prompt_layers"]

    digest = shown(A)["available_skills_ref"]
    for ask in (call, console):
        found = {account: ask(account, "runtime.skills.catalog", content_hash=digest)["result"]["found"]
                 for account in (A, stranger)}
        assert found == {A: True, stranger: False}


def test_an_account_put_out_of_the_workspace_reads_its_agents_prompt_and_skills_no_more(shared, membership, tmp_path):
    """Its own chat with the agent is not enough. MUTATION (``console_operations.skills_catalog``): call every agent
    readable and the skill list still answers."""
    _root, rights = membership
    chat = agents_chat(tmp_path, project.INSTANCE, "dev", A)

    def read():
        return call(A, "runtime.prompt_observability.agent", instance_id=project.INSTANCE, session_id=chat)["result"]

    digest = read()["chat_contexts"][0]["available_skills_ref"]
    assert call(A, "runtime.skills.catalog", content_hash=digest)["result"]["found"]
    rights.clear()
    assert read() == {"found": False, "instance_id": project.INSTANCE}
    assert not call(A, "runtime.skills.catalog", content_hash=digest)["result"]["found"]


def test_an_agents_own_files_are_found_live_and_open_and_save_as_its_chat_allows(shared, membership, tmp_path):
    """Nothing stores what a turn loaded: the agent's SOUL.md and its folder's AGENTS.md are what its next turn takes.

    MUTATION (``agent_files.live_context_frames``): drop ``readable`` and the account put out of the workspace still
    opens SOUL.md. MUTATION (``agent_section``): build the row without ``workspace_files`` and Details never names the
    AGENTS.md."""
    root, rights = membership
    soul, rules = get_profile_dir("dev") / "SOUL.md", root / "AGENTS.md"
    soul.parent.mkdir(parents=True)
    soul.write_bytes(b"be kind")
    rules.write_bytes(b"run the tests")
    agents_chat(tmp_path, project.INSTANCE, "dev", A, profile="dev")

    def found(account):
        return {row["reference"]: row for row in rows(account)}

    assert {path: row["writable"] for path, row in found(None).items()} == {str(soul): True, str(rules): True}
    assert {path: row["writable"] for path, row in found(A).items()} == {str(soul): False, str(rules): False}
    assert not rows(B)
    own = found(A)
    assert set(own) == {str(soul), str(rules)} and not rows(B)
    for path, row in own.items():
        assert base64.b64decode(call(A, GET, **address(row))["result"]["data"]) == Path(path).read_bytes()
        assert "error" in call(B, GET, **address(row))
        assert "error" in call(A, WRITE, **address(row), text="no")

    [prompt] = call(A, "runtime.prompt_observability.agent", instance_id=project.INSTANCE)["result"]["chat_contexts"]
    [listed] = [row for row in prompt["context_files"] if row["path"] == str(rules)]
    assert listed["prompt_included"] and listed["prompt_chars"] > len(b"run the tests") and "preview" not in listed
    assert [row["file"] for row in prompt["workspace_context_receipt"]["slots"] if row["included"]] == ["AGENTS.md"]
    assert [row["source_path"] for row in prompt["prompt_layers"] if row["kind"] == "workspace_context"] == [str(rules)]

    rights.add("publish")
    assert "result" in call(A, WRITE, **address(own[str(rules)]), text="run them all")
    assert "error" in call(A, WRITE, **address(own[str(soul)]), text="no")
    assert rules.read_bytes() == b"run them all" and soul.read_bytes() == b"be kind"
    rights.clear()
    assert not rows(A) and "error" in call(A, GET, **address(own[str(soul)]))


def test_unattributed_and_unrelated_profile_files_are_never_remote(shared, told, tmp_path):
    soul = tmp_path / "home/SOUL.md"
    soul.write_bytes(b"operator")
    impostor = tmp_path / "SOUL.md"
    impostor.write_bytes(b"different")
    context(shared[2], [soul])
    context(shared[0], [impostor])
    assert len(rows(None)) == 2
    assert not rows(A) and not rows(B)
    for row in rows(None):
        assert "error" in call(A, GET, **address(row))
        assert "error" in call(A, WRITE, **address(row), text="denied")


def test_two_chats_of_one_agent_each_show_their_own_tools(shared, tmp_path):
    """What read only takes away is what the agent has in its other chat and not in this one, to the name."""
    from agent_runtime.chat_tools import ChatToolPermissionStore

    a, foreign, second = shared
    store, other = PersonaInstanceStore(), "persona_chat_personainst_reviewer_123456abcdef"
    AgentStore().save(AgentPersona(id="builder", display_name="Builder", role="builder"))
    store.write(replace(store.get("personainst_builder"), id="personainst_reviewer", default_chat_session_id=other))
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.sessions.create(NewSession(session_id=other, source="agent_runtime_persona_chat"))
        session_store(db).sessions.patch_model_config(other, {"client_scope": A})
        for chat, account in ((second, A), (foreign, B)):  # as the session owner stamps one
            session_store(db).sessions.patch_model_config(chat, {
                "client_scope": account, "persona_id": "builder", "persona_instance_id": "personainst_builder",
                "mission_chat_root_id": chat})
    ChatToolPermissionStore().set(persona_id="builder", session_id=second, mode="read_only", reason="test")

    def detail(chat, account=A):
        named = {} if chat is None else {"session_id": chat}
        reply = call(account, "runtime.persona.instance.detail", instance_id="personainst_builder", **named)
        return reply["result"] if "result" in reply else reply["error"]["data"]

    main, looks = detail(a), detail(second)
    for shown, chat, mode in ((main, a, "unbounded"), (looks, second, "read_only"), (detail(None), a, "unbounded")):
        assert (shown["turn_tool_context"]["session_id"], shown["permission_state"]["mode"]) == (chat, mode)
        assert shown["blocked_tools"] == shown["tool_resolution"]["blocked_tools"] == shown["permission_state"]["blocked_tools"]

    def split(blocked):
        level = {name for name, reason in blocked.items() if reason == "permission_mode"}
        return level, set(blocked) - level

    had, has = ({*shown["eager"], *shown["deferred"]} for shown in (
        main["turn_tool_context"]["tool_surface"], looks["turn_tool_context"]["tool_surface"]))
    surfaces = [shown["turn_tool_context"]["tool_surface"] for shown in (main, looks)]
    kept_off = [split({name: row["reason"] for name, row in shown["blocked"].items()}) for shown in surfaces]
    assert has and had - has and kept_off == [(set(), kept_off[0][1]), (had - has, kept_off[0][1])]
    assert list(surfaces[0]["unavailable"]) == list(surfaces[1]["unavailable"])
    listed = [split({row["name"]: row["reason"] for row in shown["blocked_tools"]}) for shown in (main, looks)]
    had, has = (set(shown["tool_resolution"]["final_model_tools"]) for shown in (main, looks))
    assert listed == [(set(), listed[0][1]), (had - has, listed[0][1])]

    refused = {"ok": False, "reason": "chat_unavailable", "instance_id": "personainst_builder"}
    assert [detail(*asked) for asked in ((other,), (foreign,), ("no such chat",), (a, "c" * 64))] == [refused] * 4

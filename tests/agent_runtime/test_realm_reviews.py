"""Revision 14 reviewed writes and history through the registered methods."""


from tests._downstream.load_wait import wait_for
from tests.agent_runtime.realm_reviews import call, reviewed
from tests.agent_runtime.test_realm_sync import _realm_with_remote


def scope(realm):
    return reviewed("runtime.realm.sync.status", {"realm_id": realm.id})


def result(reply):
    assert "result" in reply, reply
    return reply["result"]


def test_status_pull_and_read_again(tmp_path):
    realm, repo = _realm_with_remote(tmp_path)
    p = scope(realm)
    status = result(call("sync.status", **p))
    assert status["last_pull_outcome"]["state"] == "unknown"
    assert status["sync_revision"] == result(call("sync.status", **p))["sync_revision"]
    p["expected_sync_revision"] = status["sync_revision"]
    preview = result(call("sync.pull", dry_run=True, **p))
    assert not preview["taken"]
    taken = result(call("sync.pull", dry_run=False, **p))
    assert taken["taken"]
    after = result(call("sync.status", **scope(realm)))
    assert after["last_pull_outcome"] == taken["last_pull_outcome"]
    assert after["last_pull_outcome"]["state"] == "taken"


def test_stale_selection_guard(tmp_path):
    realm, repo = _realm_with_remote(tmp_path)
    p = scope(realm)
    show = result(call("agents.show", **p))
    write = dict(p, expected_selection_revision=show["selection_revision"], dry_run=False)
    assert result(call("agents.set", **write, none=True))["saved"]
    assert call("agents.set", **write, workspace=True)["error"]["data"]["reason"] == "stale_revision"
    assert result(call("agents.show", **p))["mode"] == "selected"
    assert call("agents.set", **p, workspace=True, dry_run=False)["error"]["code"] == -32602


def test_read_requires_install_and_membership(tmp_path):
    realm, repo = _realm_with_remote(tmp_path)
    p = scope(realm)
    assert call("sync.status", **dict(p, install_id="wrong"))["error"]["data"]["reason"] == "installation_changed"
    del p["workspace_id"]
    assert call("sync.history", **p)["error"]["code"] == -32602


def test_history_walk_cannot_switch_tips_or_scope(tmp_path):
    from tests.agent_runtime.test_realm_sync import _git_in
    from agent_runtime.store import WorkspaceStore

    realm, repo = _realm_with_remote(tmp_path)
    ws = WorkspaceStore().create(name="Office", realm_id=realm.id)
    path = repo / "realms" / realm.id / "skills" / "example" / "SKILL.md"
    path.parent.mkdir(parents=True)
    for i in range(3):
        path.write_text(str(i))
        _git_in(repo, "add", ".")
        _git_in(repo, "commit", "-m", str(i))
    p = scope(realm)
    page = result(call("sync.history", **p, limit=1))
    assert len(page["history"]) == 1 and not page["complete"]
    assert page["local_head"] == page["history"][0]["sha"]
    assert page["tracking"] == "cached" and page["upstream_head"] is None
    more = dict(p, limit=1, cursor=page["next_cursor"])
    assert result(call("sync.history", **more))["history"] != page["history"]
    for limit in [0, 101, True, "2"]:
        assert call("sync.history", **p, limit=limit)["error"]["data"]["reason"] == "invalid_limit"
    other = dict(more, workspace_id=ws.id)
    assert call("sync.history", **other)["error"]["data"]["reason"] == "invalid_cursor"
    _git_in(repo, "commit", "--allow-empty", "-m", "moved")
    assert call("sync.history", **more)["error"]["data"]["reason"] == "stale_revision"


def test_dry_run_isolates_live_git_and_skill(tmp_path):
    from tests.agent_runtime.test_realm_sync import _git_in
    from agent_runtime.realm_kit import tree_digest
    from agent_runtime.realm_sync import pull_realm_sync

    realm, repo = _realm_with_remote(tmp_path)
    skill = repo / "realms" / realm.id / "skills" / "example" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("live")
    _git_in(repo, "add", ".")
    _git_in(repo, "commit", "-m", "publish")
    _git_in(repo, "push")
    peer = tmp_path / "peer"
    _git_in(tmp_path, "-c", "core.longpaths=true", "clone", str(tmp_path / "origin.git"), str(peer))
    (peer / skill.relative_to(repo)).write_text("incoming")
    _git_in(peer, "-c", "user.name=peer", "-c", "user.email=peer@localhost", "commit", "-am", "incoming skill")
    _git_in(peer, "push")
    before = tree_digest(repo)
    pull_realm_sync(realm.id, dry_run=True)
    assert skill.read_text() == "live"
    assert tree_digest(repo) == before


def test_unpublished_workspace_agrees_with_status_and_cache(tmp_path):
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.realm_kit import read_realm_sync_sidecar
    from agent_runtime.realm_sync import publish_realm_sync

    realm, repo = _realm_with_remote(tmp_path)
    realm = RealmStore().bind_server(realm.id, "srv_team")
    ws = WorkspaceStore().create(name="Team", realm_id=realm.id)
    p = scope(realm)

    def check(state, waiting):
        current = result(call("sync.status", **p))
        cached = read_realm_sync_sidecar(realm.id)
        assert current["workspace_statuses"] == cached["workspace_statuses"] == [{"state": state, "workspace_id": ws.id}]
        assert current["unpublished_changes"] is waiting

    check("never_published", False)
    publish_realm_sync(realm.id)
    check("published", False)
    WorkspaceStore().rename(ws.id, "Changed")
    check("unpublished", True)


def _compete(name, params, tmp_path):
    """Independent interpreters inherit only the test installation. Release both at the same barrier."""
    import json
    import subprocess
    import sys

    program = """
import json, sys, time
from pathlib import Path
from tests.agent_runtime.realm_reviews import call
Path(sys.argv[1]).touch()
while not Path(sys.argv[2]).exists():
    time.sleep(.02)
reply = call(sys.argv[3], **json.loads(sys.argv[4]))
print(reply.get("error", {}).get("data", {}).get("reason", "ok" if "result" in reply else "failed"))
"""
    ready = [tmp_path / f"ready{i}" for i in range(2)]
    go = tmp_path / "write"
    children = [subprocess.Popen([sys.executable, "-c", program, str(path), str(go), name, json.dumps(params)],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for path in ready]
    try:
        def both_ready() -> bool:
            assert all(c.poll() is None for c in children), "a writer exited before it was ready"
            return all(p.exists() for p in ready)

        wait_for(both_ready, 40, interval=.02, what="both writers ready")
        go.touch()
        answers = []
        for c in children:
            stdout, stderr = c.communicate(timeout=60)
            assert c.returncode == 0, stderr
            answers.append(stdout.strip().splitlines()[-1])
        return sorted(answers)
    finally:
        for c in children:
            if c.poll() is None:
                c.kill()
                c.wait()


def test_two_process_selection_has_one_winner(tmp_path):
    realm, _ = _realm_with_remote(tmp_path)
    p = scope(realm)
    revision = result(call("agents.show", **p))["selection_revision"]
    write = dict(p, expected_selection_revision=revision, dry_run=False, none=True)
    assert _compete("agents.set", write, tmp_path) == ["ok", "stale_revision"]


def test_held_item_overwrite_race(tmp_path, monkeypatch):
    from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
    from agent_runtime.store import WorkspaceStore
    from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team, _shared_workspace

    team = _Team(tmp_path, monkeypatch)
    realm, ws = _shared_workspace(team, members=("bob",))
    WorkspaceStore().rename(ws.id, "Team")
    publish_realm_sync(realm.id)
    team.be("bob")
    WorkspaceStore().rename(ws.id, "Mine")
    pull_realm_sync(realm.id)
    p = dict(scope(realm), workspace_id=ws.id)
    hold, = result(call("sync.status", **p))["holds"]["items"]
    assert hold["hold_revision"]
    write = dict(p, family="record", key=hold["key"], take="remote", yes=True, dry_run=False,
                 expected_hold_revision=hold["hold_revision"])
    WorkspaceStore().rename(ws.id, "Newer")
    assert call("sync.resolve", **write)["error"]["data"]["reason"] == "row_changed"
    assert WorkspaceStore().get(ws.id).name == "Newer"
    assert result(call("sync.status", **p))["holds"]["items"][0]["hold_revision"] is None
    pull_realm_sync(realm.id)
    fresh, = result(call("sync.status", **p))["holds"]["items"]
    write["expected_hold_revision"] = fresh["hold_revision"]
    assert _compete("sync.resolve", write, tmp_path) == ["ok", "row_changed"]
    assert WorkspaceStore().get(ws.id).name == "Team"


def test_publish_review_stale_source_and_revert_exact_version(tmp_path):
    from agent_runtime.store import WorkspaceStore

    realm, repo = _realm_with_remote(tmp_path)
    ws = WorkspaceStore().create(name="Office", realm_id=realm.id)
    p = scope(realm)
    rev = result(call("sync.status", **p))["sync_revision"]
    publish = dict(p, expected_sync_revision=rev, yes=True)
    assert result(call("sync.publish", **publish, dry_run=True))["publication"] == "preview"
    published = result(call("sync.publish", **publish, dry_run=False))
    assert published["publication"] == "pushed"
    sha = result(call("sync.history", **p))["local_head"]
    assert sha == published["commit_sha"]
    WorkspaceStore().rename(ws.id, "Changed")
    assert call("sync.publish", **publish, dry_run=False)["error"]["data"]["reason"] == "stale_revision"
    revision = result(call("sync.status", **p))["sync_revision"]
    revert = dict(p, expected_sync_revision=revision, dry_run=True)
    for options in [dict(to=sha), dict(all=True, to="HEAD"), dict(all=True, items=[])]:
        assert call("sync.revert", **revert, **options)["error"]["code"] == -32602
    assert result(call("sync.revert", **revert, all=True, to=sha))["to"] == sha


def test_identity_references_are_exact_and_missing_rows_are_preserved(tmp_path, persisted_persona_samples):
    from agent_runtime.store import RealmStore

    realm, _ = _realm_with_remote(tmp_path)
    RealmStore().set_agent_selection(realm.id, mode="selected", selection=["missing"])
    p = scope(realm)
    show = result(call("agents.show", **p))
    definition = next(row for row in show["definitions"] if row["subject"] is not None)
    ref = dict(subject=definition["subject"], expected_profile_revision=definition["profile_revision"])
    write = dict(p, expected_selection_revision=show["selection_revision"], dry_run=True)
    old = dict(ref, expected_profile_revision="stale")
    assert call("agents.set", **write, agents=[old])["error"]["data"]["reason"] == "stale_profile_revision"
    wrong = dict(ref, subject=dict(ref["subject"], kind="instance"))
    assert call("agents.set", **write, agents=[wrong])["error"]["data"]["reason"] == "target_mismatch"
    assert call("agents.set", **write, agents=[ref, ref])["error"]["code"] == -32602
    preserved = result(call("agents.set", **write, agents=[ref, dict(persona_id="missing", missing=True)]))
    assert preserved["missing"] == ["missing"] and not preserved["saved"]
    assert preserved["selection_revision"] == show["selection_revision"]


def test_adoption_identity_survives_team_time_and_changes_on_rejoin(tmp_path):
    from datetime import timedelta
    from agent_runtime.realms.rekey.realm_rekey_journal import bind_rekey_owner
    from agent_runtime.store import RealmStore

    realm, repo = _realm_with_remote(tmp_path)
    realm = RealmStore().bind_server(realm.id, "server")
    bind_rekey_owner(realm, None)
    p = scope(realm)
    realm.created_at -= timedelta(days=1)
    RealmStore().save(realm)
    assert scope(realm) == p
    bind_rekey_owner(realm, None)
    assert call("sync.history", **p)["error"]["data"]["reason"] == "stale_revision"


def test_receipt_survives_publish_and_refuses_corruption(tmp_path):
    from agent_runtime.realm_sync import pull_realm_sync, publish_realm_sync
    from agent_runtime.realm_kit import state_path

    realm, _ = _realm_with_remote(tmp_path)
    p = scope(realm)
    first = pull_realm_sync(realm.id)["last_pull_outcome"]
    publish_realm_sync(realm.id)
    assert result(call("sync.status", **p))["last_pull_outcome"] == first
    second = pull_realm_sync(realm.id)["last_pull_outcome"]
    assert second["sequence"] == first["sequence"] + 1
    state_path(realm.id, "pull").write_bytes(b"{}")
    assert result(call("sync.status", **p))["last_pull_outcome"]["state"] == "unavailable"

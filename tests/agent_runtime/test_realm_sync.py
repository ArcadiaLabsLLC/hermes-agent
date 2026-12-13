import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from hermes_constants import get_hermes_home
from agent_runtime.install_roots import get_shared_skills_dir

from agent_runtime.install_roots import paths as runtime_paths
from agent_runtime.realms import realm_sync_root, realm_sync_clone_dir
from agent_runtime.store import realm_path
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.store import EventLog
from agent_runtime.realms import (
    publish_realm_sync,
    pull_realm_sync,
    read_realm_sync_sidecar,
    realm_sync_sidecar_path,
    RealmSyncError,
    resolve_realm_sync_artifacts,
)
from agent_runtime.realms.sync.realm_sync.git_plumbing import _git_clone, _sync_git_stdout
from agent_runtime.realms.sync.realm_sync import realm_sync_status
from agent_runtime.skills import HARNESS_SKILLS, harness_skill_hash_mismatches, install_harness_skills
from agent_runtime.store import RealmStore, WorkspaceStore

from tests.agent_runtime._harness_cli import run_harness_in_process


def _run_harness(*args: str) -> subprocess.CompletedProcess:
    # In-process since the hermes-suite-perf Stage 6 conversion: every call
    # site here asserts verb behavior (envelope, exit code, store effect),
    # not the process boundary, and the real child cost ~3 s of interpreter
    # boot per call across 25 sites. See tests/agent_runtime/_harness_cli.py
    # for the seam (production dispatch_argv) and what it does NOT prove.
    return run_harness_in_process(*args)


def _realm_with_repo(tmp_path: Path, name: str = "Sync Realm"):
    # Server-less (server_id=None) — Stage 43 keeps local realms on the allow
    # stub; server-bound realms now fail closed without a brokered credential.
    realm = RealmStore().create(name=name)
    repo = tmp_path / "realm-sync-repo"
    subprocess.run(["git", "-C", str(tmp_path), "init", "realm-sync-repo"], check=True, capture_output=True, text=True)
    realm.sync_manifest_ref = str(repo)
    realm = RealmStore().save(realm)
    return realm, repo


def _git_in(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _realm_with_remote(tmp_path: Path, name: str = "Remote Realm"):
    """Server-less realm whose sync repo tracks a local bare upstream, so pull
    --ff-only and push both exercise the real remote paths."""
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True, text=True)
    realm, repo = _realm_with_repo(tmp_path, name=name)
    _git_in(repo, "config", "user.email", "realm-sync-test@localhost")
    _git_in(repo, "config", "user.name", "Realm Sync Test")
    _git_in(repo, "commit", "--allow-empty", "-m", "init")
    _git_in(repo, "remote", "add", "origin", str(bare))
    _git_in(repo, "push", "-u", "origin", "HEAD")
    return realm, repo


def _test_credential(realm_id: str = "realm_test", *, expires_at: str = "2999-01-01T00:00:00Z"):
    from agent_runtime.realms import RealmSyncCredential

    return RealmSyncCredential.parse(
        {
            "schema_version": 1,
            "realm_id": realm_id,
            "api_base": "https://api.test.invalid/api",
            "api_token": "etk_test_api_token_000000",
            "git_url": "https://git.test.invalid/realm-sync/test.git",
            "git_authorization": "Bearer forgejo_sekret_value_1234567890",
            "expires_at": expires_at,
        }
    )


def test_harness_runtime_model_is_hash_tracked():
    assert "harness-runtime-model" in HARNESS_SKILLS
    personas = {persona.id: persona for persona in ensure_persisted_personas(load_agent_runtime_config())}
    assert "local/harness-runtime-model" in personas["neko_supervisor"].skills


def test_publish_dry_run_is_allowlisted_and_excludes_state(isolate_agent_runtime_root, tmp_path):
    (isolate_agent_runtime_root / "blueprints").mkdir(parents=True)
    (isolate_agent_runtime_root / "blueprints" / "already-git-tracked.yaml").write_text("id: bp\n", encoding="utf-8")
    (isolate_agent_runtime_root / "state.db").write_text("do not sync\n", encoding="utf-8")

    realm, _repo = _realm_with_repo(tmp_path)
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])

    result = publish_realm_sync(realm.id, dry_run=True)
    paths = [item["path"] for item in result["artifacts"]]

    assert result["state"] == "dry_run"
    assert result["secrets_excluded"] == []
    assert any(path.startswith("store/workspaces/") for path in paths)
    assert f"store/realms/{realm.id}.json" in paths
    # ``dev``'s role prompt is REPOSITORY-bundled
    # (``agent_runtime/prompts/dev.md``): it already ships with every member's
    # hermes and no persona definition addresses a copy inside a profile home, so
    # publishing it only ever wrote a dead file there. It is now withheld — and
    # ACCOUNTED, never silently omitted. Nothing publishes under ``profiles/``
    # any more; the persona definitions travel as the projection.
    assert all(not path.startswith("profiles/") for path in paths)
    assert "store/personas.yaml" in paths
    withheld = {
        (row["persona_id"], row["kind"], row["reason"])
        for row in result["profile_files"]["withheld"]
    }
    # S11 removed the hardcoded dev persona declaration, so the sync layer has
    # no undeclared profile file to account for.
    assert withheld == set()
    assert all("blueprint" not in path.lower() for path in paths)
    assert all("state.db" not in path.lower() for path in paths)
    assert all("\\" not in path for path in paths)


def test_a_local_realm_with_no_remote_publishes_into_its_own_history(isolate_agent_runtime_root, tmp_path):
    """RT-LOCAL-REALM-PUBLISH-SAYS-REMOTE-UNREACHABLE: a server-less realm whose sync repository has no remote
    committed the publish and then raised ``sync_remote_unreachable`` ("could not push upstream"), so a local
    realm's every publish read as a failure (the re-key census and the leave test swallowed it). The commit is
    the publish now, answered as one; a second publish with nothing changed commits nothing.
    KILLING MUTATION: drop the no-remote ``return`` in ``_stage_commit_and_push`` -> RealmSyncError
    ``sync_remote_unreachable``, red (recorded in the commit)."""
    realm, repo = _realm_with_repo(tmp_path)
    _git_in(repo, "config", "user.email", "realm-sync-test@localhost")
    _git_in(repo, "config", "user.name", "Realm Sync Test")
    WorkspaceStore().create(name="Launcher", realm_id=realm.id)

    result = publish_realm_sync(realm.id)

    assert result["state"] == "published" and result["changed"] is True
    assert _git_in(repo, "log", "-1", "--format=%s").stdout.strip() == f"Publish realm sync {realm.id}"
    assert _git_in(repo, "remote").stdout.strip() == ""
    assert _git_in(repo, "status", "--porcelain", "--", "realms").stdout.strip() == ""
    head = _git_in(repo, "rev-parse", "HEAD").stdout
    assert publish_realm_sync(realm.id)["changed"] is False
    assert _git_in(repo, "rev-parse", "HEAD").stdout == head


def test_publish_secret_candidate_hard_fails(isolate_agent_runtime_root, tmp_path):
    """A secret in a file of the realm's skills folder refuses the publish, before anything is committed."""
    get_hermes_home()
    realm, repo = _realm_with_repo(tmp_path)
    skill = repo / "realms" / realm.id / "skills" / "leaky-skill" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: leaky-skill\n---\napi_key = \"sk-test-secret-value-123456\"\n", encoding="utf-8")

    proc = _run_harness("realm", "sync", "publish", realm.id, "--dry-run", "--json")
    payload = json.loads(proc.stdout)

    assert proc.returncode == 4
    assert payload["kind"] == "error"
    assert payload["error"]["code"] == "sync_secret_excluded"
    assert payload["error"]["safe_details"]["paths"] == ["skills/leaky-skill/SKILL.md"]


def test_pull_reconciles_harness_skill_hash(isolate_agent_runtime_root, tmp_path):
    home = get_hermes_home()
    install_harness_skills(skills=["harness-runtime-model"])
    installed = get_shared_skills_dir() / "harness-runtime-model" / "SKILL.md"
    installed.write_text("# stale local copy\n", encoding="utf-8")
    assert harness_skill_hash_mismatches(["harness-runtime-model"]) == ["harness-runtime-model"]

    realm, repo = _realm_with_repo(tmp_path)
    synced = repo / "realms" / realm.id / "skills" / "harness-runtime-model" / "SKILL.md"
    synced.parent.mkdir(parents=True)
    synced.write_text("# synced copy\n", encoding="utf-8")

    result = pull_realm_sync(realm.id)

    assert result["state"] == "pulled"
    assert result["skill_reconcile"]["ok"] is True
    assert harness_skill_hash_mismatches(["harness-runtime-model"]) == []


def test_sync_destination_gives_skills_no_destination(isolate_agent_runtime_root, tmp_path):
    from agent_runtime.realms.sync.realm_sync.families import _destination_for_sync_path

    # Skills never pull through the generic overwrite loop: the realm's skills folder in the clone is their
    # home, so every skills/* path has no destination and the merge updates the folder in place.
    assert _destination_for_sync_path("skills/foo/references/guide.md") is None
    assert _destination_for_sync_path("skills/foo/SKILL.md") is None


def test_realm_sync_status_cli_uses_stage42_envelope(isolate_agent_runtime_root, tmp_path):
    realm, _repo = _realm_with_repo(tmp_path)

    proc = _run_harness("realm", "sync", "status", realm.id, "--json")
    payload = json.loads(proc.stdout)

    assert proc.returncode == 0
    assert payload["schema_version"] == 1
    assert payload["kind"] == "realm_sync"
    assert payload["id"] == realm.id
    assert payload["state"] in {"in_sync", "ahead", "behind", "conflict"}
    assert "sync_repo" in payload


def test_status_fetches_remote_so_upstream_changes_mark_behind(
    isolate_agent_runtime_root, tmp_path,
):
    """"Check now" must see a change made directly on the remote (a member —
    or the GitHub web UI — editing/deleting published files). Before the
    fetch-first fix, status compared against the cached ``@{u}`` and reported
    ``in_sync`` forever, so the update-policy banner never fired."""
    realm, _repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])
    publish_realm_sync(realm.id)

    assert realm_sync_status(realm.id)["state"] == "in_sync"

    # Another member rewrites the remote: clone the bare upstream, delete the
    # whole published subtree, push.
    other = tmp_path / "other-member"
    subprocess.run(
        ["git", "clone", str(tmp_path / "origin.git"), str(other)],
        check=True, capture_output=True, text=True,
    )
    _git_in(other, "config", "user.email", "other-member@localhost")
    _git_in(other, "config", "user.name", "Other Member")
    _git_in(other, "rm", "-r", "-q", "realms")
    _git_in(other, "commit", "-m", "delete everything")
    _git_in(other, "push")

    status = realm_sync_status(realm.id)
    assert status["remote_checked"] is True
    assert status["remote_check_error"] is None
    assert status["behind"] >= 1
    assert status["state"] == "behind"
    # The sidecar (what the snapshot/banner overview reads) carries it too.
    assert read_realm_sync_sidecar(realm.id)["state"] == "behind"

    # Publishing over a moved remote is the typed pull-first refusal, not a
    # failed push mislabeled as an unreachable remote.
    with pytest.raises(RealmSyncError) as excinfo:
        publish_realm_sync(realm.id)
    assert excinfo.value.code == "sync_behind"


def test_status_survives_unreachable_remote(isolate_agent_runtime_root, tmp_path):
    realm, repo = _realm_with_remote(tmp_path)
    _git_in(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))

    status = realm_sync_status(realm.id)

    assert status["remote_checked"] is False
    assert status["remote_check_error"] == "sync_remote_unreachable"
    assert status["state"] in {"in_sync", "ahead", "behind", "conflict"}


def test_status_without_remote_reports_unchecked_without_error(
    isolate_agent_runtime_root, tmp_path,
):
    realm, _repo = _realm_with_repo(tmp_path)

    status = realm_sync_status(realm.id)

    assert status["remote_checked"] is False
    assert status["remote_check_error"] is None


def _clone_on_disk(realm) -> Path:
    """The local sync repo a member who HAS synced before already holds.

    Built by hand rather than by ``publish_realm_sync`` because the whole point
    of the tests below is a realm whose remote half is refused: they must reach
    the local state without ever passing the door that is about to say no.
    """

    repo = realm_sync_clone_dir(realm.id)
    repo.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True, text=True)
    return repo


def test_status_answers_local_facts_when_the_remote_half_is_denied(
    isolate_agent_runtime_root, tmp_path,
):
    """RED-FIRST (2026-09-02): status called ``_authorize`` FIRST and refused the
    whole verb before answering a single local fact.

    The credential gates the REMOTE half — the clone, the fetch, and therefore
    the freshness of ahead/behind. Store drift, held packages, held profile
    artifacts and workspace publication rows are local reads that need no
    credential, and deleting them exactly when a member's credential expired is
    the opposite of what a diagnostic is for. A diagnostic read DEGRADES.

    Pinned on the pair the launcher already renders for an unreachable remote
    (``_RemoteUncheckedNote``), because "hermes could not reach the remote" and
    "hermes was not allowed to" are the same fact from the sheet's side: what
    follows is the last known LOCAL picture, said out loud.
    """

    from agent_runtime.office import OfficeStore

    realm = _server_bound_remote_realm()
    _clone_on_disk(realm)
    ws = WorkspaceStore().create(name="Office WS", realm_id=realm.id, agent_ids=["dev"])
    OfficeStore().upsert_actor(ws.id, dict(_OFFICE_ACTOR_PAYLOAD))

    status = realm_sync_status(realm.id)

    assert status["remote_checked"] is False
    assert status["remote_check_error"] == "sync_auth_failed"
    # The local half really answered — not an empty envelope shaped like one.
    assert status["unpublished_changes"] is True
    assert status["store_drift"]["office"]["actors_added"] >= 1
    assert [row["workspace_id"] for row in status["workspace_statuses"]] == [ws.id]


def test_status_carries_the_backends_own_denial_code_not_a_generic_one(
    isolate_agent_runtime_root, monkeypatch,
):
    """The degraded envelope reports the code ``_authorize`` WOULD have raised.

    A role denial is not an expired credential and the sheet must not say it is:
    ``role_insufficient`` reaches ``remote_check_error`` verbatim, so the note
    the operator reads names the thing they can act on.
    """

    from agent_runtime.realms.membership import realm_membership as realm_membership_module

    realm = _server_bound_remote_realm()
    _clone_on_disk(realm)
    credential = _test_credential(realm.id)

    def _deny(method, url, **kwargs):
        assert f"/realms/{realm.id}/sync/permission?action=status" in url
        return 200, {"allowed": False, "code": "role_insufficient", "message": "reader role"}

    monkeypatch.setattr(realm_membership_module, "_request_json", _deny)

    status = realm_sync_status(realm.id, credential=credential)

    assert status["remote_checked"] is False
    assert status["remote_check_error"] == "role_insufficient"


def test_status_still_refuses_when_the_denial_leaves_no_local_facts(
    isolate_agent_runtime_root,
):
    """THE FLOOR of the degrade, and it is deliberate rather than a gap.

    A member who has never cloned this realm has no local sync repo to read, and
    the only way to get one is the CLONE the denial just refused. There is
    nothing to degrade TO, so the verb refuses with the code it always refused
    with — and, just as importantly, attempts no network call on its way there.
    """

    realm = _server_bound_remote_realm(name="Never Cloned")

    with pytest.raises(RealmSyncError) as excinfo:
        realm_sync_status(realm.id)

    assert excinfo.value.code == "sync_auth_failed"
    assert not (realm_sync_root() / runtime_paths.safe_path_token(realm.server_id)).exists()


def test_local_workspace_status_is_local(isolate_agent_runtime_root, tmp_path):
    realm, _repo = _realm_with_repo(tmp_path)
    workspace = WorkspaceStore().create(name="Local Office", realm_id=realm.id)

    result = realm_sync_status(realm.id)

    assert result["workspace_statuses"] == [
        {"workspace_id": workspace.id, "state": "local"},
    ]


def test_server_workspace_moves_unpublished_to_published_and_back(
    isolate_agent_runtime_root, tmp_path,
):
    realm, _repo = _realm_with_remote(tmp_path)
    realm = RealmStore().bind_server(realm.id, "srv_workspace_status")
    workspace = WorkspaceStore().create(name="Shared Office", realm_id=realm.id)

    before = realm_sync_status(realm.id)
    assert before["workspace_statuses"] == [
        {"workspace_id": workspace.id, "state": "unpublished"},
    ]

    published = publish_realm_sync(realm.id)
    assert published["workspace_statuses"] == [
        {"workspace_id": workspace.id, "state": "published"},
    ]

    workspace.name = "Shared Office Updated"
    WorkspaceStore().save(workspace)
    changed = realm_sync_status(realm.id)
    assert changed["workspace_statuses"] == [
        {"workspace_id": workspace.id, "state": "unpublished"},
    ]


def test_a_tombstoned_workspace_is_named_by_publish_and_status_never_unpublished(
    isolate_agent_runtime_root, tmp_path,
):
    """RT-REALM-PUBLISH-NAMES-A-TOMBSTONED-WORKSPACE (seen in B's QA Realm clone, w1112b-accounts2): a workspace
    the realm's delete ledger holds was dropped by publish without a word while status still read it
    "unpublished". KILLING MUTATIONS: status reads ``state = "unpublished"`` for it -> red; the sync result's
    ``skipped_workspaces`` built empty -> red."""
    realm, _repo = _realm_with_remote(tmp_path)
    realm = RealmStore().bind_server(realm.id, "srv_tombstone")
    kept = WorkspaceStore().create(name="Kept Office", realm_id=realm.id)
    gone = WorkspaceStore().create(name="Deleted Office", realm_id=realm.id)
    realm = RealmStore().get(realm.id)
    realm.deleted_workspace_ids = [gone.id]
    RealmStore().save(realm)

    for result in (realm_sync_status(realm.id), publish_realm_sync(realm.id, dry_run=True),
                   publish_realm_sync(realm.id)):
        assert result["skipped_workspaces"] == [{"workspace_id": gone.id, "reason": "tombstoned"}]
        assert {row["workspace_id"]: row["state"] for row in result["workspace_statuses"]}[gone.id] == "tombstoned"
    assert {row["workspace_id"]: row["state"] for row in result["workspace_statuses"]} == {
        kept.id: "published", gone.id: "tombstoned",
    }


def test_server_pull_preserves_backend_owned_default_pointer(
    isolate_agent_runtime_root, tmp_path,
):
    realm, repo = _realm_with_remote(tmp_path)
    realm = RealmStore().bind_server(realm.id, "srv_authority")
    realm.default_workspace_id = "ws_backend_default"
    realm.default_workspace_name = "Backend Office"
    realm.default_workspace_version = 8
    realm = RealmStore().save(realm)

    stale = {
        **json.loads(realm_path(realm.id).read_text(encoding="utf-8")),
        "default_workspace_id": "ws_stale",
        "default_workspace_name": "Stale Office",
        "default_workspace_version": 2,
    }
    remote_realm = repo / "realms" / realm.id / "store" / "realms" / f"{realm.id}.json"
    remote_realm.parent.mkdir(parents=True, exist_ok=True)
    remote_realm.write_text(json.dumps(stale), encoding="utf-8")

    pull_realm_sync(realm.id)

    pulled = RealmStore().get(realm.id)
    assert pulled.default_workspace_id == "ws_backend_default"
    assert pulled.default_workspace_name == "Backend Office"
    assert pulled.default_workspace_version == 8


def _server_bound_remote_realm(name: str = "Bound Realm"):
    realm = RealmStore().create(name=name, server_id="srv_9")
    realm.sync_manifest_ref = "https://git.test.invalid/realm-sync/test.git"
    return RealmStore().save(realm)


def test_server_bound_remote_realm_without_credential_fails_closed(isolate_agent_runtime_root):
    realm = _server_bound_remote_realm()

    with pytest.raises(RealmSyncError) as excinfo:
        publish_realm_sync(realm.id, dry_run=True)

    assert excinfo.value.code == "sync_auth_failed"


def test_server_bound_local_path_realm_keeps_local_stub(isolate_agent_runtime_root, tmp_path):
    # Deliberate carve-out: a server-bound realm whose sync repo is a local
    # path (dev/test setups, no remote to protect) stays on the allow stub.
    realm, _repo = _realm_with_repo(tmp_path)
    RealmStore().bind_server(realm.id, "srv_9")

    result = publish_realm_sync(realm.id, dry_run=True)
    assert result["state"] == "dry_run"


def test_server_bound_realm_cli_denies_without_credential(isolate_agent_runtime_root, monkeypatch):
    monkeypatch.delenv("HERMES_REALM_SYNC_CREDENTIAL", raising=False)
    realm = _server_bound_remote_realm()

    proc = _run_harness("realm", "sync", "status", realm.id, "--json")
    payload = json.loads(proc.stdout)

    assert proc.returncode == 5
    assert payload["kind"] == "error"
    assert payload["error"]["code"] == "sync_auth_failed"


def test_server_bound_realm_with_credential_maps_backend_denial(isolate_agent_runtime_root, monkeypatch):
    from agent_runtime.realms.membership import realm_membership as realm_membership_module

    realm = _server_bound_remote_realm()
    credential = _test_credential(realm.id)

    def _deny(method, url, **kwargs):
        assert method == "GET"
        assert f"/realms/{realm.id}/sync/permission?action=publish" in url
        return 200, {"allowed": False, "code": "role_insufficient", "message": "publisher role required"}

    monkeypatch.setattr(realm_membership_module, "_request_json", _deny)

    with pytest.raises(RealmSyncError) as excinfo:
        publish_realm_sync(realm.id, dry_run=True, credential=credential)

    assert excinfo.value.code == "role_insufficient"


def test_cli_missing_credential_file_fails_closed(isolate_agent_runtime_root, tmp_path):
    realm, _repo = _realm_with_repo(tmp_path)

    proc = _run_harness("realm", "sync", "status", realm.id, "--credential-file", str(tmp_path / "missing-credential.json"), "--json")
    payload = json.loads(proc.stdout)

    assert proc.returncode == 5
    assert payload["error"]["code"] == "sync_auth_failed"


def test_cli_env_credential_fallback(isolate_agent_runtime_root, tmp_path, monkeypatch):
    realm, _repo = _realm_with_repo(tmp_path)
    cred_path = tmp_path / "realm-sync-credential.json"
    cred_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "realm_id": realm.id,
                "api_base": "https://api.test.invalid/api",
                "api_token": "etk_test_api_token_000000",
                "git_url": "https://git.test.invalid/realm-sync/test.git",
                "git_authorization": "Bearer forgejo_sekret_value_1234567890",
                "expires_at": "2999-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_REALM_SYNC_CREDENTIAL", str(cred_path))

    proc = _run_harness("realm", "sync", "status", realm.id, "--json")
    assert proc.returncode == 0

    expired = json.loads(cred_path.read_text(encoding="utf-8"))
    expired["expires_at"] = "2020-01-01T00:00:00Z"
    cred_path.write_text(json.dumps(expired), encoding="utf-8")

    proc = _run_harness("realm", "sync", "status", realm.id, "--json")
    payload = json.loads(proc.stdout)
    assert proc.returncode == 5
    assert payload["error"]["code"] == "sync_auth_failed"


def test_git_extra_config_threads_and_never_leaks(isolate_agent_runtime_root, tmp_path, monkeypatch):
    from agent_runtime.vocabulary import git_cmd as realm_sync_module

    repo = tmp_path / "unit-repo"
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True, text=True)
    calls: list[list[str]] = []
    real_run = realm_sync_module.subprocess.run

    def _recording_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(realm_sync_module.subprocess, "run", _recording_run)
    header = "http.extraHeader=Authorization: Bearer sekret_value_1234567890"

    from agent_runtime.realms.sync.realm_sync.git_plumbing import _REPO_CONFIG

    repo_config = [part for pair in _REPO_CONFIG for part in ("-c", pair)]
    assert repo_config[:2] == ["-c", "core.longpaths=true"]  # every realm-sync call: MAX_PATH
    _sync_git_stdout(repo, "status", "--porcelain", extra_config=[header])
    assert calls[-1][: 3 + len(repo_config)] == ["git", *repo_config, "-c", header]

    _sync_git_stdout(repo, "status", "--porcelain")
    assert calls[-1][: 1 + len(repo_config)] == ["git", *repo_config]
    assert not any("extraHeader" in part for part in calls[-1])

    with pytest.raises(RealmSyncError) as excinfo:
        _sync_git_stdout(repo, "definitely-not-a-git-subcommand", extra_config=[header])
    leaked = json.dumps(excinfo.value.safe_details)
    assert "sekret_value_1234567890" not in leaked
    assert "extraHeader" not in leaked
    assert excinfo.value.safe_details["git_args"] == ["definitely-not-a-git-subcommand"]


def test_git_clone_renders_extra_config(tmp_path, monkeypatch):
    from agent_runtime.vocabulary import git_cmd as realm_sync_module

    calls: list[list[str]] = []

    class _Proc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _stub_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(realm_sync_module.subprocess, "run", _stub_run)
    header = "http.extraHeader=Authorization: Bearer sekret_value_1234567890"

    from agent_runtime.realms.sync.realm_sync.git_plumbing import _REPO_CONFIG

    repo_config = [part for pair in _REPO_CONFIG for part in ("-c", pair)]
    _git_clone("https://git.test.invalid/x.git", tmp_path / "clone-target", extra_config=[header])
    assert calls[-1][: 3 + len(repo_config)] == ["git", *repo_config, "-c", header]
    assert "clone" in calls[-1]

    _git_clone("https://git.test.invalid/x.git", tmp_path / "clone-target")
    assert calls[-1][: 1 + len(repo_config)] == ["git", *repo_config]
    assert not any("extraHeader" in part for part in calls[-1])


def test_pull_threads_credential_header_per_invocation_only(isolate_agent_runtime_root, tmp_path, monkeypatch):
    from agent_runtime.vocabulary import git_cmd as realm_sync_module

    realm, repo = _realm_with_remote(tmp_path)
    credential = _test_credential(realm.id)
    calls: list[list[str]] = []
    real_run = realm_sync_module.subprocess.run

    def _recording_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(realm_sync_module.subprocess, "run", _recording_run)
    pull_realm_sync(realm.id, credential=credential)

    header = credential.git_extra_config()[0]
    pull_cmd = next(cmd for cmd in calls if "pull" in cmd)
    assert "-c" in pull_cmd
    assert header in pull_cmd
    # Per-invocation only — the header must never be persisted to .git/config.
    config_text = (repo / ".git" / "config").read_text(encoding="utf-8")
    assert "extraheader" not in config_text.lower()
    assert "sekret" not in config_text.lower()


def test_sidecar_written_by_each_verb(isolate_agent_runtime_root, tmp_path):
    get_hermes_home()
    skill = get_shared_skills_dir() / "sidecar-skill" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: sidecar-skill\n---\n# Sidecar\n", encoding="utf-8")
    realm, _repo = _realm_with_remote(tmp_path)
    sidecar = realm_sync_sidecar_path(realm.id)

    realm_sync_status(realm.id)
    assert sidecar.exists()
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    assert payload["realm_id"] == realm.id
    assert payload["state"] in {"in_sync", "ahead", "behind", "conflict"}
    assert payload["checked_at"]
    assert payload["workspace_statuses"] == []

    sidecar.unlink()
    pull_realm_sync(realm.id)
    assert json.loads(sidecar.read_text(encoding="utf-8"))["last_pull"]

    sidecar.unlink()
    result = publish_realm_sync(realm.id)
    assert result["state"] == "published"
    assert json.loads(sidecar.read_text(encoding="utf-8"))["last_publish"]


def test_snapshot_reads_sidecar_and_never_calls_git(isolate_agent_runtime_root, tmp_path, monkeypatch):
    from agent_runtime.realms.sync import realm_sync as realm_sync_module
    from agent_runtime.snapshot import build_snapshot

    realm, _repo = _realm_with_remote(tmp_path)
    realm_sync_status(realm.id)  # writes the sidecar
    no_sidecar_realm = RealmStore().create(name="No Sidecar Realm")

    def _forbidden(*args, **kwargs):
        raise AssertionError("build_snapshot must not touch realm sync git/artifact paths (Decision 7)")

    # Every module of the package that binds one of these names, so the fence
    # covers the whole of realm sync exactly as it did when it was one module.
    import importlib
    import pkgutil

    for module in (
        realm_sync_module,
        *(
            importlib.import_module(f"agent_runtime.realms.sync.realm_sync.{info.name}")
            for info in pkgutil.iter_modules(realm_sync_module.__path__)
        ),
    ):
        for name in ("_sync_git_stdout", "_git_clone", "_git_state", "resolve_realm_sync_artifacts"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, _forbidden)

    snap = build_snapshot()

    synced_row = next(item for item in snap["realms"] if item["id"] == realm.id)
    assert synced_row["sync"]["state"] in {"in_sync", "ahead", "behind", "conflict"}
    assert synced_row["sync"]["checked_at"]
    unsynced_row = next(item for item in snap["realms"] if item["id"] == no_sidecar_realm.id)
    assert unsynced_row["sync"] is None


def test_workspace_add_agent_names_the_agents_realm_sync_artifacts(isolate_agent_runtime_root, tmp_path, monkeypatch):
    """Positive control for ``sync_artifacts_for_workspace_agent`` through its one
    production caller, ``workspace add-agent`` (dead-code queue row 58: live, and
    reached by no test until this one).

    A realm-bound workspace answers with a ``realm_sync_set_updated`` warning that
    names exactly the artifacts carrying the agent's token — never the unrelated one —
    and a workspace bound to no realm answers with none.
    """

    from agent_runtime.realms import RealmSyncArtifact
    from agent_runtime.realms.sync.realm_sync import artifacts as realm_sync_artifacts

    source = tmp_path / "doc.json"
    source.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(realm_sync_artifacts, "resolve_realm_sync_artifacts", lambda realm_id: [
        RealmSyncArtifact(kind="doc", source=source, relative_path=f"store/docs/{name}/doc.json", destination=source)
        for name in ("dev", "other-kit")
    ])
    realm, _repo = _realm_with_repo(tmp_path)
    bound = WorkspaceStore().create(name="Bound", realm_id=realm.id)
    loose = WorkspaceStore().create(name="Loose")

    bound_payload = json.loads(_run_harness("workspace", "add-agent", bound.id, "dev", "--json").stdout)
    loose_payload = json.loads(_run_harness("workspace", "add-agent", loose.id, "dev", "--json").stdout)

    (warning,) = bound_payload["warnings"]
    assert warning["code"] == "realm_sync_set_updated"
    named = {row["path"] for row in warning["artifacts"]}
    assert "store/docs/dev/doc.json" in named
    assert not any("other-kit" in path for path in named)
    assert warning["artifact_count"] == len(warning["artifacts"])
    assert "warnings" not in loose_payload


def test_workspace_agent_artifacts_prefer_explicit_attribution_over_the_path(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    """The explicit-attribution arm: a profile file publishes at a
    destination-shaped path where the persona token never appears, so only its
    ``persona_id`` can name it. Another persona's attributed file stays out."""

    from agent_runtime.realms import RealmSyncArtifact, sync_artifacts_for_workspace_agent
    from agent_runtime.realms.sync.realm_sync import artifacts as realm_sync_artifacts

    realm, _repo = _realm_with_repo(tmp_path)
    workspace = WorkspaceStore().create(name="Bound", realm_id=realm.id)
    source = tmp_path / "MEMORY.md"
    source.write_text("memories\n", encoding="utf-8")

    def _artifact(path: str, persona_id: str | None) -> RealmSyncArtifact:
        return RealmSyncArtifact(
            kind="profile_memory", source=source, relative_path=path, destination=source, persona_id=persona_id
        )

    monkeypatch.setattr(
        realm_sync_artifacts,
        "resolve_realm_sync_artifacts",
        lambda realm_id: [
            _artifact("store/profile_files/p1/memories/MEMORY.md", "dev"),
            _artifact("store/profile_files/p2/memories/MEMORY.md", "qa"),
            _artifact("skills/dev/SKILL.md", None),
        ],
    )

    rows = sync_artifacts_for_workspace_agent(workspace.id, "dev")

    assert [row["path"] for row in rows] == [
        "store/profile_files/p1/memories/MEMORY.md",
        "skills/dev/SKILL.md",
    ]


def test_publish_notify_failure_is_warning_not_error(isolate_agent_runtime_root, tmp_path, monkeypatch):
    from agent_runtime.realms.membership import realm_membership as realm_membership_module

    get_hermes_home()
    realm, _repo = _realm_with_remote(tmp_path)
    credential = _test_credential(realm.id)

    def _failing_notify(*args, **kwargs):
        raise RealmSyncError("sync_remote_unreachable", "notify endpoint down", retryable=True)

    monkeypatch.setattr(realm_membership_module, "notify_realm_published", _failing_notify)
    result = publish_realm_sync(realm.id, credential=credential)

    assert result["state"] == "published"
    assert result["changed"] is True
    assert result["warnings"][0]["code"] == "sync_notify_failed"


def test_publish_notify_posts_counts_only(isolate_agent_runtime_root, tmp_path, monkeypatch):
    import re

    from agent_runtime.realms.membership import realm_membership as realm_membership_module

    get_hermes_home()
    realm, _repo = _realm_with_remote(tmp_path)
    credential = _test_credential(realm.id)
    captured: dict = {}

    def _capture_notify(cred, realm_id, *, commit, artifact_counts):
        captured.update({"realm_id": realm_id, "commit": commit, "artifact_counts": artifact_counts})

    monkeypatch.setattr(realm_membership_module, "notify_realm_published", _capture_notify)
    result = publish_realm_sync(realm.id, credential=credential)

    assert result["state"] == "published"
    assert "warnings" not in result
    assert captured["realm_id"] == realm.id
    assert re.fullmatch(r"[0-9a-f]{40}", captured["commit"])
    assert all(isinstance(count, int) for count in captured["artifact_counts"].values())
    assert set(captured) == {"realm_id", "commit", "artifact_counts"}


# ── realm publish and agent selection ──


def _resolved_persona_packages(realm_id: str) -> set[str]:
    """Persona ids this realm publishes.

    Reads the persona-definition PROJECTION plus any profile FILE attributed to a
    persona. It used to scrape ``…/personas/<id>/…`` out of the published path;
    since 2026-07-25 the profile-file family publishes at destination-shaped
    paths where the persona id is not a path segment, and a repository-bundled
    prompt is deliberately withheld — so the path scrape would now report nothing
    and quietly turn these assertions vacuous.
    """

    from agent_runtime.realms.sync.realm_sync.artifacts import _resolve_artifacts_with_projection

    resolved = _resolve_artifacts_with_projection(realm_id)
    return set(resolved.projection.personas) | {
        artifact.persona_id for artifact in resolved.artifacts if artifact.persona_id
    }


def test_status_counts_the_realms_artifacts_by_kind(isolate_agent_runtime_root, tmp_path):
    """RT-REALM-SYNC-STATUS-ARTIFACT-COUNTS: status answers ``artifact_counts`` by kind,
    beside the old integer total, so Eternia's realm sheet can say what is shared."""

    realm, _repo = _realm_with_repo(tmp_path)
    WorkspaceStore().create(name="Counted", realm_id=realm.id)

    expected: dict[str, int] = {}
    for artifact in resolve_realm_sync_artifacts(realm.id):
        expected[str(artifact.kind)] = expected.get(str(artifact.kind), 0) + 1

    status = realm_sync_status(realm.id)
    assert status["artifact_counts"] == expected
    assert "workspace" in status["artifact_counts"]
    assert sum(status["artifact_counts"].values()) == status["artifacts"]  # the int stays


def test_selection_travels_on_pull_while_authority_preserved(isolate_agent_runtime_root, tmp_path):
    realm, repo = _realm_with_remote(tmp_path)
    realm = RealmStore().bind_server(realm.id, "srv_selection")
    realm.default_workspace_id = "ws_backend_default"
    realm.default_workspace_name = "Backend Office"
    realm.default_workspace_version = 8
    realm = RealmStore().save(realm)

    incoming = {
        **json.loads(realm_path(realm.id).read_text(encoding="utf-8")),
        # Realm-wide truth authored by another member (travels on pull).
        "agent_publish_mode": "selected",
        "agent_selection": ["qa"],
        # Stale authority fields must NOT roll our backend-owned pointer back.
        "default_workspace_id": "ws_stale",
        "default_workspace_name": "Stale Office",
        "default_workspace_version": 2,
    }
    remote_realm = repo / "realms" / realm.id / "store" / "realms" / f"{realm.id}.json"
    remote_realm.parent.mkdir(parents=True, exist_ok=True)
    remote_realm.write_text(json.dumps(incoming), encoding="utf-8")

    pull_realm_sync(realm.id)

    pulled = RealmStore().get(realm.id)
    # Selection is NOT an authority field → it adopts the incoming realm truth.
    assert pulled.agent_publish_mode == "selected"
    assert pulled.agent_selection == ["qa"]
    # Authority fields are still preserved against the stale incoming copy.
    assert pulled.default_workspace_id == "ws_backend_default"
    assert pulled.default_workspace_name == "Backend Office"
    assert pulled.default_workspace_version == 8


def test_sidecar_read_defaults_when_fields_absent(isolate_agent_runtime_root, tmp_path):
    # Tolerant read: a sidecar written by an older hermes lacks the new keys.
    realm, _repo = _realm_with_repo(tmp_path)
    legacy = {"schema_version": 2, "realm_id": realm.id, "state": "in_sync"}
    sidecar_path = realm_sync_sidecar_path(realm.id)
    sidecar_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar_path.write_text(json.dumps(legacy), encoding="utf-8")

    sidecar = read_realm_sync_sidecar(realm.id)
    assert sidecar["skills_published"] == 0


# ── per-realm persona-definition selection (Agent Sync) ────────────────────


def test_agent_selection_defaults_to_required_workspace_personas(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])

    stored = RealmStore().get(realm.id)
    assert stored.agent_publish_mode == "workspace"
    assert stored.agent_selection == []
    packages = _resolved_persona_packages(realm.id)
    assert "dev" in packages
    assert "qa" not in packages


def test_selected_agents_add_to_required_references_and_prune_when_removed(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])

    RealmStore().set_agent_selection(
        realm.id, mode="selected", selection=["qa", "qa"]
    )
    packages = _resolved_persona_packages(realm.id)
    assert {"dev", "qa"} <= packages  # dev is pinned by the workspace

    RealmStore().set_agent_selection(realm.id, mode="selected", selection=[])
    packages = _resolved_persona_packages(realm.id)
    assert "dev" in packages
    assert "qa" not in packages


def test_agent_selection_preserves_unknown_ids_and_emits_event(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    RealmStore().set_agent_selection(
        realm.id,
        mode="selected",
        selection=["profile:remote", "qa", "qa"],
    )

    stored = RealmStore().get(realm.id)
    assert stored.agent_selection == ["profile:remote", "qa"]
    events = [event for event in EventLog().tail(20) if event.type == "realm.updated"]
    match = next(
        event for event in events if event.payload.get("change") == "agent_selection"
    )
    assert match.payload["mode"] == "selected"
    assert match.payload["selection_count"] == 2


def test_agent_selection_rejects_malformed_ids_without_partial_write(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    with pytest.raises(ValueError) as excinfo:
        RealmStore().set_agent_selection(
            realm.id,
            mode="selected",
            selection=["qa", "bad/id", "bad id"],
        )
    assert "bad/id" in str(excinfo.value)
    assert "bad id" in str(excinfo.value)
    assert RealmStore().get(realm.id).agent_publish_mode == "workspace"


def test_realm_agents_cli_show_and_set(isolate_agent_runtime_root, tmp_path):
    realm, _repo = _realm_with_repo(tmp_path)
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])

    proc = _run_harness(
        "realm", "agents", "set", realm.id, "--agents", "qa,profile:remote,qa", "--json"
    )
    payload = json.loads(proc.stdout)
    assert proc.returncode == 0
    assert payload["kind"] == "realm_agent_selection"
    assert payload["mode"] == "selected"
    assert payload["selection"] == ["profile:remote", "qa"]
    assert "dev" in payload["required"]
    assert {"dev", "qa"} <= set(payload["published"])
    assert payload["missing"] == ["profile:remote"]

    proc = _run_harness("realm", "agents", "show", realm.id, "--json")
    shown = json.loads(proc.stdout)
    assert proc.returncode == 0
    assert shown["selection"] == ["profile:remote", "qa"]


def test_realm_agents_cli_none_and_workspace_preserve_selection(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    _run_harness("realm", "agents", "set", realm.id, "--agents", "qa", "--json")

    none = _run_harness("realm", "agents", "set", realm.id, "--none", "--json")
    assert none.returncode == 0
    assert json.loads(none.stdout)["selection"] == []

    _run_harness("realm", "agents", "set", realm.id, "--agents", "qa", "--json")
    workspace = _run_harness(
        "realm", "agents", "set", realm.id, "--workspace", "--json"
    )
    payload = json.loads(workspace.stdout)
    assert workspace.returncode == 0
    assert payload["mode"] == "workspace"
    assert payload["selection"] == ["qa"]  # retained for switching back


def test_realm_agents_cli_dry_run_and_flag_validation(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    preview = _run_harness(
        "realm", "agents", "set", realm.id, "--agents", "qa", "--dry-run", "--json"
    )
    payload = json.loads(preview.stdout)
    assert preview.returncode == 0
    assert payload["dry_run"] is True
    assert payload["mode"] == "selected"
    assert payload["selection"] == ["qa"]
    assert RealmStore().get(realm.id).agent_publish_mode == "workspace"

    both = _run_harness(
        "realm", "agents", "set", realm.id, "--workspace", "--none", "--json"
    )
    assert both.returncode == 2
    assert json.loads(both.stdout)["error"]["code"] == "invalid_request"


def test_status_and_sidecar_carry_agent_selection_fields(
    isolate_agent_runtime_root, tmp_path
):
    realm, _repo = _realm_with_repo(tmp_path)
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])
    RealmStore().set_agent_selection(realm.id, mode="selected", selection=["qa"])

    status = realm_sync_status(realm.id)
    assert status["agent_publish_mode"] == "selected"
    assert status["agent_selection"] == ["qa"]
    assert status["agents_published"] >= 2

    sidecar = read_realm_sync_sidecar(realm.id)
    assert sidecar["agent_publish_mode"] == "selected"
    assert sidecar["agent_selection"] == ["qa"]
    assert sidecar["agents_published"] >= 2


# ── H1: store-drift honesty surfaced in `realm sync status` ────────────────


def test_status_surfaces_store_drift_and_unpublished_changes(
    isolate_agent_runtime_root, tmp_path
):
    from agent_runtime.board import defaults as board_models
    from agent_runtime.board import BoardStore
    from agent_runtime.realms import update_board_baseline_after_sync

    realm, _repo = _realm_with_repo(tmp_path)
    ws = WorkspaceStore().create(name="Board WS", realm_id=realm.id)
    BoardStore().add_card(workspace_id=ws.id, title="Unpublished card")

    status = realm_sync_status(realm.id)
    boards = status["store_drift"]["boards"]
    assert set(boards) == {"boards_changed", "cards_changed", "cards_added", "cards_removed"}
    # A fresh local board add never touched the repo, so git state is otherwise
    # in_sync — but the store drift is honest about the unpublished changes.
    assert boards["cards_added"] >= 1
    assert boards["boards_changed"] >= 1
    assert status["unpublished_changes"] is True
    # The additive fields never disturb the git-derived state vocabulary.
    assert status["state"] in {"in_sync", "ahead", "behind", "conflict"}

    # After recording the baseline (as a publish/pull would), drift clears.
    update_board_baseline_after_sync(realm.id, [board_models.default_board_id(ws.id)])
    cleared = realm_sync_status(realm.id)
    assert cleared["unpublished_changes"] is False
    assert cleared["store_drift"]["boards"] == {
        "boards_changed": 0,
        "cards_changed": 0,
        "cards_added": 0,
        "cards_removed": 0,
    }


# ── S1: office store drift is accounted in the same envelope ──────────────
#
# The measured defect (2026-08-29): every actor of a workspace was archived
# locally, the realm repo never moved, and `store_drift` counted boards only —
# so the sheet said "In sync" with nothing to publish. These three cover the
# outbound direction the way the board rows cover theirs.


_OFFICE_ACTOR_PAYLOAD = {
    "persona_id": "dev",
    "items": [
        {"item_id": "dev", "persona_id": "dev", "kind": "agent", "position": [1.0, 2.0], "folder": "Agents"},
    ],
}


def test_status_office_drift_is_zero_after_publish(isolate_agent_runtime_root, tmp_path):
    from agent_runtime.office import OfficeStore

    realm, _repo = _realm_with_remote(tmp_path)
    ws = WorkspaceStore().create(name="Office WS", realm_id=realm.id, agent_ids=["dev"])
    OfficeStore().upsert_actor(ws.id, dict(_OFFICE_ACTOR_PAYLOAD))

    published = publish_realm_sync(realm.id)
    assert published["state"] == "published"

    status = realm_sync_status(realm.id)
    office = status["store_drift"]["office"]
    assert set(office) == {"offices_changed", "actors_changed", "actors_added", "actors_removed"}
    # The publish wrote the office baseline, so nothing is outstanding.
    assert office == {
        "offices_changed": 0,
        "actors_changed": 0,
        "actors_added": 0,
        "actors_removed": 0,
    }
    assert status["unpublished_changes"] is False


def test_status_marks_archived_office_actor_as_unpublished_removal(isolate_agent_runtime_root, tmp_path):
    from agent_runtime.office import OfficeStore

    realm, _repo = _realm_with_remote(tmp_path)
    ws = WorkspaceStore().create(name="Office WS", realm_id=realm.id, agent_ids=["dev"])
    store = OfficeStore()
    actor = store.upsert_actor(ws.id, dict(_OFFICE_ACTOR_PAYLOAD))
    assert publish_realm_sync(realm.id)["state"] == "published"
    assert realm_sync_status(realm.id)["unpublished_changes"] is False

    # Removal through the store's OWN verb (archive-never-delete), not a raw
    # unlink — this is exactly the gesture the operator made in the field.
    store.remove_actor(ws.id, actor.actor_key)

    status = realm_sync_status(realm.id)
    office = status["store_drift"]["office"]
    assert office["actors_removed"] >= 1
    assert office["actors_added"] == 0
    assert status["unpublished_changes"] is True
    # The realm repo never moved: git is still in_sync and it is the store
    # drift — not the git state — that carries the "publish me" signal.
    assert status["state"] == "in_sync"
    assert status["ahead"] == 0
    assert status["behind"] == 0


def test_status_office_drift_never_published_counts_actors_as_added(isolate_agent_runtime_root, tmp_path):
    from agent_runtime.office import OfficeStore

    realm, _repo = _realm_with_repo(tmp_path)
    ws = WorkspaceStore().create(name="Office WS", realm_id=realm.id, agent_ids=["dev"])
    OfficeStore().upsert_actor(ws.id, dict(_OFFICE_ACTOR_PAYLOAD))

    office = realm_sync_status(realm.id)["store_drift"]["office"]
    # No baseline at all: the surface and its actor are wholly unpublished, and
    # saying so is the honest answer (same rule the board family follows).
    assert office["actors_added"] >= 1
    assert office["offices_changed"] == 1
    assert office["actors_removed"] == 0
    assert realm_sync_status(realm.id)["unpublished_changes"] is True


# ── H3: publish no-diff no-op is graceful (launcher auto-publishes) ────────


def test_publish_no_diff_second_run_is_graceful_noop(isolate_agent_runtime_root, tmp_path):
    realm, _repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="WS", realm_id=realm.id, agent_ids=["dev"])

    first = publish_realm_sync(realm.id)
    assert first["changed"] is True
    assert first["state"] == "published"

    # Second publish with nothing changed: no crash, no error, no empty
    # commit/push loop. changed=False proves the commit/push block was skipped.
    second = publish_realm_sync(realm.id)
    assert second["changed"] is False
    assert second["state"] == "published"
    assert second["conflicts"] == []
    assert second["ahead"] == 0


def test_a_skill_edited_in_the_realm_folder_is_committed_by_the_next_publish(isolate_agent_runtime_root, tmp_path):
    """RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES: a realm's skills live in its skills folder in the
    clone, so the next publish commits an edit made there, and a skill folder deleted there is committed as a
    deletion. KILLING MUTATION: ``_skill_folder_changes`` answers [] in ``_stage_commit_and_push`` -> the
    publish after the edit reads ``changed`` False and HEAD keeps the old SKILL.md, red."""
    import shutil

    realm, repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="WS", realm_id=realm.id)
    skills = repo / "realms" / realm.id / "skills"
    (skills / "team-kit").mkdir(parents=True)
    (skills / "team-kit" / "SKILL.md").write_text("---\nname: team-kit\n---\n# v1\n", encoding="utf-8")
    assert "skills/team-kit/SKILL.md" in publish_realm_sync(realm.id)["changed_paths"]

    (skills / "team-kit" / "SKILL.md").write_text("---\nname: team-kit\n---\n# v2\n", encoding="utf-8")
    edited = publish_realm_sync(realm.id)
    assert edited["changed"] is True and edited["changed_paths"] == ["skills/team-kit/SKILL.md"]
    assert _git_in(repo, "show", f"HEAD:realms/{realm.id}/skills/team-kit/SKILL.md").stdout.endswith("# v2\n")

    shutil.rmtree(skills / "team-kit")
    deleted = publish_realm_sync(realm.id)
    assert deleted["changed"] is True and deleted["changed_paths"] == ["skills/team-kit/SKILL.md"]
    assert _git_in(repo, "ls-tree", "-r", "--name-only", "HEAD", "--", f"realms/{realm.id}/skills").stdout == ""
    assert _git_in(repo, "status", "--porcelain").stdout == ""


def test_junk_in_a_realm_skills_folder_is_never_published_nor_drift(isolate_agent_runtime_root, tmp_path):
    """A realm skill folder's dot-prefixed and excluded names (``__pycache__``, ``node_modules``, ``.DS_Store`` …)
    stay out of the publish's commit and out of git's status. KILLING MUTATION: skip
    ``_ensure_skill_folder_excludes`` in ``_ensure_sync_repo`` -> the junk is committed and the drift lists it, red."""
    from agent_runtime.realms import skill_store_drift_items

    realm, repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="WS", realm_id=realm.id)
    kit = repo / "realms" / realm.id / "skills" / "team-kit"
    for rel in ("SKILL.md", "__pycache__/x.pyc", "node_modules/m/index.js", ".DS_Store", "scripts/.cache/c"):
        (kit / rel).parent.mkdir(parents=True, exist_ok=True)
        (kit / rel).write_text("---\nname: team-kit\n---\n# v1\n" if rel == "SKILL.md" else "junk\n", encoding="utf-8")

    published = publish_realm_sync(realm.id)["changed_paths"]
    assert [path for path in published if path.startswith("skills/")] == ["skills/team-kit/SKILL.md"]
    committed = _git_in(repo, "ls-tree", "-r", "--name-only", "HEAD", "--", f"realms/{realm.id}/skills").stdout
    assert committed.split() == [f"realms/{realm.id}/skills/team-kit/SKILL.md"]
    assert _git_in(repo, "status", "--porcelain").stdout == ""
    assert skill_store_drift_items(realm.id) == []


def test_a_skill_a_teammate_changed_is_changed_in_the_realm_folder_after_the_pull(isolate_agent_runtime_root, tmp_path):
    """RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES: the pull's merge updates the realm's skills
    folder in place, so every agent pointing there reads the teammate's version. KILLING MUTATION: skip
    ``_pull_remote_into_repo`` in ``_pull_realm_sync`` -> the folder still holds v1, red."""
    realm, repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="WS", realm_id=realm.id)
    skill = repo / "realms" / realm.id / "skills" / "team-kit" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: team-kit\n---\n# v1\n", encoding="utf-8")
    publish_realm_sync(realm.id)
    teammate = tmp_path / "teammate"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "origin.git"), str(teammate)], check=True, capture_output=True)
    _git_in(teammate, "config", "user.email", "teammate@localhost")
    _git_in(teammate, "config", "user.name", "Teammate")
    (teammate / "realms" / realm.id / "skills" / "team-kit" / "SKILL.md").write_text(
        "---\nname: team-kit\n---\n# v2\n", encoding="utf-8")
    _git_in(teammate, "commit", "-qam", "the teammate edits the skill")
    _git_in(teammate, "push", "-q")

    result = pull_realm_sync(realm.id)

    assert result["state"] == "pulled"
    assert skill.read_text(encoding="utf-8").endswith("# v2\n")


# ── held profile files: the operator resolution path ───────────────────────


def _publish_profile_file(repo: Path, realm_id: str, profile: str, dest_rel: str, body: str) -> None:
    from agent_runtime.realms import PROFILE_FILES_ROOT
    from agent_runtime.realms.sync.realm_sync.sync_repo import _realm_subtree

    path = _realm_subtree(repo, realm_id).joinpath(*PROFILE_FILES_ROOT.split("/"), profile, *dest_rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body.encode("utf-8"))


def test_held_profile_file_is_listed_and_resolvable_and_honors_dry_run(
    isolate_agent_runtime_root, tmp_path
):
    """A held ``MEMORY.md`` must be visible AND actionable, and the mutation verb
    must honor ``--dry-run``.

    ``_add_stage42_global_args(mutation=True)`` auto-registers ``--dry-run``; a
    verb that does not READ ``args.dry_run`` silently mutates on a preview — a
    defect that has recurred twice in this repo. Pinned here at the CLI boundary
    (the store-level chokepoint is pinned in ``test_profile_artifact_sync.py``).
    """

    from agent_runtime.realms import entity_key
    from agent_runtime.install_roots import safe_path_token
    from agent_runtime.install_roots import active_profile_name

    realm, repo = _realm_with_repo(tmp_path)
    profile = safe_path_token(active_profile_name())
    _publish_profile_file(repo, realm.id, profile, "memories/MEMORY.md", "realm memories\n")
    local = get_hermes_home() / "memories" / "MEMORY.md"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(b"the member's accumulated memories\n")

    result = pull_realm_sync(realm.id)
    key = entity_key(profile, "memories/MEMORY.md")
    assert result["profile_artifact_sync"]["held"] == [key]
    assert local.read_bytes() == b"the member's accumulated memories\n"
    assert realm_sync_status(realm.id)["profile_artifacts_held"] == [key]

    listed = _run_harness("realm", "sync", "held", realm.id, "--json")
    assert listed.returncode == 0
    assert [row["id"] for row in json.loads(listed.stdout)["items"]] == [key]

    preview = _run_harness("realm", "sync", "resolve", realm.id, "--key", key, "--take", "remote", "--dry-run", "--json")
    assert preview.returncode == 0
    assert json.loads(preview.stdout)["dry_run"] is True
    assert local.read_bytes() == b"the member's accumulated memories\n"  # untouched

    applied = _run_harness("realm", "sync", "resolve", realm.id, "--key", key, "--take", "remote", "--yes", "--json")
    assert applied.returncode == 0
    assert local.read_bytes() == b"realm memories\n"
    assert realm_sync_status(realm.id)["profile_artifacts_held"] == []

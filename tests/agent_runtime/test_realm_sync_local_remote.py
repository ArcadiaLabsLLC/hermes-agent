"""A local realm adopts the personal repo its ``local:`` credential names (p10-work §2.6, stage B1,
``REALM-LOCAL-REMOTE-FROM-CREDENTIAL``).

A bare repo under ``tmp_path`` plays the player's personal GitHub repo; the credential's ``git_url``
stays a real https-shaped remote (``_looks_like_remote``) through every caller and nothing touches the
network. Each arm reaches the bare repo at its own transport choice (fixture :func:`personal`): the git
program through a one-process ``url.<dir>.insteadOf`` (``GIT_CONFIG_*`` env), the phone's dulwich
through ``DulwichSyncGit._transport`` mapping :data:`HOST` to the bare repo's directory
(RT-PHONE-REALM-SYNC-LOCAL-REMOTE-SUITE-ON-THE-PHONE-ARM; a ``file://`` remote would drop the https
URL the credential tests assert).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agent_runtime.install_roots import roots as runtime_paths
from agent_runtime.realm_kit import realm_sync_clone_dir
from agent_runtime.realm_membership import RealmSyncCredential
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_sync import realm_sync_status
from agent_runtime.store import RealmStore, WorkspaceStore

HOST = "https://github.example/player/"
PERSONAL = HOST + "eternia-realms.git"
SECRET = "Bearer gh_personal_sekret_value_1234567890"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@localhost", "-c", "user.name=T", "commit", "-q", "-m", message)


@pytest.fixture
def personal(tmp_path, monkeypatch) -> Path:
    host = tmp_path / "host"
    host.mkdir()
    bare = host / "eternia-realms.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    # The git program's arm: git's own address rewrite (only the git program reads it).
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{host.as_posix()}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", HOST)
    # The phone's arm: dulwich's one transport choice maps the test host to the bare repo's directory.
    from dulwich.client import LocalGitClient

    from agent_runtime.realm_git.git_dulwich import DulwichSyncGit

    real_transport = DulwichSyncGit._transport

    def _transport(self, url, step):
        if url.startswith(HOST):
            return LocalGitClient(), str(host / url[len(HOST):])
        return real_transport(self, url, step)

    monkeypatch.setattr(DulwichSyncGit, "_transport", _transport)
    return bare


def _credential(realm_id: str) -> RealmSyncCredential:
    return RealmSyncCredential.parse({
        "schema_version": 1, "realm_id": realm_id, "api_base": "https://api.test.invalid/api",
        "api_token": "etk_test_api_token_000000", "git_url": PERSONAL, "git_authorization": SECRET,
        "expires_at": "2999-01-01T00:00:00Z",
    })


def _local_realm(name: str = "Personal Realm"):
    realm = RealmStore().create(name=name)
    return realm, _credential(f"local:{realm.id}")


def _own_repo(realm) -> Path:
    """The realm's own sync clone (RT-REALM-SYNC-ONE-CLONE-PER-REALM; it was one shared ``local`` repo)."""
    return realm_sync_clone_dir(realm.id)


def _other_machine_pushes(tmp_path: Path, bare: Path, files: dict[str, str]) -> None:
    other = tmp_path / "machine-a"
    subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True, capture_output=True)
    _commit(other, files, "machine a")
    _git(other, "push", "-q", str(bare), "HEAD:main")


def test_a_local_credential_sets_sync_manifest_ref_and_adds_origin_on_the_realms_own_repo(
    isolate_agent_runtime_root, personal
):
    realm, credential = _local_realm()

    realm_sync_status(realm.id, credential=credential)

    assert RealmStore().get(realm.id).sync_manifest_ref == PERSONAL
    repo = _own_repo(realm)
    assert _git(repo, "config", "--get", "remote.origin.url") == PERSONAL
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "main"


def test_first_publish_pushes_with_upstream_into_the_empty_personal_repo(isolate_agent_runtime_root, personal):
    realm, credential = _local_realm()
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])

    result = publish_realm_sync(realm.id, credential=credential)

    assert result["state"] == "published"
    repo = _own_repo(realm)
    assert _git(repo, "rev-parse", "--abbrev-ref", "@{u}") == "origin/main"
    on_origin = _git(personal, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert any(p.startswith(f"realms/{runtime_paths.safe_path_token(realm.id)}/") for p in on_origin)


def test_pull_then_fast_forwards_from_origin(isolate_agent_runtime_root, personal, tmp_path):
    realm, credential = _local_realm()
    pull_realm_sync(realm.id, credential=credential)  # an EMPTY personal repo: nothing to pull, no refusal
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])
    publish_realm_sync(realm.id, credential=credential)
    member = tmp_path / "member"
    subprocess.run(["git", "clone", "-q", str(personal), str(member)], check=True, capture_output=True)
    _commit(member, {"NOTES.txt": "from another machine\n"}, "notes")
    _git(member, "push", "-q", "origin", "HEAD:main")

    pull_realm_sync(realm.id, credential=credential)

    assert _git(_own_repo(realm), "rev-parse", "HEAD") == _git(personal, "rev-parse", "main")


@pytest.mark.parametrize("shared", [False, True], ids=["disjoint_subtrees_merge", "shared_path_refuses"])
def test_a_second_machine_merges_disjoint_subtrees_and_refuses_a_shared_path(
    isolate_agent_runtime_root, personal, tmp_path, shared
):
    realm, credential = _local_realm()
    token = runtime_paths.safe_path_token(realm.id)
    _other_machine_pushes(tmp_path, personal, {
        "realms/realm_from_machine_a/realm_sync.json": "{}\n", **({"README.md": "a\n"} if shared else {}),
    })
    repo = _own_repo(realm)  # this machine's own, unrelated local history
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    _commit(repo, {f"realms/{token}/realm_sync.json": "{}\n", **({"README.md": "b\n"} if shared else {})}, "b")

    if shared:
        with pytest.raises(RealmSyncError) as excinfo:
            realm_sync_status(realm.id, credential=credential)
        assert excinfo.value.code == "sync_remote_diverged"
        assert "README.md" in excinfo.value.safe_details["detail"]
        return
    realm_sync_status(realm.id, credential=credential)
    tracked = set(_git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines())
    assert {"realms/realm_from_machine_a/realm_sync.json", f"realms/{token}/realm_sync.json"} <= tracked
    assert _git(repo, "rev-parse", "--abbrev-ref", "@{u}") == "origin/main"


def test_a_server_credential_never_adopts_into_the_local_repo(isolate_agent_runtime_root, personal):
    realm = RealmStore().create(name="Server-subject")
    credential = _credential(realm.id)  # no ``local:`` prefix: the SERVER subject

    realm_sync_status(realm.id, credential=credential)

    assert not RealmStore().get(realm.id).sync_manifest_ref
    assert _git(_own_repo(realm), "remote") == ""


def test_a_course_credential_is_refused_before_any_git_call(isolate_agent_runtime_root, personal, monkeypatch):
    from agent_runtime.vocabulary import git_cmd

    realm = RealmStore().create(name="Course-subject")
    calls: list[list[str]] = []
    real_run = git_cmd.subprocess.run
    monkeypatch.setattr(git_cmd.subprocess, "run", lambda cmd, *a, **k: calls.append(list(cmd)) or real_run(cmd, *a, **k))

    with pytest.raises(RealmSyncError) as excinfo:
        pull_realm_sync(realm.id, credential=_credential(f"course:{realm.id}"))

    assert excinfo.value.code == "sync_auth_failed"
    assert calls == []


def test_the_authorization_header_never_lands_in_git_config(
    isolate_agent_runtime_root, personal, monkeypatch, realm_sync_arm
):
    """The credential rides each network step and never the repo's config. Each arm is read at its own
    network door: the git program's environment (``git_cmd``), dulwich's client choice (``DulwichSyncGit._client``)."""
    from agent_runtime.vocabulary import git_cmd
    from agent_runtime.realm_git.git_dulwich import DulwichSyncGit

    realm, credential = _local_realm()
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])
    header = f"Authorization: {SECRET}"
    # Each network step as (verb, carried the credential).
    steps: list[tuple[str, bool]] = []
    real_run = git_cmd.subprocess.run

    def _run(cmd, *a, **k):
        argv = list(cmd)
        verb = next((word for word in ("fetch", "push", "remote") if word in argv), None)
        if verb is not None:
            steps.append((verb, header in (k.get("env") or {}).values()))
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(git_cmd.subprocess, "run", _run)
    real_client = DulwichSyncGit._client

    def _client(self, url, auth, step):
        steps.append((step[0], auth is not None and auth.git_authorization == SECRET))
        return real_client(self, url, auth, step)

    monkeypatch.setattr(DulwichSyncGit, "_client", _client)

    publish_realm_sync(realm.id, credential=credential)
    pull_realm_sync(realm.id, credential=credential)

    # The adopter carried it on its network step (a ``remote add`` needs no credential since the port, S2).
    assert ("fetch", True) in steps, (realm_sync_arm, steps)
    assert ("remote", True) not in steps, (realm_sync_arm, steps)
    assert ("push", True) in steps, (realm_sync_arm, steps)
    config_text = (_own_repo(realm) / ".git" / "config").read_text(encoding="utf-8").lower()
    assert "extraheader" not in config_text
    assert "sekret" not in config_text


def test_a_status_answer_carries_the_check_time_its_sidecar_holds(isolate_agent_runtime_root, personal):
    """RT-REALM-SYNC-STATUS-CARRIES-CHECKED-AT (seen live, w1112b-realmbak: Eternia's sheet
    read "Not checked yet" right after Check now). *Killing mutation:* drop the answer's
    ``"checked_at": checked_at`` in ``realm_sync/status.py`` — the answer carries none."""
    from agent_runtime.realm_kit import read_realm_sync_sidecar

    realm, credential = _local_realm()

    first = realm_sync_status(realm.id, credential=credential)
    assert first["checked_at"], first
    assert first["checked_at"] == read_realm_sync_sidecar(realm.id)["checked_at"]
    # A later check answers its own time, the one the sidecar now holds.
    second = realm_sync_status(realm.id, credential=credential)
    assert second["checked_at"] >= first["checked_at"]
    assert second["checked_at"] == read_realm_sync_sidecar(realm.id)["checked_at"]


@pytest.mark.parametrize("verb", ["status", "dry_run_pull", "pull", "remote_set"])
def test_no_read_pull_or_remote_set_of_a_local_realm_fills_its_empty_backup_repo(
    isolate_agent_runtime_root, personal, verb
):
    """RT-LOCAL-REALM-STATUS-READ-PUSHES-INTO-AN-EMPTY-BACKUP-REPO (owner RULED 2026-11-14: a personal realm's
    status ("Check now"), dry run or Pull never pushes; an empty backup repo is filled only by Publish). A local
    realm whose own clone holds history and whose personal repo is EMPTY: each verb (and ``harness realm sync
    remote set``, which adopts through the same path) sets ``origin`` and pushes nothing; the realm reads
    ``ahead`` and its own Publish carries the history.

    Red on the old code: every verb left the personal repo holding this machine's commit (``ADDED_PUSHED``).
    KILLING MUTATION: drop ``push_into_empty=False`` from ``_adopt_local_remote`` -> a ``push`` is recorded and
    the personal repo is filled by the read, red."""
    from agent_runtime.realm_git import git_program as sync_git
    from agent_runtime.realm_sync import set_realm_backup_remote

    realm, credential = _local_realm()
    repo = _own_repo(realm)  # this machine's history, never published
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    _commit(repo, {f"realms/{runtime_paths.safe_path_token(realm.id)}/realm_sync.json": "{}\n"}, "local only")
    local_only = _git(repo, "rev-parse", "HEAD")
    issued: list[tuple[str, ...]] = []
    real = sync_git.run_sync_git

    def recording(args, **kwargs):
        issued.append(tuple(args))
        return real(args, **kwargs)

    with pytest.MonkeyPatch.context() as scoped:  # scoped: never unwind the runtime-root pins
        scoped.setattr(sync_git, "run_sync_git", recording)
        if verb == "status":
            assert realm_sync_status(realm.id, credential=credential)["state"] == "ahead"
        elif verb == "remote_set":
            set_realm_backup_remote(realm.id, PERSONAL)
        else:
            pull_realm_sync(realm.id, credential=credential, dry_run=verb == "dry_run_pull")

    if verb == "dry_run_pull":
        assert _git(repo, "remote") == ""
    else:
        assert _git(repo, "config", "--get", "remote.origin.url") == PERSONAL
    assert not [args for args in issued if "push" in args]  # ...and nothing is pushed into it
    assert _git(personal, "for-each-ref", "refs/heads") == ""
    assert _git(repo, "rev-parse", "HEAD") == local_only

    assert publish_realm_sync(realm.id, credential=credential)["state"] == "published"  # Publish fills it
    assert _git(personal, "merge-base", "--is-ancestor", local_only, "main") == ""
    assert _git(repo, "rev-parse", "--abbrev-ref", "@{u}") == "origin/main"


def _backup_facts(realm) -> tuple[object, bool]:
    """What the realm's record says: whether its remote holds it, and whether it names a publish."""
    from agent_runtime.realm_kit import read_realm_sync_sidecar

    record = read_realm_sync_sidecar(realm.id)
    return record["backed_up"], bool(record["last_publish"])


def test_only_a_push_that_arrived_reads_backed_up(isolate_agent_runtime_root, personal):
    """*Killing mutations:* answer ``_has_remote(repo)`` in ``remote_holds_realm`` (an empty repository
    reads as a backup); stamp ``last_publish.txt`` for a commit with no remote."""
    realm, credential = _local_realm()
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])

    # A check, then a publish with no remote: it stays on this machine.
    assert realm_sync_status(realm.id)["backed_up"] is False
    assert publish_realm_sync(realm.id)["publication"] == "committed_local"
    assert _backup_facts(realm) == (False, False)
    # A repository to back up into, still empty.
    status = realm_sync_status(realm.id, credential=credential)
    assert (status["backed_up"], status["last_publish"]) == (False, None)
    # Its first push.
    assert publish_realm_sync(realm.id, credential=credential)["publication"] == "pushed"
    assert _backup_facts(realm) == (True, True)
    assert realm_sync_status(realm.id, credential=credential)["backed_up"] is True


@pytest.mark.parametrize("left", ["pushed", "ahead", "no_remote", "checked"])
def test_a_record_written_before_the_fact_is_read_from_the_clone(isolate_agent_runtime_root, personal, left):
    """No proof is neither a yes nor a no. *Killing mutation:* answer False for every record without the fact."""
    import json

    from agent_runtime.realm_kit import realm_sync_sidecar_path

    realm, credential = _local_realm()
    WorkspaceStore().create(name="Launcher", realm_id=realm.id, agent_ids=["dev"])
    if left == "checked":
        realm_sync_status(realm.id, credential=credential)
    else:
        publish_realm_sync(realm.id, credential=None if left == "no_remote" else credential)
    if left == "ahead":
        _commit(_own_repo(realm), {"NOTES.txt": "not sent\n"}, "notes")
    path = realm_sync_sidecar_path(realm.id)
    record = json.loads(path.read_text(encoding="utf-8"))
    del record["backed_up"]
    record["last_publish"] = None if left == "checked" else "2026-12-11T11:00:00+00:00"
    path.write_text(json.dumps(record), encoding="utf-8")

    assert _backup_facts(realm)[0] is {"pushed": True, "ahead": None, "no_remote": False, "checked": False}[left]

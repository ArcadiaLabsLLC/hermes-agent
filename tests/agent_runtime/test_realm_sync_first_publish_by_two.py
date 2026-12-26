"""Two members set one realm up while its repository is still empty, on the git program and on a phone's git."""

from __future__ import annotations

import subprocess

import pytest

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.office import PrefabStore
from agent_runtime.realm_git import realm_skills_dir, sync_git, sync_repo_path
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_sync import publish as realm_publish
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync, realm_sync_status
from agent_runtime.realm_sync.agent_skills import skills_with_content
from agent_runtime.realm_sync.drift import skill_store_drift_items
from agent_runtime.store import RealmStore, WorkspaceStore, realm_path
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _git, _Team

REALM = "realm_two"


def _publish() -> dict:
    """What a person does who sees the changed skills and says yes to them."""
    repo = sync_repo_path(RealmStore().get(REALM))
    return publish_realm_sync(REALM, agent_skills=skills_with_content(REALM, repo, skill_store_drift_items(REALM)))


def _skills() -> dict[str, str]:
    folder = realm_skills_dir(RealmStore().get(REALM))
    return {file.parent.name: file.read_text(encoding="utf-8").splitlines()[-1] for file in folder.glob("*/SKILL.md")}


@pytest.fixture(params=["binary", "dulwich"])
def two(request, tmp_path, monkeypatch):
    """Alice and Bob, each with a clone of the empty repository, a workspace and a skill of their own, and one skill and
    one prefab of the same name with other words, and one skill both have alike."""
    team = _Team(tmp_path, monkeypatch)
    (team.launch_home / "config.yaml").write_text(f"realm_sync:\n  git_backend: {request.param}\n", encoding="utf-8")
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    for who in ("alice", "bob"):
        team.be(who)
        realm, clone = RealmStore().create(name="Two", server_id="srv_two"), tmp_path / who / "clone"
        realm_path(realm.id).unlink()
        clone.parent.mkdir(parents=True, exist_ok=True)
        sync_git(clone).clone(f"file://{bare}", None)
        realm.id, realm.sync_manifest_ref, realm.workspace_ids = REALM, str(clone), []
        RealmStore().save(realm)
        WorkspaceStore().create(name=f"{who}'s", realm_id=REALM)
        PrefabStore.shared(REALM).write("p1", f'{{"v": 1, "id": "p1", "label": "{who}", "document": {{"nodes": []}}}}'.encode())
        for name in ("knots", "alike", f"{who}s"):
            skill = realm_skills_dir(realm) / name
            skill.mkdir(parents=True)
            whose = "the same" if name == "alike" else f"{who}'s"
            (skill / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\n{whose} words\n", encoding="utf-8")
    team.bare = bare
    return team


def _both_have_everything(two) -> None:
    """Bob pulled after Alice published: nothing of either is gone, and Bob's own part reaches Alice."""
    assert _skills() == {"knots": "alice's words", "alike": "the same words", "alices": "alice's words", "bobs": "bob's words"}
    kept = [file.read_text(encoding="utf-8") for file in (get_shared_skills_dir() / ".archive").rglob("SKILL.md")]
    assert ["bob's words" in text and "name: knots" in text for text in kept] == [True]
    assert b'"bob"' in PrefabStore.shared(REALM).read("p1")
    assert {"alice's", "bob's"} <= {workspace.name for workspace in WorkspaceStore().list_all()}
    _publish()
    assert len(_git(two.bare, "rev-list", "--max-parents=0", "main").split()) == 1
    two.be("alice")
    pull_realm_sync(REALM)
    assert {"alice's", "bob's"} <= {workspace.name for workspace in WorkspaceStore().list_all()}
    assert _skills() == {"knots": "alice's words", "alike": "the same words", "alices": "alice's words", "bobs": "bob's words"}


def test_a_team_that_published_first_is_seen_and_pulled(two):
    two.be("alice")
    _publish()
    two.be("bob")
    assert realm_sync_status(REALM)["behind"] == 1
    with pytest.raises(RealmSyncError) as refused:
        _publish()
    assert refused.value.code == "sync_behind"
    assert pull_realm_sync(REALM, dry_run=True)["state"] == "dry_run"
    assert pull_realm_sync(REALM)["dropped_local_changes"] == ["skills/knots"]
    _both_have_everything(two)


def _second_first_publish(two, monkeypatch) -> None:
    """Alice's push lands between Bob's fetch and Bob's push, so Bob's own first commit is refused."""
    two.be("alice")
    _publish()
    two.be("bob")
    with monkeypatch.context() as window:
        window.setattr(realm_publish, "_refresh_remote_tracking", lambda repo, credential=None: None)
        assert _refusal(_publish) == "sync_push_rejected"


def _refusal(call) -> str:
    with pytest.raises(RealmSyncError) as refused:
        call()
    return refused.value.code


def test_a_second_first_publish_comes_free_by_a_pull(two, monkeypatch):
    """Also when that pull breaks off just before the team's files are written."""
    two.be("bob")
    pull_realm_sync(REALM)  # the realm is still empty: no pull of the team's copy yet
    _second_first_publish(two, monkeypatch)
    git = type(sync_git(sync_repo_path(RealmStore().get(REALM))))
    with monkeypatch.context() as cut:
        def broken(self, *_args):
            raise RealmSyncError("cut_off", "cut off")
        cut.setattr(git, "fast_forward", broken)
        assert _refusal(lambda: pull_realm_sync(REALM)) == "cut_off"
        # Not even offline does a publish take what is missing now for deleted.
        cut.setattr(git, "fetch", broken)
        assert realm_sync_status(REALM)["behind"] == 1 and _refusal(_publish) == "sync_behind"
    pull_realm_sync(REALM)
    _both_have_everything(two)


def test_a_first_pull_gives_up_no_work_beside_the_realms(two, monkeypatch):
    _second_first_publish(two, monkeypatch)
    clone = sync_repo_path(RealmStore().get(REALM))
    for path in ("notes.md", "realms/realm_other/manifest.json"):
        (clone / path).parent.mkdir(parents=True, exist_ok=True)
        (clone / path).write_text("mine", encoding="utf-8")
        sync_git(clone).add([path])
        sync_git(clone).commit("mine")
        before, skills = _git(clone, "rev-parse", "HEAD"), _skills()
        assert _refusal(lambda: pull_realm_sync(REALM)) == "sync_remote_diverged"
        assert (_git(clone, "rev-parse", "HEAD"), _skills(), (clone / path).read_text(encoding="utf-8")) == (before, skills, "mine")
        _git(clone, "update-ref", "HEAD", "HEAD^")
        _git(clone, "reset", "-q")

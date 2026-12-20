"""Every realm has its own sync clone (RT-REALM-SYNC-ONE-CLONE-PER-REALM).

The clone used to be keyed by ``realm.server_id or "local"``: every realm of a server shared one working
tree and every server-less realm shared ``local``, so two realms could name different repositories but
not have different clones. Real ``git`` and bare repositories on disk throughout; the server realms take
the allow stub explicitly (the backend's membership answer is not what is under test).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import realm_sync_clone_dir
from agent_runtime.realm_kit import realm_sync_root
from agent_runtime.realms import publish_realm_sync, pull_realm_sync
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_kit import sync_repo_path
from agent_runtime.realm_kit import RealmMembershipProvider
from agent_runtime.store import RealmStore, WorkspaceStore

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

ALLOW = RealmMembershipProvider()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _bare(tmp_path: Path, name: str) -> Path:
    bare = tmp_path / f"{name}.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    seed = tmp_path / f"{name}-seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True, capture_output=True)
    _git(seed, "-c", "user.email=t@localhost", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "seed")
    _git(seed, "push", "-q", str(bare), "HEAD:main")
    return bare


def _server_realm(name: str, bare: Path, server_id: str = "srv_team"):
    realm = RealmStore().create(name=name, server_id=server_id)
    realm.sync_manifest_ref = bare.as_uri()
    realm = RealmStore().save(realm)
    WorkspaceStore().create(name=f"{name} desk", realm_id=realm.id)
    return realm


def _on(bare: Path) -> set[str]:
    return {line.split("/")[1] for line in _git(bare, "ls-tree", "-r", "--name-only", "main").splitlines()
            if line.startswith("realms/")}


def test_two_realms_of_one_server_bound_to_two_repositories_each_publish_and_pull(isolate_agent_runtime_root, tmp_path):
    """KILLING MUTATION: key ``sync_repo_path`` by ``realm.server_id or "local"`` again -> the second realm
    publishes into the first one's clone, so its subtree lands on the FIRST repository and its own stays
    empty, red."""
    first_bare, second_bare = _bare(tmp_path, "first"), _bare(tmp_path, "second")
    first, second = _server_realm("First", first_bare), _server_realm("Second", second_bare)

    assert publish_realm_sync(first.id, membership=ALLOW)["state"] == "published"
    assert publish_realm_sync(second.id, membership=ALLOW)["state"] == "published"

    assert _on(first_bare) == {roots.safe_path_token(first.id)}
    assert _on(second_bare) == {roots.safe_path_token(second.id)}
    first_clone, second_clone = (sync_repo_path(RealmStore().get(item.id)) for item in (first, second))
    assert first_clone != second_clone
    assert _git(first_clone, "config", "--get", "remote.origin.url") == first_bare.as_uri()
    assert _git(second_clone, "config", "--get", "remote.origin.url") == second_bare.as_uri()
    # Another member moves the second repository on; each realm pulls its own.
    peer = tmp_path / "peer"
    subprocess.run(["git", "clone", "-q", str(second_bare), str(peer)], check=True, capture_output=True)
    _git(peer, "-c", "user.email=p@localhost", "-c", "user.name=P", "commit", "-q", "--allow-empty", "-m", "peer")
    _git(peer, "push", "-q", "origin", "HEAD:main")
    pull_realm_sync(first.id, membership=ALLOW)
    pull_realm_sync(second.id, membership=ALLOW)
    assert _git(second_clone, "rev-parse", "HEAD") == _git(second_bare, "rev-parse", "main")
    assert _git(first_clone, "rev-parse", "HEAD") == _git(first_bare, "rev-parse", "main")


def test_a_server_less_realm_no_longer_shares_a_tree_with_the_players_other_local_realms(isolate_agent_runtime_root):
    one, two = RealmStore().create(name="One"), RealmStore().create(name="Two")
    for realm in (one, two):
        WorkspaceStore().create(name=f"{realm.name} desk", realm_id=realm.id)
        assert publish_realm_sync(realm.id)["changed"] is True

    one_clone, two_clone = sync_repo_path(one), sync_repo_path(two)
    assert one_clone == realm_sync_clone_dir(one.id) and two_clone == realm_sync_clone_dir(two.id)
    assert not (one_clone / "realms" / roots.safe_path_token(two.id)).exists()
    assert not (two_clone / "realms" / roots.safe_path_token(one.id)).exists()
    # The clone never lands in the realm's baseline folder, which already holds files.
    assert realm_sync_clone_dir(one.id) not in (realm_sync_root() / roots.safe_path_token(one.id)).parents
    assert not (realm_sync_root() / roots.safe_path_token(one.id) / ".git").exists()


def test_after_leaving_a_server_the_realms_publish_never_reaches_the_teams_repository(isolate_agent_runtime_root, tmp_path):
    """The realm's own clone carries the team's ``origin``: the leave drops it, so the now-local realm's next
    publish commits into a clone of its own. KILLING MUTATION: drop ``_drop_clone(realm_sync_clone_dir(
    realm.id))`` in ``make_realm_local`` -> the publish pushes the member's local work to the team, red."""
    from agent_runtime.realms import make_realm_local
    from agent_runtime.realm_kit import RealmRevokedReason

    bare = _bare(tmp_path, "team")
    realm = _server_realm("Team", bare)
    publish_realm_sync(realm.id, membership=ALLOW)
    team_head = _git(bare, "rev-parse", "main")

    make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)
    WorkspaceStore().create(name="Added after leaving", realm_id=realm.id)
    assert publish_realm_sync(realm.id)["changed"] is True

    assert _git(bare, "rev-parse", "main") == team_head
    assert _git(sync_repo_path(RealmStore().get(realm.id)), "remote") == ""


def _empty_bare(tmp_path: Path, name: str) -> Path:
    bare = tmp_path / f"{name}.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    return bare


def _credential_for(realm, git_url: str):
    from datetime import UTC, datetime, timedelta

    from agent_runtime.realm_kit import RealmSyncCredential

    return RealmSyncCredential.parse({
        "schema_version": 1, "realm_id": realm.id, "api_base": "https://api.test/api", "api_token": "t",
        "git_url": git_url, "git_authorization": "Basic dA==",
        "expires_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
    })


def test_a_server_realm_whose_repository_moved_publishes_to_the_new_one_with_its_unpublished_work(
    isolate_agent_runtime_root, tmp_path
):
    """Backend REALM-OWN-REPO-CHANGE-NOT-ANNOUNCED, hermes half: the server connects another repository; the
    next credential names it. The existing clone used to keep the OLD origin and publish there for good.

    KILLING MUTATION: make ``_follow_server_repository`` return at once -> the publish lands on the old
    repository and the new one stays empty, red.
    KILLING MUTATION: drop ``_take_server_credential_url`` -> the realm's ref never moves, red."""
    old_bare, new_bare = _bare(tmp_path, "old"), _empty_bare(tmp_path, "new")
    realm = _server_realm("Team", old_bare)
    publish_realm_sync(realm.id, membership=ALLOW)
    clone = sync_repo_path(RealmStore().get(realm.id))
    _git(clone, "-c", "user.email=t@localhost", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "never pushed")
    unpublished = _git(clone, "rev-parse", "HEAD")
    old_tip = _git(old_bare, "rev-parse", "main")

    WorkspaceStore().create(name="A second desk", realm_id=realm.id)
    publish_realm_sync(realm.id, membership=ALLOW, credential=_credential_for(realm, new_bare.as_uri()))

    assert RealmStore().get(realm.id).sync_manifest_ref == new_bare.as_uri()
    assert _git(clone, "config", "--get", "remote.origin.url") == new_bare.as_uri()
    assert _git(old_bare, "rev-parse", "main") == old_tip  # nothing more went to the old repository
    assert _git(new_bare, "merge-base", "--is-ancestor", unpublished, "main") == ""
    assert _on(new_bare) == {roots.safe_path_token(realm.id)}
    assert pull_realm_sync(realm.id, membership=ALLOW)["state"] == "pulled"


def test_a_moved_repository_that_collides_with_the_clone_is_refused_with_nothing_lost(isolate_agent_runtime_root, tmp_path):
    """The new repository holds another history touching the same realm subtree: refused, the old origin is
    put back (the next verb tries again), the clone's commits are where they were.

    KILLING MUTATION: drop the put-back in the refusal arm -> the clone is left with no origin, red."""
    old_bare = _bare(tmp_path, "old")
    realm = _server_realm("Team", old_bare)
    publish_realm_sync(realm.id, membership=ALLOW)
    clone = sync_repo_path(RealmStore().get(realm.id))
    head = _git(clone, "rev-parse", "HEAD")
    other = _empty_bare(tmp_path, "other")
    seed = tmp_path / "other-seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True, capture_output=True)
    (seed / "realms" / roots.safe_path_token(realm.id)).mkdir(parents=True)
    (seed / "realms" / roots.safe_path_token(realm.id) / "manifest.json").write_text("{}\n", encoding="utf-8")
    _git(seed, "add", "-A")
    _git(seed, "-c", "user.email=t@localhost", "-c", "user.name=T", "commit", "-q", "-m", "someone else's")
    _git(seed, "push", "-q", str(other), "HEAD:main")

    with pytest.raises(RealmSyncError) as refused:
        publish_realm_sync(realm.id, membership=ALLOW, credential=_credential_for(realm, other.as_uri()))

    assert refused.value.code == "sync_remote_diverged"
    assert _git(clone, "config", "--get", "remote.origin.url") == old_bare.as_uri()
    assert _git(clone, "rev-parse", "HEAD") == head


def _moved_with_unpublished_work(tmp_path: Path):
    """A server realm published once to ``old``, then a commit only this machine holds, then the realm moves to
    the EMPTY ``new`` (RT-REALM-SYNC-PULL-PUBLISHES-INTO-A-MOVED-REPO)."""
    old_bare, new_bare = _bare(tmp_path, "old"), _empty_bare(tmp_path, "new")
    realm = _server_realm("Team", old_bare)
    publish_realm_sync(realm.id, membership=ALLOW)
    clone = sync_repo_path(RealmStore().get(realm.id))
    _git(clone, "-c", "user.email=t@localhost", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "never pushed")
    return realm, clone, new_bare, _git(clone, "rev-parse", "HEAD")


def _empty(bare: Path) -> bool:
    return _git(bare, "for-each-ref", "refs/heads") == ""


@pytest.mark.parametrize("verb", ["pull", "dry_run_pull", "status"])
def test_no_read_or_pull_of_a_moved_realm_shares_the_members_unpublished_work(
    isolate_agent_runtime_root, tmp_path, verb
):
    """RT-REALM-SYNC-PULL-PUBLISHES-INTO-A-MOVED-REPO (seen live 2026-11-14, w1114a-realmlive): under "Ask me
    first", a Pull after the realm moved to an empty repository pushed the member's unpublished commit there.
    A Pull, a dry-run Pull and a status read ("Check now") follow the move but push nothing; the clone reads
    ``ahead`` (work waiting to publish), and the member's own Publish is what carries it.

    Red on the old code: all three left ``new`` holding the unpublished commit (``Adoption.ADDED_PUSHED``).
    Owner RULED 2026-11-14: no seeding exception, an empty new repository included; the verb issues no push.
    KILLING MUTATION: pass ``push_into_empty=True`` in ``_follow_server_repository`` -> a ``push`` is recorded and
    ``new`` is seeded by the read, red.
    KILLING MUTATION: drop the no-upstream arm of ``_git_state`` -> the moved clone reads ``in_sync`` and the
    unchanged Publish below pushes nothing, red."""
    from agent_runtime.realms.sync.realm_sync import realm_sync_status

    from agent_runtime.realm_kit import git_program as sync_git

    realm, clone, new_bare, unpublished = _moved_with_unpublished_work(tmp_path)
    credential = _credential_for(realm, new_bare.as_uri())
    commits = int(_git(clone, "rev-list", "--count", "HEAD"))  # the new repository holds none of them
    issued: list[tuple[str, ...]] = []
    real = sync_git.run_sync_git

    def recording(args, **kwargs):
        issued.append(tuple(args))
        return real(args, **kwargs)

    with pytest.MonkeyPatch.context() as scoped:  # scoped: never unwind the runtime-root pins
        scoped.setattr(sync_git, "run_sync_git", recording)
        if verb == "status":
            answer = realm_sync_status(realm.id, membership=ALLOW, credential=credential)
            assert answer["ahead"] == commits
        else:
            answer = pull_realm_sync(realm.id, membership=ALLOW, credential=credential, dry_run=verb == "dry_run_pull")

    expected = tmp_path / "old.git" if verb == "dry_run_pull" else new_bare
    assert _git(clone, "config", "--get", "remote.origin.url") == expected.as_uri()
    assert not [args for args in issued if "push" in args]  # the follow re-points and fetches, nothing more
    assert _empty(new_bare)  # ...and shared nothing
    assert _git(clone, "rev-parse", "HEAD") == unpublished
    assert answer["ahead"] == commits if verb != "status" else answer["state"] == "ahead"

    publish_realm_sync(realm.id, membership=ALLOW, credential=credential)
    assert _git(new_bare, "merge-base", "--is-ancestor", unpublished, "main") == ""

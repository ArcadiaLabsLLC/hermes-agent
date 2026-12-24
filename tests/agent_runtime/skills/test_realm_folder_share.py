"""A realm's folder skills, read and shared into, at the consumer's door (the serve's methods): Share moves a local
skill's folder into the realm's skills folder and every agent, instance and workspace pointing at it follows; a
package that may not leave this machine, or a name the realm's folder already holds, is refused with nothing moved;
the realm-folder read lists each skill with its pointer and whether the clone holds an uncommitted change to it
(row RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.agent_runtime.realm_reviews import reviewed
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_git import realm_skills_dir
from agent_runtime.store import RealmStore, WorkspaceStore

pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": method, "params": reviewed(method, params)})


def _skill(folder: Path, name: str, body: str) -> Path:
    manifest = folder / name / "SKILL.md"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(f"---\nname: {name}\ndescription: {body}\n---\n{body}\n", encoding="utf-8")
    return manifest


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _cloned_realm(tmp_path: Path, name: str = "realm-clone"):
    """A server-less realm whose synced clone is a local repository on this machine."""
    repo = tmp_path / name
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True, text=True)
    _git(repo, "config", "user.email", "realm-test@localhost")
    _git(repo, "config", "user.name", "Realm Test")
    realm = RealmStore().create(name="Team")
    realm.sync_manifest_ref = str(repo)
    return RealmStore().save(realm), repo


def _persona(skills: list[str]):
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona

    return AgentStore().save(AgentPersona(
        id="qa", display_name="QA", role="qa", hermes_profile="qa", skills=skills,
    ))


def test_sharing_a_local_skill_moves_it_and_every_agent_pointing_at_it_follows(tmp_path):
    """KILLING MUTATION (run 2026-12-11): skip ``repoint_agents(pointer, new)`` in ``share_skill_into_realm`` ->
    the reply's ``agents_repointed`` is 0 (and the persona keeps ``local/review``), red."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.skills import resolve_skill, skill_pointer_scope, skill_pointers, skill_search_roots

    realm, _repo = _cloned_realm(tmp_path)
    _skill(get_shared_skills_dir(), "review", "mine")
    _persona(["local/triage", "local/review"])
    workspace = WorkspaceStore().create(name="Roadmap", realm_id=realm.id)
    workspace.skills = ["local/review"]
    WorkspaceStore().save(workspace)

    reply = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    new = f"realm/{realm.id}/review"
    assert "result" in reply, reply
    assert reply["result"]["effect"] == "install_references"
    assert {k: reply["result"][k] for k in ("old", "new", "agents_repointed", "workspaces_repointed")} == {
        "old": {"pointer": "local/review", "skill": "review", "source": "local"},
        "new": {"pointer": new, "skill": "review", "source": realm.id},
        "agents_repointed": 1, "workspaces_repointed": 1,
    }
    assert AgentStore().get("qa").skills == ["local/triage", new]
    assert WorkspaceStore().get(workspace.id).skills == [new]
    assert not (get_shared_skills_dir() / "review").exists()
    with skill_pointer_scope(skill_pointers(AgentStore().get("qa").skills)):
        loaded = resolve_skill("review", roots=skill_search_roots())
    assert loaded.candidate.skill_md.resolve() == (realm_skills_dir(realm) / "review" / "SKILL.md").resolve()


def test_a_package_holding_a_secret_stays_on_this_machine(tmp_path):
    """KILLING MUTATION (run 2026-12-11): skip the ``share_refusal`` check in ``share_skill_into_realm`` -> the
    share answers a result (``KeyError: 'error'``) and the package moves into the realm folder, red."""
    realm, _repo = _cloned_realm(tmp_path)
    leak = _skill(get_shared_skills_dir(), "review", "mine").parent / "references" / "notes.md"
    leak.parent.mkdir()
    leak.write_text('api_key = "sk-test-secret-value-123456"\n', encoding="utf-8")
    _persona(["local/review"])

    reply = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    assert (reply["error"]["data"]["reason"], reply["error"]["data"]["detail"]) == ("skill_stays_local",
                                                                                   "package_refused")
    assert (get_shared_skills_dir() / "review" / "SKILL.md").is_file()
    assert not (realm_skills_dir(realm) / "review").exists()


def test_a_name_the_realm_folder_holds_is_not_shared_over(tmp_path):
    """KILLING MUTATION (run 2026-12-11): skip the occupancy check in ``share_skill_into_realm`` -> the share
    answers a result (``KeyError: 'error'``), the local folder moved into the realm's ``review``, red."""
    from agent_runtime.agents import AgentStore

    realm, _repo = _cloned_realm(tmp_path)
    _skill(get_shared_skills_dir(), "review", "mine")
    theirs = _skill(realm_skills_dir(realm), "review", "the realm's")
    _persona(["local/review"])

    reply = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    assert reply["error"]["data"]["reason"] == "skill_name_taken"
    assert "the realm's" in theirs.read_text(encoding="utf-8")
    assert (get_shared_skills_dir() / "review" / "SKILL.md").is_file()
    assert AgentStore().get("qa").skills == ["local/review"]


def test_the_realm_folder_read_lists_each_skill_with_its_pointer_and_change(tmp_path):
    """KILLING MUTATION (run 2026-12-11): ``realm_folder_skills`` reads no drift (an empty changed set) -> the
    freshly shared ``review`` answers ``changed: False``, red."""
    realm, repo = _cloned_realm(tmp_path)
    _skill(realm_skills_dir(realm), "kit", "the team kit")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "kit")
    _skill(get_shared_skills_dir(), "review", "mine")
    assert "result" in _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    listed = _rpc("runtime.realm.skills.list", realm_id=realm.id)["result"]

    assert listed["cloned"]
    assert {k: listed[k] for k in ("realm_id", "skills")} == {"realm_id": realm.id, "skills": [
        {"pointer": f"realm/{realm.id}/kit", "skill": "kit", "source": realm.id, "description": "the team kit",
         "changed": False},
        {"pointer": f"realm/{realm.id}/review", "skill": "review", "source": realm.id, "description": "mine",
         "changed": True},
    ]}
    assert _rpc("runtime.realm.skills.list", realm_id="realm_nobody")["error"]["data"]["reason"] == "not_found"
    uncloned = RealmStore().create(name="Elsewhere")
    assert _rpc("runtime.realm.skills.list", realm_id=uncloned.id)["result"]["skills"] == []


def test_a_changed_skill_or_reference_cannot_be_moved_under_the_previous_review(tmp_path):
    from tests.agent_runtime.realm_reviews import call
    realm, _ = _cloned_realm(tmp_path)
    package = _skill(get_shared_skills_dir(), "review", "one")
    p = reviewed("runtime.realm.skills.list", dict(realm_id=realm.id))
    p.update(pointer="local/review")
    review = call("skills.share", **p, dry_run=True)["result"]
    assert package.exists() and review["agents_affected"] == 0
    _persona(["local/review"])
    write = dict(p, dry_run=False, expected_share_revision=review["share_revision"])
    assert call("skills.share", **write)["error"]["data"]["reason"] == "row_changed"
    fresh = call("skills.share", **p, dry_run=True)["result"]
    write["expected_share_revision"] = fresh["share_revision"]
    _skill(get_shared_skills_dir(), "review", "two")
    assert call("skills.share", **write)["error"]["data"]["reason"] == "row_changed"
    assert package.exists()


def test_retired_package_cleanup_cannot_undo_committed_references(tmp_path, monkeypatch):
    import shutil
    from agent_runtime.agents import AgentStore

    realm, _ = _cloned_realm(tmp_path)
    _skill(get_shared_skills_dir(), "review", "Inspect the change")
    _persona(["local/review"])
    remove = shutil.rmtree
    denied = []

    def blocked(path, *args, **kwargs):
        if Path(path).parent == get_shared_skills_dir() and Path(path).name.startswith(".sharing-"):
            denied.append(path)
            raise PermissionError
        return remove(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", blocked)
    reply = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")
    assert denied
    assert "result" in reply, reply
    assert AgentStore().get("qa").skills == [f"realm/{realm.id}/review"]
    assert (realm_skills_dir(realm) / "review" / "SKILL.md").is_file()
    assert not (get_shared_skills_dir() / "review").exists()


def test_a_skill_of_one_realm_shared_into_another_is_copied_and_nothing_moves(tmp_path):
    """KILLING MUTATION: retire the source as a move does -> the first realm's folder is gone."""
    from agent_runtime.agents import AgentStore

    (first, _), (second, _) = _cloned_realm(tmp_path), _cloned_realm(tmp_path, "second")
    source = _skill(realm_skills_dir(first), "review", "the team's")
    pointer = f"realm/{first.id}/review"
    _persona([pointer])

    reply = _rpc("runtime.realm.skills.share", realm_id=second.id, pointer=pointer)["result"]

    assert (reply["copied"], reply["agents_repointed"], reply["workspaces_repointed"]) == (True, 0, 0)
    assert reply["new"]["pointer"] == f"realm/{second.id}/review"
    copy = realm_skills_dir(second) / "review"
    assert (copy / "SKILL.md").read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert AgentStore().get("qa").skills == [pointer]
    assert [path.name for path in copy.parent.iterdir()] == ["review"]  # the other realm's members learn no origin
    for realm in (first, second):  # its own realm, and one that holds the name now
        again = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer=pointer)
        assert again["error"]["data"]["reason"] == "skill_name_taken"


@pytest.mark.parametrize("sent", [False, True], ids=["not sent", "sent"])
def test_an_agents_unpublished_change_is_not_published_by_a_copy(tmp_path, sent):
    """KILLING MUTATION: note the copy as the person's always -> nobody is asked about what an agent wrote."""
    from agent_runtime.realm_sync import realm_sync_status

    (first, repo), (second, _) = _cloned_realm(tmp_path), _cloned_realm(tmp_path, "second")
    _skill(realm_skills_dir(first), "review", "by an agent")
    if sent:
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", "review")
    assert "result" in _rpc("runtime.realm.skills.share", realm_id=second.id, pointer=f"realm/{first.id}/review")
    asked = [row["skill"] for row in realm_sync_status(second.id)["agent_skills"]]
    assert asked == ([] if sent else ["review"])


def test_a_copy_says_how_far_it_and_its_origin_moved_apart(tmp_path):
    """KILLING MUTATION: compare the two folders alone -> every difference reads as both changed."""
    import shutil

    (first, _), (second, _) = _cloned_realm(tmp_path), _cloned_realm(tmp_path, "second")
    theirs, ours = realm_skills_dir(first), realm_skills_dir(second)
    _skill(theirs, "review", "v1")
    pointer = f"realm/{first.id}/review"
    assert "result" in _rpc("runtime.realm.skills.share", realm_id=second.id, pointer=pointer)

    def state():
        answer = _rpc("runtime.skills.links.list")["result"]
        assert answer["complete"] is True
        return [(link["copy"]["pointer"], link["origin"]["pointer"], link["state"]) for link in answer["links"]]

    told = []
    for folder, text in ((theirs, "v1"), (theirs, "v2"), (ours, "v3"), (theirs, "v1"), (ours, "v1")):
        _skill(folder, "review", text)
        told.append(state())
    assert told == [[(f"realm/{second.id}/review", pointer, word)] for word in (
        "same", "origin_changed", "both_changed", "copy_changed", "same")]
    shutil.rmtree(theirs / "review")
    assert state()[0][2] == "origin_gone"
    shutil.rmtree(ours / "review")
    assert state() == []


@pytest.fixture
def linked(tmp_path):
    """``review``, published in one realm and copied into another: ``(the first realm's id, its skills, the second's)``."""
    (first, repo), (second, copy_repo) = _cloned_realm(tmp_path), _cloned_realm(tmp_path, "second")
    _skill(realm_skills_dir(first), "review", "v1")
    pointer = f"realm/{first.id}/review"
    assert "result" in _rpc("runtime.realm.skills.share", realm_id=second.id, pointer=pointer)
    for clone in (repo, copy_repo):
        _git(clone, "add", "-A")
        _git(clone, "commit", "-m", "v1")
    return first, second, repo


@pytest.mark.parametrize("known", [False, True], ids=["an agent's text", "published text"])
def test_a_sync_brings_one_side_in_step_and_publishes_nothing(linked, known):
    """KILLING MUTATION: note the written skill as the person's always -> nobody is asked about what an agent wrote."""
    from agent_runtime.realm_sync import realm_sync_status
    from tests.agent_runtime.realm_reviews import call

    first, second, repo = linked
    manifest = _skill(realm_skills_dir(first), "review", "v2")
    (manifest.parent / "notes.md").write_text("new", encoding="utf-8")
    if known:
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", "v2")
    asked = reviewed("runtime.realm.skills.list", dict(realm_id=second.id)) | {"pointer": f"realm/{first.id}/review"}
    shown = call("skills.sync", **asked, dry_run=True)["result"]
    assert shown["unpublished"] is False
    assert shown["files"] == 2 and [row["path"] for row in shown["diff"]] == ["SKILL.md", "notes.md"]
    assert "-v1" in shown["diff"][0]["text"] and "+v2" in shown["diff"][0]["text"]
    copy = realm_skills_dir(second) / "review"
    assert "v1" in (copy / "SKILL.md").read_text(encoding="utf-8")  # a preview writes nothing

    assert "result" in _rpc("runtime.realm.skills.sync", realm_id=second.id, pointer=f"realm/{first.id}/review")
    assert (copy / "SKILL.md").read_bytes() == manifest.read_bytes() and (copy / "notes.md").is_file()
    assert [path.name for path in copy.parent.iterdir()] == ["review"]
    assert _rpc("runtime.skills.links.list")["result"]["links"][0]["state"] == "same"
    status = realm_sync_status(second.id)
    assert status["unpublished_changes"] is True  # the realm's own publish sends it
    assert [row["skill"] for row in status["agent_skills"]] == ([] if known else ["review"])

    # What the sync wrote was never published, and neither is what the person writes now.
    assert call("skills.sync", **asked, dry_run=True)["result"]["unpublished"] is True
    _skill(realm_skills_dir(second), "review", "v3")  # and the other way
    assert "result" in _rpc("runtime.realm.skills.sync", realm_id=first.id, pointer=f"realm/{second.id}/review")
    assert "v3" in manifest.read_text(encoding="utf-8")


def test_a_sync_is_refused_once_either_side_moved(linked, monkeypatch):
    """KILLING MUTATION: skip the comparison with what was shown, or judge the old folder before it is moved -> what
    was written since is lost."""
    from tests.agent_runtime.realm_reviews import call

    first, second, _repo = linked
    theirs, ours = realm_skills_dir(first), realm_skills_dir(second)
    _skill(theirs, "review", "v2")

    def ready():
        return reviewed("runtime.realm.skills.sync", dict(realm_id=second.id, pointer=f"realm/{first.id}/review"))

    for folder, text in ((theirs, "v3"), (ours, "mine")):
        stale = ready()
        _skill(folder, "review", text)
        assert call("skills.sync", **stale)["error"]["data"]["reason"] == "row_changed"
    pressed, rename = ready(), Path.rename

    def written_just_before(folder, to):  # an agent writes after the last look, before the old folder is moved away
        if folder == ours / "review" and to.name == "replaced":
            _skill(ours, "review", "just now")
        return rename(folder, to)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", written_just_before)
        assert call("skills.sync", **pressed)["error"]["data"]["reason"] == "row_changed"
    assert "just now" in (ours / "review" / "SKILL.md").read_text(encoding="utf-8")
    assert [path.name for path in ours.iterdir()] == ["review"]

    _skill(theirs, "other", "x")
    _skill(ours, "other", "y")
    apart = _rpc("runtime.realm.skills.sync", realm_id=second.id, pointer=f"realm/{first.id}/other")
    assert apart["error"]["data"]["reason"] == "skill_not_linked"


def test_a_sync_cut_off_between_its_renames_loses_no_skill(linked, monkeypatch):
    """KILLING MUTATION: put nothing back -> the realm's next publish would send a deletion."""
    import shutil

    from agent_runtime.realm_sync import skill_store_drift_items
    from agent_runtime.realms.membership import realm_sharing

    first, second, _repo = linked
    _skill(realm_skills_dir(first), "review", "v2")
    skill, read = realm_skills_dir(second) / "review", realm_sharing.tree_digest

    def drift():  # a real clone keeps the scratch folder out of git; this one is bare of that
        return [item.kind for item in skill_store_drift_items(second.id) if item.item_key == "review"]

    def killed(folder):
        if folder.name == "replaced":
            raise KeyboardInterrupt
        return read(folder)

    def cut_off():
        params = reviewed("runtime.realm.skills.sync", dict(realm_id=second.id, pointer=f"realm/{first.id}/review"))
        with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
            patch.setattr(realm_sharing, "tree_digest", killed)
            serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": "runtime.realm.skills.sync", "params": params})
        assert not skill.exists()

    cut_off()
    assert drift() == [] and "v1" in (skill / "SKILL.md").read_text(encoding="utf-8")
    assert [path.name for path in skill.parent.iterdir()] == ["review"]
    cut_off()
    assert _rpc("runtime.skills.links.list")["result"]["links"][0]["state"] == "origin_changed"
    cut_off()
    _skill(skill.parent, "review", "made since")
    assert drift() == ["changed"]
    assert "made since" in (skill / "SKILL.md").read_text(encoding="utf-8")
    shutil.rmtree(skill)
    assert drift() == ["removed"]  # the person's own deletion stays one

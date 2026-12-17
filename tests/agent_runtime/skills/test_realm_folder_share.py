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
from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realms import realm_skills_dir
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


def _cloned_realm(tmp_path: Path):
    """A server-less realm whose synced clone is a local repository on this machine."""
    repo = tmp_path / "realm-clone"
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
        id="qa", display_name="QA", role="qa", model=None, provider=None, api_mode=None,
        system_prompt_path="", hermes_profile="qa", skills=skills,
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

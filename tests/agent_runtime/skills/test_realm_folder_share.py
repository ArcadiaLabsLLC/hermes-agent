"""A realm's folder skills, read and shared into, at the consumer's door (the serve's methods): Share copies a skill's
folder into the realm's skills folder, the realm's own agents and workspaces use the copy and everybody else keeps the
person's; a package that may not leave this machine, or a name the realm's folder already holds, is refused;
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


def _held(name="review"):
    return (get_shared_skills_dir() / name / "SKILL.md").read_text(encoding="utf-8")


def _seat(instance_id, workspace_id, skills=None):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import PersonaInstance

    return PersonaInstanceStore().write(PersonaInstance(
        id=instance_id, persona_id="qa", role="qa", display_name="QA", runtime_root="", workspace_id=workspace_id, skill_overrides=skills))


def _workspace(name, realm_id=None, skills=("local/review",)):
    workspace = WorkspaceStore().create(name=name, realm_id=realm_id)
    workspace.skills = list(skills)
    return WorkspaceStore().save(workspace)


def _points():
    """What the agent, each of its seats and each workspace point at."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore

    return {"qa": AgentStore().get("qa").skills,
            **{seat.id: seat.skill_overrides for seat in PersonaInstanceStore().list_all()},
            **{workspace.name: workspace.skills for workspace in WorkspaceStore().list_all() if workspace.skills}}


def test_sharing_your_own_skill_leaves_it_with_you_and_the_realms_agents_use_the_copy(tmp_path):
    """KILLING MUTATIONS: skip ``repoint()`` in ``share_skill_into_realm`` -> the realm's agent keeps ``local/review``;
    rename the source away after the copy -> the person's own is gone."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.realm_kit import copied_skills
    from agent_runtime.skills import resolve_skill, skill_pointer_scope, skill_pointers, skill_search_roots

    realm, _repo = _cloned_realm(tmp_path)
    _skill(get_shared_skills_dir(), "review", "mine")
    text = _held()
    _persona(["local/triage", "local/review"])
    team = _workspace("Roadmap", realm.id)
    _workspace("Private")
    _seat("seat_team", team.id)

    reply = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    new = f"realm/{realm.id}/review"
    assert "result" in reply, reply
    assert {k: reply["result"][k] for k in ("old", "new", "agents_repointed", "workspaces_repointed", "copied")} == {
        "old": {"pointer": "local/review", "skill": "review", "source": "local"},
        "new": {"pointer": new, "skill": "review", "source": realm.id},
        "agents_repointed": 1, "workspaces_repointed": 1, "copied": True,
    }
    assert _points() == {"qa": ["local/triage", new], "seat_team": None, "Roadmap": [new], "Private": ["local/review"]}
    assert _held() == text
    assert [(skill, record["pointer"]) for skill, record in copied_skills(realm.id)] == [("review", "local/review")]
    with skill_pointer_scope(skill_pointers(AgentStore().get("qa").skills)):
        loaded = resolve_skill("review", roots=skill_search_roots())
    assert loaded.candidate.skill_md.resolve() == (realm_skills_dir(realm) / "review" / "SKILL.md").resolve()


@pytest.mark.parametrize("elsewhere", ["another realm", "no realm"])
def test_an_agent_that_also_works_elsewhere_keeps_the_persons_own(tmp_path, elsewhere):
    """KILLING MUTATION: leave ``outside`` out of ``repoint_for_share`` -> the agent follows everywhere."""
    realm, _repo = _cloned_realm(tmp_path)
    other = _cloned_realm(tmp_path, "second")[0].id if elsewhere == "another realm" else None
    _skill(get_shared_skills_dir(), "review", "mine")
    _persona(["local/triage", "local/review"])
    team, outside = _workspace("Roadmap", realm.id, ()), _workspace("Elsewhere", other)
    _seat("seat_team", team.id)
    _seat("seat_team_own_list", team.id, ["local/review"])
    _seat("seat_team_other_list", team.id, ["local/triage"])
    _seat("seat_elsewhere", outside.id)
    _seat("seat_elsewhere_own_list", outside.id, ["local/review"])

    assert _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")["result"]["agents_repointed"] == 2

    new = f"realm/{realm.id}/review"
    assert _points() == {
        "qa": ["local/triage", "local/review"], "seat_team": ["local/triage", new], "seat_team_own_list": [new],
        "seat_team_other_list": ["local/triage"], "seat_elsewhere": None, "seat_elsewhere_own_list": ["local/review"],
        "Elsewhere": ["local/review"]}

    # The realm publishes the agent with the copy, the one its members have; a pull leaves this computer's list.
    from agent_runtime.realm_families import adopt_persona_def, local_persona_bodies

    published = local_persona_bodies(["qa"], realm_id=realm.id)["qa"]
    assert published["skills"] == ["local/triage", f"realm/{realm.id}/review"]
    adopt_persona_def("qa", published | {"display_name": "Renamed"}, realm_id=realm.id, settings_travel=False)
    assert _points()["qa"] == ["local/triage", "local/review"]


@pytest.mark.parametrize("fails", ["the copy", "a list"])
def test_a_share_that_fails_halfway_leaves_your_skill_and_every_list_as_they_were(tmp_path, monkeypatch, fails):
    """KILLING MUTATIONS: leave the copy standing when what follows fails -> the realm holds a half shared skill; write
    the lists outside the transaction -> the workspace keeps the new pointer."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.realms.membership import skill_share

    realm, _repo = _cloned_realm(tmp_path)
    _skill(get_shared_skills_dir(), "review", "mine")
    text = _held()
    _persona(["local/review"])
    _seat("seat_team", _workspace("Roadmap", realm.id).id)
    before = _points()

    def broken(*_args, **_kwargs):
        raise OSError("disk full")

    if fails == "the copy":
        monkeypatch.setattr(skill_share.shutil, "copytree", broken)
    else:
        monkeypatch.setattr(AgentStore, "save", broken)
    reply = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    assert reply["error"]["data"]["reason"] == "share_incomplete"
    assert (_held(), _points()) == (text, before)
    assert not (realm_skills_dir(realm) / "review").exists()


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


def test_a_changed_skill_or_reference_is_not_shared_under_the_previous_review(tmp_path):
    from tests.agent_runtime.realm_reviews import call
    realm, _ = _cloned_realm(tmp_path)
    package = _skill(get_shared_skills_dir(), "review", "one")
    team = _workspace("Roadmap", realm.id, ())
    p = reviewed("runtime.realm.skills.list", dict(realm_id=realm.id))
    p.update(pointer="local/review")
    review = call("skills.share", **p, dry_run=True)["result"]
    assert package.exists() and review["agents_affected"] == 0
    _persona(["local/review"])
    _seat("seat_team", team.id)
    write = dict(p, dry_run=False, expected_share_revision=review["share_revision"])
    assert call("skills.share", **write)["error"]["data"]["reason"] == "row_changed"
    fresh = call("skills.share", **p, dry_run=True)["result"]
    assert fresh["agents_affected"] == 1
    write["expected_share_revision"] = fresh["share_revision"]
    _skill(get_shared_skills_dir(), "review", "two")
    assert call("skills.share", **write)["error"]["data"]["reason"] == "row_changed"
    assert not (realm_skills_dir(realm) / "review").exists()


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


def test_the_realms_changed_copy_is_taken_or_not(tmp_path):
    """KILLING MUTATIONS: note nothing when the person keeps their own -> it is told of for ever; write without
    comparing -> what nobody was shown is taken; archive nothing -> the replaced words are gone."""
    from agent_runtime.realm_sync import realm_sync_status
    from tests.agent_runtime.realm_reviews import call

    realm, _repo = _cloned_realm(tmp_path)
    pointer, copies = {"realm_id": realm.id, "pointer": "local/review"}, realm_skills_dir(realm)
    _skill(get_shared_skills_dir(), "review", "mine")
    assert "result" in _rpc("runtime.realm.skills.share", **pointer)

    def link():
        [row] = _rpc("runtime.skills.links.list")["result"]["links"]
        assert (row["copy"]["source"], row["origin"]["pointer"]) == (realm.id, "local/review")
        return row["state"], row["copy_saved_here"]

    def settle(choice):
        return _rpc("runtime.realm.skills.settle", **pointer, choice=choice)

    assert link() == ("same", True)
    _skill(copies, "review", "theirs")
    assert link() == ("copy_changed", False)
    assert settle("mine")["result"]["archived_to"] is None
    assert link()[0] == "origin_changed" and "mine" in _held()
    _skill(copies, "review", "theirs again")
    assert link()[0] == "both_changed"

    stale = reviewed("runtime.realm.skills.settle", pointer | {"choice": "realm"})
    _skill(get_shared_skills_dir(), "review", "mine since")
    assert call("skills.settle", **stale)["error"]["data"]["reason"] == "row_changed"
    shown = call("skills.settle", **{k: v for k, v in stale.items() if k not in ("choice", "expected_link_revision")}
                 | {"dry_run": True})["result"]
    assert "-mine since" in shown["diff"][0]["text"] and "+theirs again" in shown["diff"][0]["text"]
    taken = settle("realm")["result"]
    assert "theirs again" in _held() and link()[0] == "same"
    assert "mine since" in (get_shared_skills_dir() / taken["archived_to"] / "SKILL.md").read_text(encoding="utf-8")
    row = next(row for row in realm_sync_status(realm.id)["kept_skills"] if row["archived_to"] == taken["archived_to"])
    assert (row["skill"], row["own"]) == ("review", True)
    back = _rpc("runtime.realm.skills.put_back", realm_id=realm.id, archived_to=row["archived_to"])["result"]
    assert "mine since" in _held() and link()[0] == "origin_changed" and back["own"] is True
    assert "theirs again" in (get_shared_skills_dir() / back["archived_to"] / "SKILL.md").read_text(encoding="utf-8")
    assert "theirs again" in (copies / "review" / "SKILL.md").read_text(encoding="utf-8")
    assert settle("neither")["error"]["data"]["reason"] == "invalid_request"

    # And the other way: the person's own text goes into the realm's copy, on this computer.
    _skill(get_shared_skills_dir(), "review", "mine at last")
    assert "result" in _rpc("runtime.realm.skills.sync", **pointer)
    assert "mine at last" in (copies / "review" / "SKILL.md").read_text(encoding="utf-8") and link() == ("same", True)


def test_a_take_that_fails_leaves_your_own_skill(tmp_path, monkeypatch):
    """KILLING MUTATIONS: move the folder to the archive instead of a copy of it -> the skill has no folder any more;
    judge the old folder no more once it is moved -> words written at the last moment are replaced; take a skill that is
    no copy of yours -> a namesake writes over it."""
    realm, _repo = _cloned_realm(tmp_path)
    pointer = {"realm_id": realm.id, "pointer": "local/review"}
    _skill(get_shared_skills_dir(), "review", "mine")
    assert "result" in _rpc("runtime.realm.skills.share", **pointer)
    _skill(realm_skills_dir(realm), "review", "theirs")
    ready, rename = reviewed("runtime.realm.skills.settle", pointer | {"choice": "realm"}), Path.rename

    def no_room(folder, to):
        if folder.name == "package":
            raise OSError("no room")
        return rename(folder, to)

    def written_just_before(folder, to):
        if to.name == "replaced":
            _skill(get_shared_skills_dir(), "review", "just now")
        return rename(folder, to)

    for fails, text in ((no_room, "mine"), (written_just_before, "just now")):
        with monkeypatch.context() as patch:
            patch.setattr(Path, "rename", fails)
            assert "error" in serve_rpc.handle_request(
                {"jsonrpc": "2.0", "id": "t", "method": "runtime.realm.skills.settle", "params": ready})
        assert text in _held()
    assert _rpc("runtime.skills.links.list")["result"]["links"][0]["state"] == "both_changed"

    _skill(get_shared_skills_dir(), "namesake", "mine")
    _skill(realm_skills_dir(realm), "namesake", "theirs")
    apart = _rpc("runtime.realm.skills.settle", realm_id=realm.id, pointer="local/namesake", choice="realm")
    assert apart["error"]["data"]["reason"] == "skill_not_linked"

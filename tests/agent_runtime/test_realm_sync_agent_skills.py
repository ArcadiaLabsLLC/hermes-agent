"""A changed shared skill that is not known to be the person's waits for a publish that names what they were shown."""

from __future__ import annotations

import os
import time

import pytest

from agent_runtime.realm_git import skill_folder_content, sync_git
from agent_runtime.realm_kit import RealmSyncError, note_person_saved
from agent_runtime.realm_sync import publish_realm_sync, realm_sync_status
from agent_runtime.realm_sync import publish as realm_publish
from agent_runtime.skill_review import skill_modes
from agent_runtime.store import WorkspaceStore
from tests.agent_runtime.test_realm_sync import _git_in, _realm_with_remote


def _write(folder, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {folder.name}\n---\n{text}\n", encoding="utf-8")


@pytest.fixture(params=["binary", "dulwich"])
def team(request, isolate_agent_runtime_root, tmp_path, monkeypatch):
    """A published realm with the skill ``review``: ``(realm, repo, its skills folder)``. The phone's git too."""
    realm, repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="WS", realm_id=realm.id)
    skills = repo / "realms" / realm.id / "skills"
    _write(skills / "review", "v1")
    _say(realm, skills / "review")
    publish_realm_sync(realm.id)
    if request.param == "dulwich":
        from agent_runtime.realm_git import git_plumbing

        monkeypatch.setattr(git_plumbing, "sync_git_backend", lambda: git_plumbing.SyncGitBackend.DULWICH)
    return realm, repo, skills


def _say(realm, folder):
    note_person_saved(realm.id, folder.name, skill_folder_content(folder))


def _sent(repo, realm, skill):
    return _git_in(repo, "show", f"@{{u}}:realms/{realm.id}/skills/{skill}/SKILL.md").stdout.splitlines()[-1]


def _asked(realm):
    return {row["skill"]: row for row in realm_sync_status(realm.id)["agent_skills"]}


def test_a_change_nobody_is_known_for_waits(team):
    realm, repo, skills = team
    _write(skills / "review", "by a terminal")
    status = realm_sync_status(realm.id)
    assert (status["unpublished_changes"], status["unpublished_without_agent_skills"]) == (True, False)
    [row] = status["agent_skills"]
    assert (row["skill"], row["by_agent"], row["files"]) == ("review", False, 1)
    assert "+by a terminal" in row["diff"][0]["text"] and "-v1" in row["diff"][0]["text"]

    # Taken back by hand: no change, no question.
    _write(skills / "review", "v1")
    assert _asked(realm) == {} and realm_sync_status(realm.id)["unpublished_changes"] is False

    _write(skills / "review", "by a terminal")
    _write(skills / "deploy", "by the person")
    _say(realm, skills / "deploy")
    # A publish that broke off had staged both.
    _git_in(repo, "add", "--", "realms")
    sent = publish_realm_sync(realm.id)
    assert (sent["changed_paths"], sent["held_agent_skills"]) == (["skills/deploy/SKILL.md"], ["review"])
    assert (_sent(repo, realm, "review"), _sent(repo, realm, "deploy")) == ("v1", "by the person")


def test_a_yes_holds_for_what_was_shown(team):
    realm, repo, skills = team
    _write(skills / "review", "shown")
    (skills / "review" / "big.bin").write_bytes(b"\0one")
    seen = {"review": _asked(realm)["review"]["content"]}
    (skills / "review" / "big.bin").write_bytes(b"\0two")
    assert publish_realm_sync(realm.id, agent_skills=seen)["held_agent_skills"] == ["review"]
    assert _sent(repo, realm, "review") == "v1"
    seen = {"review": _asked(realm)["review"]["content"]}
    assert publish_realm_sync(realm.id, agent_skills=seen)["held_agent_skills"] == []
    assert _sent(repo, realm, "review") == "shown" and _asked(realm) == {}


def test_names_with_other_letters_and_spaces_are_shown_and_published(team):
    realm, repo, skills = team
    names = ["begrüßung", "two words"]
    for name in names:
        _write(skills / name, "v1")
        (skills / name / "grüße an alle.md").write_text("hallo\n", encoding="utf-8")
    (skills / "über uns.md").write_text("beside the skills\n", encoding="utf-8")
    rows = _asked(realm)
    assert {name: {part["path"] for part in row["diff"]} for name, row in rows.items()} == {
        name: {"SKILL.md", "grüße an alle.md"} for name in names}
    sent = publish_realm_sync(realm.id, agent_skills={name: row["content"] for name, row in rows.items()})
    assert sent["changed"] is True and set(sent["changed_paths"]) >= {
        "skills/über uns.md", *(f"skills/{name}/{file}" for name in names for file in ("SKILL.md", "grüße an alle.md"))}
    assert _asked(realm) == {} and not sync_git(repo).state().dirty


def test_a_skill_changed_while_it_is_committed_is_not_sent(team, monkeypatch):
    realm, repo, skills = team
    _write(skills / "review", "shown")
    seen = {"review": _asked(realm)["review"]["content"]}
    head, git = sync_git(repo).resolve("HEAD"), type(sync_git(repo))
    commit = git.commit

    def late(self, *args, **kwargs):
        _write(skills / "review", "slipped in")
        commit(self, *args, **kwargs)

    monkeypatch.setattr(git, "commit", late)
    with pytest.raises(RealmSyncError) as refused:
        publish_realm_sync(realm.id, agent_skills=seen)
    assert refused.value.code == "sync_skill_changed" and sync_git(repo).resolve("HEAD") == head
    monkeypatch.setattr(git, "commit", commit)
    assert publish_realm_sync(realm.id)["held_agent_skills"] == ["review"] and _sent(repo, realm, "review") == "v1"


def test_a_mode_switch_makes_no_one_elses_change_the_persons(team):
    realm, repo, skills = team
    manifest = skills / "review" / "SKILL.md"

    def switch():
        with skill_modes._the_persons_line(skills / "review"):
            manifest.write_text(manifest.read_text(encoding="utf-8").replace("name:", "edit: auto\nname:"), encoding="utf-8")

    switch()
    assert _asked(realm) == {}  # the person's own line goes out by itself
    change = {"path": str(manifest), "content": "x"}
    assert skill_modes.agent_skill_write_refusal("write_file", change) is None
    _write(skills / "review", "by an agent")
    skill_modes.note_agent_skill_write("write_file", change)
    assert _asked(realm)["review"]["by_agent"] is True
    switch()
    assert _asked(realm)["review"]["by_agent"] is True
    old = time.time() - 90
    _write(skills / "review", "and then by a terminal")
    os.utime(manifest, (old, old))
    row = _asked(realm)["review"]
    assert row["by_agent"] is False and 60 <= row["still_seconds"] < 200

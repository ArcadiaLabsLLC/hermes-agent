"""A shared skill an agent changed waits for a publish that names it; every other change goes out without it."""

from __future__ import annotations

import pytest

from agent_runtime.realm_kit import mark_agent_change
from agent_runtime.realm_sync import publish_realm_sync, realm_sync_status
from agent_runtime.store import WorkspaceStore
from tests.agent_runtime.test_realm_sync import _git_in, _realm_with_remote


def _write(folder, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {folder.name}\n---\n{text}\n", encoding="utf-8")


@pytest.fixture
def team(isolate_agent_runtime_root, tmp_path):
    """A published realm with two skills: ``(realm, repo, its skills folder)``."""
    realm, repo = _realm_with_remote(tmp_path)
    WorkspaceStore().create(name="WS", realm_id=realm.id)
    skills = repo / "realms" / realm.id / "skills"
    _write(skills / "review", "v1")
    _write(skills / "deploy", "v1")
    publish_realm_sync(realm.id)
    return realm, repo, skills


def _sent(repo, realm, skill):
    return _git_in(repo, "show", f"@{{u}}:realms/{realm.id}/skills/{skill}/SKILL.md").stdout.splitlines()[-1]


def test_a_skill_an_agent_changed_waits_while_another_change_goes_out(team):
    realm, repo, skills = team
    mark_agent_change(skills / "review", chat_session_id="gone")
    _write(skills / "review", "by the agent")
    only = realm_sync_status(realm.id)
    assert (only["unpublished_changes"], only["unpublished_without_agent_skills"]) == (True, False)
    [row] = only["agent_skills"]
    assert row["skill"] == "review" and row["at"] and row["files"] == 1
    assert "+by the agent" in row["diff"][0]["text"] and "-v1" in row["diff"][0]["text"]

    _write(skills / "deploy", "by the person")
    # A publish that broke off had staged both.
    _git_in(repo, "add", "--", "realms")
    assert realm_sync_status(realm.id)["unpublished_without_agent_skills"] is True
    sent = publish_realm_sync(realm.id)
    assert (sent["changed_paths"], sent["held_agent_skills"]) == (["skills/deploy/SKILL.md"], ["review"])
    assert (_sent(repo, realm, "review"), _sent(repo, realm, "deploy")) == ("v1", "by the person")
    assert publish_realm_sync(realm.id)["changed"] is False

    assert publish_realm_sync(realm.id, agent_skills=True)["held_agent_skills"] == []
    assert _sent(repo, realm, "review") == "by the agent"
    after = realm_sync_status(realm.id)
    assert (after["agent_skills"], after["unpublished_changes"]) == ([], False)


def test_a_mark_that_does_not_read_counts_as_an_agents_change(team, isolate_agent_runtime_root):
    realm, repo, skills = team
    mark_agent_change(skills / "review")
    [mark] = isolate_agent_runtime_root.rglob("*.agent-skills/*.json")
    mark.write_text("not a mark", encoding="utf-8")
    _write(skills / "review", "by the agent")
    assert publish_realm_sync(realm.id)["held_agent_skills"] == ["review"]
    # The whole record gone wrong: every changed skill waits.
    mark.unlink()
    mark.parent.rmdir()
    mark.parent.write_text("", encoding="utf-8")
    _write(skills / "deploy", "by whom?")
    assert publish_realm_sync(realm.id)["held_agent_skills"] == ["deploy", "review"]
    assert {row["agent_name"] for row in realm_sync_status(realm.id)["agent_skills"]} == {None}
    assert _sent(repo, realm, "deploy") == "v1"

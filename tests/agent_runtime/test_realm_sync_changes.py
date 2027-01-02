"""``runtime.realm.sync.changes``: the files the next publish would send, and one file's diff, as Eternia asks for them."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent_runtime.agents import AgentStore
from agent_runtime.install_roots import roots, store_root
from agent_runtime.office import OfficeStore
from agent_runtime.realm_families import LevelStore
from agent_runtime.realm_git import git_plumbing
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_sync import publish as realm_publish
from agent_runtime.realm_sync import pull_realm_sync
from agent_runtime.realm_sync.adoption import record_adopted_head
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import AgentPersona
from tests.agent_runtime.realm_reviews import call, reviewed
from tests.agent_runtime.test_realm_sync import publish_shown
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _shared_workspace, _Team


@pytest.fixture
def shared(tmp_path, monkeypatch):
    """Alice's shared realm: a workspace with two desks, a level on one line, the agent ``dev`` and two skills, all
    published. ``(team, realm, workspace, the skills folder of her clone)``. On the phone's git, which starts no process."""
    monkeypatch.setattr(git_plumbing, "sync_git_backend", lambda: git_plumbing.SyncGitBackend.DULWICH)
    team = _Team(tmp_path, monkeypatch)
    team.be("alice")
    _agent("sol")
    realm, workspace = _shared_workspace(team, members=())
    _level(workspace, 1)
    skills = team.clone("alice", "srv_team") / "realms" / roots.safe_path_token(realm.id) / "skills"
    _skill(skills, "review", "v1")
    _skill(skills, "old", "v1")
    OfficeStore().upsert_actor(workspace.id, {"persona_id": "ops", "items": [
        {"item_id": "ops", "persona_id": "ops", "kind": "agent", "position": [6.0, 3.0], "folder": "Agents"}]})
    publish_shown(realm.id)
    return team, realm, workspace, skills


def _agent(label):
    AgentStore().save(AgentPersona(id="dev", display_name="Dev", role="developer", repo_scope_label=label,
                                   include_profile_memory=True))
    memory = Path(os.environ["HERMES_HOME"]) / "memories" / "MEMORY.md"
    memory.parent.mkdir(parents=True, exist_ok=True)
    memory.write_text(f"I remember {label}.\n", encoding="utf-8")


def _level(workspace, x):
    LevelStore().write(roots.safe_path_token(workspace.id), json.dumps({"version": 6, "b": x, "a": "kept"}).encode())


def _skill(skills, name, text):
    (skills / name).mkdir(parents=True, exist_ok=True)
    (skills / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n{text}\n", encoding="utf-8")


def _ask(realm, method="sync.changes", **more):
    return call(method, **reviewed(f"runtime.realm.{method}", {"realm_id": realm.id}), **more)


def _rows(realm):
    return {row["path"]: row for row in _ask(realm)["result"]["changes"]}


def test_each_waiting_file_is_listed_and_diffed_as_the_publish_would_send_it(shared, monkeypatch):
    _team, realm, workspace, skills = shared
    monkeypatch.setattr(git_plumbing, "sync_git_backend", lambda: git_plumbing.SyncGitBackend.BINARY)
    assert _rows(realm) == {}
    _agent("luna")
    _level(workspace, 2)
    _skill(skills, "review", "v2")
    _skill(skills, "new", "v1")
    (skills / "old" / "SKILL.md").unlink()
    OfficeStore().remove_actor(workspace.id, "ops")

    status, answer = _ask(realm, "sync.status")["result"], _ask(realm)["result"]  # the order a screen asks in
    assert answer["revision"] == status["sync_revision"] and answer["realm_id"] == realm.id
    paths = [row["path"] for row in answer["changes"]]
    rows = {row["path"]: row for row in answer["changes"]}
    level, desk = f"store/levels/{workspace.id}.json", f"store/office/{workspace.id}/actors/ops.json"
    assert paths == sorted(paths)
    assert {path: (rows[path]["family"], rows[path]["change"], rows[path]["added"], rows[path]["deleted"], rows[path]["name"])
            for path in (level, "skills/new/SKILL.md", "skills/old/SKILL.md", "skills/review/SKILL.md")} == {
        level: ("level", "changed", 1, 1, "Roadmap"),
        "skills/new/SKILL.md": ("skill", "added", 4, 0, "new"),
        "skills/old/SKILL.md": ("skill", "removed", 0, 4, "old"),
        "skills/review/SKILL.md": ("skill", "changed", 1, 1, "review"),
    }
    assert (rows[desk]["family"], rows[desk]["change"]) == ("office_actor", "removed")
    # MUTATION: leave ``item_keys`` out of a file that holds many agents and the agent's settings are not found here.
    waits = {f"{item['family']}:{item['container']}:{item['item_key']}" for item in status["store_drift"]["items"]}
    assert waits and waits == {key for row in rows.values() for key in row["item_keys"]}
    settings = rows["store/personas.yaml"]
    assert (settings["family"], settings["item_key"], settings["name"]) == ("persona_definition", "persona_definition::dev", "Dev")
    # MUTATION: answer no name for a profile's file and the agent's memory has none here.
    [memory] = [row for path, row in rows.items() if path.endswith("/MEMORY.md")]
    assert (memory["family"], memory["change"], memory["name"]) == ("profile_file", "changed", "Dev")

    assert settings["item_names"] == ["Dev"]
    diff = _ask(realm, path=level)["result"]
    # The list carries each diff, the same one the path is answered with.
    assert rows[level]["diff"] == {key: diff[key] for key in ("body", "text", "truncated")}
    assert (diff["body"], diff["change"], diff["truncated"]) == ("text", "changed", False)
    assert '-  "b": 1,' in diff["text"] and '+  "b": 2,' in diff["text"] and '   "a": "kept",' in diff["text"]
    assert "+v2" in _ask(realm, path="skills/review/SKILL.md")["result"]["text"]

    assert set(publish_shown(realm.id)["changed_paths"]) == set(paths)
    assert _rows(realm) == {}


def test_a_member_who_changed_nothing_has_nothing_waiting(shared):
    team, realm, workspace, _skills = shared
    team.join("bob", realm)
    pull_realm_sync(realm.id)
    assert _rows(realm) == {}
    WorkspaceStore().rename(workspace.id, "Bob's name")
    record = f"store/workspaces/{workspace.id}.json"
    assert {path: row["name"] for path, row in _rows(realm).items()} == {record: "Bob's name"}


def test_a_card_an_older_build_shared_is_told_by_its_title(shared):
    team, realm, _workspace, _skills = shared
    clone = team.clone("alice", "srv_team")
    card = clone / "realms" / roots.safe_path_token(realm.id) / "store/boards/b/cards/c.json"
    card.parent.mkdir(parents=True)
    card.write_text('{"title": "Paint the fence"}', encoding="utf-8")
    git = git_plumbing.sync_git(clone)
    git.add(["realms"])
    git.commit("an older build")
    git.push(None, set_upstream=False)
    record_adopted_head(clone)
    [row] = _rows(realm).values()
    assert (row["family"], row["change"], row["name"], row["kept_here"]) == ("artifact", "removed", "Paint the fence", False)
    own = store_root() / "boards/b/cards/c.json"
    own.parent.mkdir(parents=True)
    own.write_text('{"title": "Paint the fence"}', encoding="utf-8")
    [row] = _rows(realm).values()
    assert row["kept_here"] is True


def test_only_a_listed_file_is_shown_and_never_one_with_a_key(shared):
    _team, realm, _workspace, skills = shared
    key = "sk-ant-api03-" + "Ab1" * 30
    _skill(skills, "review", f"api_key: {key}")
    p = reviewed("runtime.realm.sync.changes", {"realm_id": realm.id})
    for path in ("skills/old/SKILL.md", "../../.git/config", 7):
        assert call("sync.changes", **p, path=path)["error"]["data"]["reason"] == "invalid_request", path
    answer = call("sync.changes", **p, path="skills/review/SKILL.md")["result"]
    assert (answer["body"], answer["text"]) == ("withheld", "")
    assert _rows(realm)["skills/review/SKILL.md"]["diff"] == {"body": "withheld", "text": "", "truncated": False}


def test_what_a_failed_push_left_behind_still_waits(shared, monkeypatch):
    _team, realm, workspace, _skills = shared

    def offline(*_args, **_kwargs):
        raise RealmSyncError("sync_remote_unreachable", "offline")

    _level(workspace, 2)
    monkeypatch.setattr(realm_publish, "_push_upstream", offline)
    with pytest.raises(RealmSyncError):
        publish_shown(realm.id)
    [row] = _rows(realm).values()
    assert (row["family"], row["change"], row["added"], row["deleted"]) == ("level", "changed", 1, 1)

"""A skill both members changed: the team's version stands, one's own goes whole to the skills archive and is named."""

from __future__ import annotations

import pytest

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_git import realm_skills_dir
from agent_runtime.realm_sync import own_skills, pull_realm_sync, realm_sync_status
from agent_runtime.realm_sync import publish as realm_publish
from agent_runtime.store import RealmStore
from tests.agent_runtime.test_realm_sync_first_publish_by_two import (
    REALM,
    _publish,
    _refusal,
    two,
)

LINES = ["one", "two", "three", "four", "five", "six", "seven"]


def _folder(name: str):
    return realm_skills_dir(RealmStore().get(REALM)) / name


def _write(name: str, *lines: str) -> None:
    _folder(name).mkdir(parents=True, exist_ok=True)
    (_folder(name) / "SKILL.md").write_text("\n".join([f"---\nname: {name}\ndescription: d\n---", *lines, ""]), encoding="utf-8")


def _lines(folder) -> list[str]:
    return (folder / "SKILL.md").read_text(encoding="utf-8").splitlines()[4:]


def _kept(answer: dict) -> list[tuple[str, list[str]]]:
    return [(row["skill"], _lines(get_shared_skills_dir() / row["archived_to"])) for row in answer["kept_skills"]]


def _delete(name: str) -> None:
    for file in _folder(name).iterdir():
        file.unlink()
    _folder(name).rmdir()


@pytest.fixture
def shared(two):
    """Alice and Bob, both in step, with three skills of the realm; one skill of Bob's is in the archive since the first pull."""
    two.be("alice")
    for name in ("edited", "dropped", "joined"):
        _write(name, *LINES)
        (_folder(name) / "more.md").write_text("more\n", encoding="utf-8")
    _publish()
    two.be("bob")
    pull_realm_sync(REALM)
    return two


def test_a_skill_both_changed_never_blocks_a_pull(shared, monkeypatch):
    shared.be("alice")
    _write("new", "alice")
    _write("edited", *LINES, "alice")
    _delete("dropped")
    _publish()
    shared.be("bob")
    for name in ("new", "edited", "dropped"):
        _write(name, "bob")
        (_folder(name) / ".notes").write_text("ignored, and mine", encoding="utf-8")
    for name in ("new", "edited"):  # a file that does not read goes along as it is, and blocks nothing
        (_folder(name) / "locked.md").write_text("mine", encoding="utf-8")
        (_folder(name) / "locked.md").chmod(0)
    swap = own_skills.swap_skill_folder

    def agent_still_writes(skills, skill, *args, **kwargs):
        if skill == "dropped":
            _write(skill, "bob", "and his agent")
        swap(skills, skill, *args, **kwargs)

    monkeypatch.setattr(own_skills, "swap_skill_folder", agent_still_writes)
    pulled = pull_realm_sync(REALM)
    assert (_lines(_folder("new")), _lines(_folder("edited"))) == (["alice"], [*LINES, "alice"])
    assert (_folder("edited") / "more.md").is_file() and not _folder("dropped").exists()
    assert {"skills/edited", "skills/dropped", "skills/new"} == set(pulled["dropped_local_changes"])
    assert dict(_kept(pulled)[1:]) == {"new": ["bob"], "edited": ["bob"], "dropped": ["bob", "and his agent"]}
    kept = {row["skill"]: get_shared_skills_dir() / row["archived_to"] for row in pulled["kept_skills"][1:]}
    assert all((folder / ".notes").is_file() for folder in kept.values())
    assert (kept["new"] / "locked.md").is_file() and (kept["edited"] / "locked.md").is_file()

    # The next pull, one nobody watched, keeps the next version beside the first, and a status read still tells both.
    shared.be("alice")
    _write("edited", "alice again")
    _publish()
    shared.be("bob")
    _write("edited", "bob again")
    pull_realm_sync(REALM)
    assert _lines(_folder("edited")) == ["alice again"]
    assert [words for skill, words in _kept(realm_sync_status(REALM)) if skill == "edited"] == [["bob"], ["bob again"]]


def test_what_a_refused_publish_had_committed_is_archived_only_where_its_words_give_way(shared, monkeypatch):
    shared.be("alice")
    _write("new", "alice")
    _write("edited", "alice", *LINES[1:])
    _write("joined", "alice", *LINES[1:])
    _publish()
    shared.be("bob")
    _write("new", "bob")
    _write("edited", "bob", *LINES[1:])
    _write("joined", *LINES[:-1], "bob")
    with monkeypatch.context() as window:
        window.setattr(realm_publish, "_refresh_remote_tracking", lambda repo, credential=None: None)
        assert _refusal(_publish) == "sync_push_rejected"
    pulled = pull_realm_sync(REALM)
    assert [_lines(_folder(name))[0] for name in ("new", "edited", "joined")] == ["alice"] * 3
    assert _lines(_folder("joined"))[-1] == "bob"
    assert dict(_kept(pulled)[1:]) == {"new": ["bob"], "edited": ["bob", *LINES[1:]]}


def test_a_version_that_gave_way_is_put_back(shared):
    """KILLING MUTATIONS: write without comparing -> what nobody was shown is replaced; keep the row -> it is told
    again; take any path -> a folder no row names lands in the realm; note nothing -> an agent's change is asked about."""
    from tests.agent_runtime.realm_reviews import call, reviewed

    shared.be("alice")
    _write("edited", "alice")
    _delete("dropped")
    _publish()
    shared.be("bob")
    _write("edited", "bob")
    _write("dropped", "bob too")
    rows = {row["skill"]: row["archived_to"] for row in pull_realm_sync(REALM)["kept_skills"]}

    def ready(archived_to):
        return reviewed("runtime.realm.skills.put_back", {"realm_id": REALM, "archived_to": archived_to})

    stale = ready(rows["edited"])
    _write("edited", "alice", "since")
    assert call("skills.put_back", **stale)["error"]["data"]["reason"] == "row_changed"
    assert call("skills.put_back", **ready("../skills"))["error"]["data"]["reason"] == "skill_not_found"

    replaced = call("skills.put_back", **ready(rows["edited"]))["result"]["archived_to"]
    assert call("skills.put_back", **ready(rows["dropped"]))["result"]["archived_to"] is None
    assert (_lines(_folder("edited")), _lines(_folder("dropped"))) == (["bob"], ["bob too"])
    assert _lines(get_shared_skills_dir() / replaced) == ["alice", "since"]
    status = realm_sync_status(REALM)
    assert status["unpublished_changes"] is True
    assert not {"edited", "dropped"} & {row["skill"] for row in status["agent_skills"]}
    assert not {rows["edited"], rows["dropped"]} & {row["archived_to"] for row in status["kept_skills"]}

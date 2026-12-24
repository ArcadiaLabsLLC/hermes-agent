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
    archive_copy = own_skills._archive_copy

    def agent_still_writes(realm, mine, place):
        archive_copy(realm, mine, place)
        _write(place, "bob", "and his agent")

    with monkeypatch.context() as writing:
        writing.setattr(own_skills, "_archive_copy", agent_still_writes)
        assert _refusal(lambda: pull_realm_sync(REALM)) == "sync_skill_changed"
    assert "and his agent" in _lines(_folder("dropped"))

    pulled = pull_realm_sync(REALM)
    assert (_lines(_folder("new")), _lines(_folder("edited"))) == (["alice"], [*LINES, "alice"])
    assert (_folder("edited") / "more.md").is_file() and not _folder("dropped").exists()
    assert {"skills/edited", "skills/dropped", "skills/new"} >= set(pulled["dropped_local_changes"]) >= {"skills/edited", "skills/dropped"}
    last = dict(_kept(pulled)[1:])
    assert last == {"new": ["bob"], "edited": ["bob"], "dropped": ["bob", "and his agent"]}
    assert all((get_shared_skills_dir() / row["archived_to"] / ".notes").is_file() for row in pulled["kept_skills"][1:])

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

"""A skill pointer resolves in the folder it names, through the skills door: a local and a realm skill with
one name both resolve, each to its own copy, a realm this machine does not know resolves to nothing, and a realm
package the admission scan refuses does not resolve."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_sync import realm_skills_dir
from agent_runtime.skills import resolve_skill_pointer
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import parse_skill_pointer

pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")


def _skill(folder: Path, name: str, body: str) -> Path:
    manifest = folder / name / "SKILL.md"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(f"---\nname: {name}\ndescription: {body}\n---\n{body}\n", encoding="utf-8")
    return manifest


def test_a_local_and_a_realm_skill_with_one_name_each_resolve_by_pointer():
    # Mutation: skill_pointer_folder answering the shared folder for a realm pointer -> the realm pointer
    # resolves to the local copy and this goes red.
    realm = RealmStore().create(name="Team")
    local = _skill(get_shared_skills_dir(), "review", "mine")
    shared = _skill(realm_skills_dir(realm), "review", "the realm's")

    mine = resolve_skill_pointer(parse_skill_pointer("local/review"))
    theirs = resolve_skill_pointer(parse_skill_pointer(f"realm/{realm.id}/review"))

    assert mine.status == theirs.status == "resolved"
    assert mine.candidate.skill_md.resolve() == local.resolve()
    assert theirs.candidate.skill_md.resolve() == shared.resolve()


def test_a_pointer_into_an_unknown_realm_resolves_to_nothing():
    _skill(get_shared_skills_dir(), "review", "mine")
    assert resolve_skill_pointer(parse_skill_pointer("realm/no-such-realm/review")).status == "missing"


def test_a_realm_pointer_to_a_package_holding_a_secret_does_not_resolve():
    # Mutation: drop the admission gate in resolve_skill_pointer -> the realm package resolves and this goes red.
    realm = RealmStore().create(name="Team")
    leak = _skill(realm_skills_dir(realm), "review", "the realm's").parent / "references" / "notes.md"
    leak.parent.mkdir()
    leak.write_text('api_key = "sk-test-secret-value-123456"\n', encoding="utf-8")
    _skill(get_shared_skills_dir(), "review", "mine")
    pointer = parse_skill_pointer(f"realm/{realm.id}/review")

    assert resolve_skill_pointer(pointer).status == "refused"
    assert resolve_skill_pointer(parse_skill_pointer("local/review")).status == "resolved"
    leak.write_text("no secret here\n", encoding="utf-8")  # a new content hash is scanned again
    assert resolve_skill_pointer(pointer).status == "resolved"


def test_a_flat_realm_skill_file_does_not_resolve():
    # Mutation: resolve_skill_pointer answers the flat file's resolution unrefused -> the bare review.md in the realm
    # folder, holding a secret the package scan never read, resolves (red 2026-12-11: 'resolved' == 'refused').
    realm = RealmStore().create(name="Team")
    flat = realm_skills_dir(realm) / "review.md"
    flat.parent.mkdir(parents=True)
    flat.write_text('---\nname: review\ndescription: flat\n---\napi_key = "sk-test-secret-value-123456"\n',
                    encoding="utf-8")
    flat_local = get_shared_skills_dir() / "triage.md"
    flat_local.parent.mkdir(parents=True, exist_ok=True)
    flat_local.write_text("---\nname: triage\ndescription: flat\n---\nmine\n", encoding="utf-8")

    assert resolve_skill_pointer(parse_skill_pointer(f"realm/{realm.id}/review")).status == "refused"
    assert resolve_skill_pointer(parse_skill_pointer("local/triage")).status == "resolved"

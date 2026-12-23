"""An agent's skills are pointers, and a turn resolves a pointed name in the folder its pointer names: a realm
skill loads from the realm's folder, a local and a realm skill with one name each resolve for the agent that
points at it, a bare name on a list no longer loads, and a write refuses a bare name (row
``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``, owner ruling 2026-12-11)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from tests.serve_authority import minted

from agent_runtime.agents import AgentStore
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_git import realm_skills_dir
from agent_runtime.skills import resolve_skill, skill_pointer_scope, skill_pointers, skill_search_roots
from agent_runtime.store import RealmStore
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")


def _skill(folder: Path, name: str, body: str, *, required: bool = False) -> Path:
    manifest = folder / name / "SKILL.md"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    policy = "metadata:\n  hermes:\n    load_policy: required_preload\n" if required else ""
    manifest.write_text(f"---\nname: {name}\ndescription: {body}\n{policy}---\n{body}\n", encoding="utf-8")
    return manifest


def test_a_realm_pointed_skill_loads_from_the_realm_folder_in_a_turn(persona_turns):  # noqa: F811
    # Mutation: operator_turn_scopes binds skill_pointer_scope(()) -> the turn's skill_view finds no skill named
    # "review" in the search roots and this goes red.
    authority, model, persona = persona_turns
    realm = RealmStore().create(name="Team")
    _skill(realm_skills_dir(realm), "review", "the realm's own text")
    AgentStore().save(replace(persona, skills=[f"realm/{realm.id}/review"]))
    model.script = [{"tool": "skill_view", "args": {"name": "review"}}, {"text": "ok"}]

    authority.turn("load review")

    assert "the realm's own text" in model.tool_results()[0]


def test_a_local_and_a_realm_skill_with_one_name_each_resolve_for_the_agent_pointing_at_it():
    # Mutation: resolution._pointed returns None (the scope is not consulted) -> both agents resolve
    # "review" by root search, the realm agent gets the local copy and this goes red.
    realm = RealmStore().create(name="Team")
    local = _skill(get_shared_skills_dir(), "review", "mine")
    shared = _skill(realm_skills_dir(realm), "review", "the realm's")

    with skill_pointer_scope(skill_pointers(["local/review"])):
        mine = resolve_skill("review", roots=skill_search_roots())
    with skill_pointer_scope(skill_pointers([f"realm/{realm.id}/review"])):
        theirs = resolve_skill("review", roots=skill_search_roots())
    with skill_pointer_scope(skill_pointers(["local/review", f"realm/{realm.id}/review"])):
        both = resolve_skill("review", roots=skill_search_roots())

    assert mine.candidate.skill_md.resolve() == local.resolve()
    assert theirs.candidate.skill_md.resolve() == shared.resolve()
    assert both.status == "collision"


def test_a_bare_name_on_a_persona_list_no_longer_loads():
    # Mutation: skill_pointers reads a bare entry as local/<entry> -> the bare name preloads and this goes red.
    from agent_runtime.skills import required_preload_skill_ids

    _skill(get_shared_skills_dir(), "review", "mine", required=True)

    assert required_preload_skill_ids(["local/review"], surface="mission_chat") == ["review"]
    assert required_preload_skill_ids(["review"], surface="mission_chat") == []


def test_set_skills_refuses_a_bare_name():
    # Mutation: safe_skill_overrides keeps a bare name as it is -> the write lands and this goes red.
    from agent_runtime.agent_edits import apply_agent_edit
    from agent_runtime.install_roots import ensure_install_identity
    from agent_runtime.install_roots import roots
    from agent_runtime.vocabulary import AgentPersona

    assert ensure_install_identity(roots.store_root()).install_id

    AgentStore().save(AgentPersona(
        id="qa", display_name="QA", role="qa", skills=["local/review"],
    ))

    refused = apply_agent_edit("runtime.persona.set_skills", {"persona_id": "qa", "skills": ["review"]},
                               authority=minted("runtime.persona.set_skills"))
    applied = apply_agent_edit("runtime.persona.set_skills", {"persona_id": "qa", "skills": ["local/triage"]},
                               authority=minted("runtime.persona.set_skills"))

    assert (refused["ok"], refused["error_code"]) == (False, "invalid_value")
    assert "local/<skill>" in refused["error"]
    assert applied["skills"] == [{"pointer": "local/triage", "skill": "triage", "source": "local"}]
    assert AgentStore().get("qa").skills == ["local/triage"]


def test_a_realm_pull_changes_what_a_pointing_agent_loads(tmp_path):
    """Close-out door test: a teammate edits realm/<realm>/review and publishes; after this machine pulls, an agent
    pointing at it loads the new SKILL.md. KILLING MUTATION (run 2026-12-11): skip ``_pull_remote_into_repo`` in
    ``pull_realm_sync`` -> the realm folder keeps v1 and the turn loads it, red."""
    import subprocess

    from agent_runtime.realm_sync import pull_realm_sync
    from agent_runtime.store import WorkspaceStore
    from tests.agent_runtime.test_realm_sync import publish_shown

    def git(repo: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)

    bare, clone, teammate = tmp_path / "origin.git", tmp_path / "mine", tmp_path / "teammate"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True, text=True)
    subprocess.run(["git", "init", str(clone)], check=True, capture_output=True, text=True)
    git(clone, "config", "user.email", "me@localhost")
    git(clone, "config", "user.name", "Me")
    git(clone, "commit", "--allow-empty", "-m", "init")
    git(clone, "remote", "add", "origin", str(bare))
    git(clone, "push", "-u", "origin", "HEAD")
    realm = RealmStore().create(name="Team")
    realm.sync_manifest_ref = str(clone)
    realm = RealmStore().save(realm)
    WorkspaceStore().create(name="WS", realm_id=realm.id)
    _skill(realm_skills_dir(realm), "review", "v1")
    publish_shown(realm.id)

    subprocess.run(["git", "clone", str(bare), str(teammate)], check=True, capture_output=True, text=True)
    git(teammate, "config", "user.email", "teammate@localhost")
    git(teammate, "config", "user.name", "Teammate")
    _skill(teammate / "realms" / realm.id / "skills", "review", "v2")
    git(teammate, "commit", "-am", "review v2")
    git(teammate, "push", "origin", "HEAD")

    pull_realm_sync(realm.id)

    with skill_pointer_scope(skill_pointers([f"realm/{realm.id}/review"])):
        loaded = resolve_skill("review", roots=skill_search_roots())
    assert loaded.status == "resolved"
    assert loaded.candidate.skill_md.read_text(encoding="utf-8").endswith("v2\n")

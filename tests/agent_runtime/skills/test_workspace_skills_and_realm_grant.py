"""A workspace has its own skills, adding one adds it to the workspace's realm, the realm's skills are granted
to its agents, and dropping a realm's skill on an agent gives it that skill
(RT-FU-A-WORKSPACE-HAS-ITS-OWN-SKILLS-AND-A-REALM-GRANTS-ITS-SKILLS-TO-ITS-AGENTS).

Tested at the consumer's door, the serve's methods, and at the turn's read; witnesses are the stores and the
installed skills root, never the reply alone. Killing mutations are named per test.
"""

from __future__ import annotations

import pytest

from agent_runtime import serve_rpc
from agent_runtime.chat_tools.chat_lane_skill_index import chat_lane_index_skills
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.skills import realm_inbox_dir
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.skills import agent_skill_grant
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.agents import AgentStore
from tests.agent_runtime.persona_instance_mint import mint_free_floating


@pytest.fixture(autouse=True)
def _own_shared_skills(monkeypatch):
    monkeypatch.delenv("HERMES_SHARED_SKILLS", raising=False)


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": method, "params": params})


def _realm_workspace():
    realm = RealmStore().create(name="Studio")
    workspace = WorkspaceStore().create(name="Roadmap", realm_id=realm.id)
    return realm, workspace


def _agent_in(workspace, *, skills=("writing",)):
    persona = AgentStore().save(AgentPersona(id="neko", display_name="Neko", role="lead", model=None,
                                             provider=None, api_mode=None, skills=list(skills)))
    store = PersonaInstanceStore()
    instance = mint_free_floating(persona, store=store)
    instance.workspace_id = workspace.id
    store._write(instance)
    return instance


def test_adding_a_workspace_skill_puts_it_in_the_workspaces_realm():
    """KILLING MUTATION (run 2026-12-11): drop the ``RealmStore().add_skill`` call in ``add_workspace_skill``
    -> the realm's ``selection`` stays empty, red."""
    realm, workspace = _realm_workspace()
    reply = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="research")
    assert reply["result"] == {"workspace_id": workspace.id, "realm_id": realm.id, "skills": ["research"],
                               "added": True, "realm_added": True}
    assert _rpc("runtime.workspace.skills.list", workspace_id=workspace.id)["result"]["skills"] == ["research"]
    assert _rpc("runtime.realm.skills.show", realm_id=realm.id)["result"]["selection"] == ["research"]
    assert RealmStore().get(realm.id).skill_publish_mode == "all"
    removed = _rpc("runtime.workspace.skills.remove", workspace_id=workspace.id, skill="research")["result"]
    assert (removed["skills"], removed["removed"]) == ([], True)
    assert RealmStore().get(realm.id).skill_selection == ["research"]


def test_a_bad_skill_or_an_unknown_workspace_changes_nothing():
    realm, workspace = _realm_workspace()
    bad = _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="../escape")
    assert bad["error"]["data"]["reason"] == "invalid_request"
    gone = _rpc("runtime.workspace.skills.add", workspace_id="ws_nobody", skill="research")
    assert gone["error"]["data"]["reason"] == "workspace_not_found"
    assert RealmStore().get(realm.id).skill_selection == []


def test_an_agent_in_the_realm_is_granted_the_realms_skills_at_turn_time():
    """KILLING MUTATION (run 2026-12-11): ``agent_realm_id`` answering only ``instance.realm_id`` (not the
    workspace's realm) -> the grant is empty and the turn's index drops ``research``, red."""
    _realm, workspace = _realm_workspace()
    instance = _agent_in(workspace)
    _rpc("runtime.workspace.skills.add", workspace_id=workspace.id, skill="research")
    assert agent_skill_grant(instance.id) == ("research",)
    persona = AgentStore().get("neko")
    assert chat_lane_index_skills(persona, (), agent_skill_grant(instance.id)) == ("research", "writing")
    assert AgentStore().get("neko").skills == ["writing"]


def test_dropping_a_realm_skill_on_an_agent_fetches_it_and_gives_it_to_the_agent():
    """KILLING MUTATIONS (run 2026-12-11): skip ``_fetch`` -> the skill is not installed, red; skip the
    ``update_profile`` write -> the agent's skills lack it, red."""
    realm, workspace = _realm_workspace()
    instance = _agent_in(workspace)
    package = realm_inbox_dir(realm.id) / "research"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text("---\nname: research\n---\n# Research\n", encoding="utf-8")
    reply = _rpc("runtime.persona.instance.skills.give_from_realm", persona_instance_id=instance.id,
                 realm_id=realm.id, skill="research")
    assert reply["result"] == {"persona_instance_id": instance.id, "realm_id": realm.id, "skill": "research",
                               "fetched": True, "given": True, "skills": ["writing", "research"]}
    assert (get_shared_skills_dir() / "research" / "SKILL.md").is_file()
    assert PersonaInstanceStore().get(instance.id).skill_overrides == ["writing", "research"]
    other = RealmStore().create(name="Elsewhere")
    refused = _rpc("runtime.persona.instance.skills.give_from_realm", persona_instance_id=instance.id,
                   realm_id=other.id, skill="research")
    assert refused["error"]["data"]["reason"] == "agent_not_in_realm"

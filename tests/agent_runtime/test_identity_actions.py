"""Agent Identity action offers agree with the RPC that finally applies each change."""
from __future__ import annotations
from agent_runtime.chats import add_instance

from dataclasses import replace

import pytest

from tests.serve_authority import minted

from agent_runtime.agents import AgentStore, PersonaInstanceStore, agent_action_facts, authorize_action_ids
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.serve import serve_rpc
from agent_runtime.store import RealmStore, realm_path
from agent_runtime.vocabulary import STDIO_OWNER
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, qa_persona


@pytest.fixture
def installed(qa_persona):
    ensure_install_identity(roots.store_root())
    return qa_persona


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 7, "method": "runtime." + method, "params": params})


def _read(method, **params):
    reply = _rpc(method, **params)
    assert "result" in reply, reply
    return reply["result"]


def _persona_row():
    return next(row for row in _read("persona.list")["agents"] if row["persona_id"] == "qa")


def _placed(**params):
    _seed_workspace()
    return add_instance(PersonaInstanceStore(), persona_id="qa", placement_id="qa_agent_7",
                                               workspace_id=WORKSPACE, **params)


def _share(persona_id, name, *, archived=False):
    store = RealmStore()
    realm = store.create(name=name)
    realm.agent_publish_mode = "selected"
    realm.agent_selection = [persona_id]
    realm.archived = archived
    store.save(realm)
    return realm.id


def test_persona_delete_offer_and_write_have_the_same_refusal(installed):
    row = _persona_row()
    assert set(row["actions"]) == {"edit", "delete", "copy", "open_console", "place"}
    assert row["actions"]["open_console"]["requires"] == "select_instance"
    assert row["actions"]["place"]["requires"] == "select_workspace"
    assert row["actions"]["edit"]["target"]["persona_instance_id"] is None
    assert row["actions"]["edit"]["allowed"]
    assert row["actions"]["delete"]["reason"] == "not_a_copy"
    refused = _rpc("agent.delete", persona_id="qa")["error"]
    assert refused["data"]["reason"] == row["actions"]["delete"]["reason"]
    assert _read("persona.get", persona_id="qa")["persona"]["actions"] == row["actions"]


def test_scoped_open_enforces_the_offer_and_redacts_hidden_counts(installed):
    owner, foreign = "a" * 64, "b" * 64
    seat = _placed(client_scope=owner)
    local = _read("persona.instance.list", workspace_id=WORKSPACE, client_scope=owner)
    assert local["persona_instances"][0]["actions"]["open_console"]["allowed"]
    request = _read("persona.instance.list", workspace_id=WORKSPACE, client_scope=foreign)
    offer = request["persona_instances"][0]["actions"]["open_console"]
    assert offer["allowed"] is False and offer["reason"] == "scope_denied"
    assert request["hidden"]["complete"] is False
    detail = _read("persona.instance.detail", instance_id=seat.id, client_scope=foreign)
    assert detail["actions"]["open_console"] == offer
    assert detail["persona_instance"]["actions"]["open_console"] == offer
    assert seat.default_chat_session_id not in str(detail)
    directory = _read("agent.directory", client_scope=foreign)
    assert directory["agents"][0]["actions"]["open_console"] == offer
    refused = _rpc("persona.instance.open_chat", persona_id="qa", persona_instance_id=seat.id,
                   session_id=seat.default_chat_session_id, client_scope=foreign)["error"]
    assert refused["code"] == 4090 and refused["data"]["reason"] == offer["reason"]
    opened = _read("persona.instance.open_chat", persona_id="qa", persona_instance_id=seat.id,
                   session_id=seat.default_chat_session_id, client_scope=owner)
    assert opened["session_id"] == seat.default_chat_session_id


def test_profile_impact_joins_other_owners_without_widening_a_seat(installed):
    person = AgentStore().save(replace(installed, hermes_profile="default"))
    AgentStore().save(replace(person, id="second", display_name="Second"))
    first = _share("qa", "First")
    second = _share("second", "Second", archived=True)
    # MUTATION: use own instead of all_refs in the profile branch. The archived
    # but still selected owner vanishes from the review.
    profile = agent_action_facts(person, authority=minted("runtime.agent.edit.preview", caller=STDIO_OWNER), kind="profile")["impact"]
    assert profile["known"] is True
    assert profile["affected_realm_ids"] == sorted([first, second])
    assert profile["affects_other_personas"] and profile["affects_other_realms"]
    row = _persona_row()
    assert row["impact"]["shared_across_realms"] is True
    assert row["impact"]["affects_other_realms"] is False
    assert row["impact"]["affected_realm_ids"] == [first]
    assert row["impact"]["affects_other_personas"] is False
    scoped = _read("persona.get", persona_id="qa", client_scope="a" * 64)["persona"]["impact"]
    assert scoped["affected_realm_ids"] is None and scoped["shared_across_realms"]
    seat = _placed()
    impact = agent_action_facts(person, seat, authority=minted("runtime.agent.edit.preview", caller=STDIO_OWNER))["impact"]
    assert impact["affects_other_realms"] is False
    assert second not in impact["affected_realm_ids"]


def test_unreadable_realm_cannot_silently_clear_a_warning(installed):
    realm = RealmStore().create(name="Required")
    realm_path(realm.id).write_text("{", encoding="utf-8")
    row = _persona_row()
    assert row["impact"]["known"] is False
    assert row["impact"]["shared_across_realms"] is None
    assert row["actions"]["edit"]["reason"] == "impact_unknown"


def test_hidden_counts_cover_scoped_omissions_and_unscoped_recent_limit(installed):
    _placed()
    store = PersonaInstanceStore()
    for suffix in range(5):
        add_instance(store, persona_id="qa", placement_id=f"qa_agent_{suffix}", workspace_id=WORKSPACE)
    result = _read("persona.instance.list")
    assert len(result["persona_instances"]) == 5
    assert result["hidden"]["by_reason"] == {"recent_limit": 1}
    assert result["hidden"]["complete"] is True
    _seed_workspace("elsewhere")
    assert _read("persona.instance.list", workspace_id="elsewhere")["hidden"]["elsewhere"] == 6
    assert _read("persona.instance.list", workspace_id=WORKSPACE)["hidden"]["elsewhere"] == 0


def test_a_profile_token_with_two_owners_never_copies_an_unrelated_default(installed):
    person = AgentStore().save(replace(installed, hermes_profile="default"))
    AgentStore().save(replace(person, id="another_qa", display_name="Another QA"))
    before = {p.id for p in AgentStore().list_all()}
    refused = _rpc("agent.create", persona_id="profile_default", display_name="Wrong source",
                   idempotency_key="ambiguous-profile")["error"]
    assert refused["data"]["reason"] == "persona_not_found"
    assert {p.id for p in AgentStore().list_all()} == before


@pytest.mark.parametrize("action", ["place", "copy", "open"])
def test_an_addressed_action_on_a_profile_id_no_stored_persona_holds_is_refused(installed, action):
    """Every addressed action asks for a stored persona by its own id; ``profile_<token>`` names
    none, even when one stored persona owns that profile."""
    AgentStore().save(replace(installed, hermes_profile="solo"))
    assert authorize_action_ids(action, "profile_solo", authority=minted("runtime.agent.place", caller=STDIO_OWNER)) == "persona_not_found"


def test_a_missing_authority_offers_no_agent_action(installed):
    """Option A: offers ask the serve's authority for each action's own method; without one nothing is offered.
    Mutation: skip ``_principal_refusal``'s authority check."""
    from agent_runtime.agents import AgentStore

    person = AgentStore().get("qa")
    actions = agent_action_facts(person, authority=None)["actions"]
    assert {key: row["reason"] for key, row in actions.items()} == dict.fromkeys(actions, "scope_denied")
    owned = agent_action_facts(person, authority=minted("runtime.agent.edit.preview", caller=STDIO_OWNER))["actions"]
    assert any(row["allowed"] for row in owned.values())

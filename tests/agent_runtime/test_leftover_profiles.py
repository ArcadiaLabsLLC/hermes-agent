"""A profile folder becomes an agent only when a person asks, and its agent records leave with it."""
from agent_runtime.agents import AgentStore
from hermes_cli import profiles
from tests.agent_runtime.persona_samples import save_discovered_profile_persona


def _listed():
    from agent_runtime.serve_methods import serve_rpc

    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.persona.list", "params": {}})
    assert "error" not in reply, reply
    return {row["persona_id"] for row in reply["result"]["agents"]}


def test_a_leftover_profile_is_not_listed_as_an_agent():
    profiles.create_profile("leftover", no_alias=True, no_skills=True)

    assert "profile_leftover" not in _listed()
    assert "profile_leftover" not in {persona.id for persona in AgentStore().list_all()}


def test_deleting_a_profile_takes_its_agent_out_of_the_list():
    save_discovered_profile_persona("leftover", make_profile=True)
    assert "profile_leftover" in _listed()

    profiles.delete_profile("leftover", yes=True)

    assert "profile_leftover" not in _listed()
    assert "profile_leftover" not in {persona.id for persona in AgentStore().list_all()}

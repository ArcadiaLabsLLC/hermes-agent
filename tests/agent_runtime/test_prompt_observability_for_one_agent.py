"""One agent's prompt details, built when its panel opens (``runtime.prompt_observability.agent``).

Which chat it shows and to whom: ``test_artifact_authority``.
"""

from __future__ import annotations

from agent_runtime.serve_methods import RpcContext
from agent_runtime.rpc_methods import console_operations as rpc
from agent_runtime.serve_methods import method_tier
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)


def _rows_by_instance(section) -> set[str]:
    return {row.get("persona_instance_id") for row in section["chat_contexts"]}


def test_the_read_verb_builds_a_placed_agent_and_misses_honestly(placed_agent):
    identifier = placed_agent["persona_instance_id"]

    reply = rpc.prompt_observability_agent("one", {"instance_id": identifier}, context=RpcContext())

    assert "result" in reply, reply
    result = reply["result"]
    assert result["found"] is True and result["instance_id"] == identifier
    assert _rows_by_instance(result) == {identifier}
    assert rpc.prompt_observability_agent("gone", {"instance_id": "personainst_gone"}, context=RpcContext())["result"] == {
        "found": False, "instance_id": "personainst_gone"}
    assert method_tier("runtime.prompt_observability.agent") == "read"


def test_the_catalog_fallback_builds_the_hash_an_agents_read_advertised(placed_agent):
    from agent_runtime.prompt_observability import catalog_store

    identifier = placed_agent["persona_instance_id"]
    section = rpc.prompt_observability_agent("one", {"instance_id": identifier}, context=RpcContext())["result"]
    refs = {ref for row in section["chat_contexts"]
            for ref in (row.get("available_skills_ref"), row.get("accessible_skills_ref")) if ref}
    assert refs, section
    ref = min(refs)
    assert catalog_store.load_skills_catalog_from_store(ref) is None

    reply = rpc.skills_catalog("catalog", {"content_hash": ref}, context=RpcContext())["result"]

    assert reply["found"] is True, reply
    assert catalog_store.load_skills_catalog_from_store(ref) is not None

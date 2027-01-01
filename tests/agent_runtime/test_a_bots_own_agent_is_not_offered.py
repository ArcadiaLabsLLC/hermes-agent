"""A bot on a chat app answers as an agent of its own; a person's new chat never lands on that one (owner 2026-12-28)."""
from dataclasses import replace

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agent_lifecycle import idle_instances
from agent_runtime.install_roots import ensure_install_identity, roots
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_directory_use_facts import directory, instances


def test_a_bots_own_agent_says_so_and_no_new_chat_reuses_it(placed_agent):  # noqa: F811
    ensure_install_identity(roots.store_root())
    mine, bots = instances()
    store = PersonaInstanceStore()
    workspace = store.get(mine).workspace_id
    store.update(replace(store.get(bots), workspace_id=workspace))
    persona = store.get(mine).persona_id

    def reusable():
        return {one.id for one in idle_instances(persona, workspace, seated=lambda _install: frozenset())}

    assert reusable() == {mine, bots} and not any(row["for_bot"] for row in directory().values())
    store.update(replace(store.get(bots), spawned_by="bot.telegram"))
    assert {key: row["for_bot"] for key, row in directory().items()} == {mine: False, bots: True}
    assert reusable() == {mine}

"""An unmarked placement id is refused by both doors that could mint an instance."""

from __future__ import annotations
from agent_runtime.chats import add_instance

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.office import OfficeStore
from agent_runtime.agents import PersonaInstanceStore

from tests.agent_runtime.office_seed import seed_workspace_record

WORKSPACE = "ws_unplaced_test"

#: A placement token with no ``_agent_`` marker. No door can mint it now.
UNMARKED_PLACEMENT_ID = "chara_a2_7b31d0e4"


@pytest.fixture
def qa_persona():
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    persona = AgentPersona(
        id="qa",
        display_name="QA Agent",
        role="qa",
    )
    AgentStore().save(persona)
    return persona


@pytest.fixture
def seeded_workspaces(qa_persona):
    seed_workspace_record(WORKSPACE)
    OfficeStore().ensure_surface(WORKSPACE, created_by="seed")
    return OfficeStore()


def test_the_placement_verb_really_does_refuse_this_id_shape(seeded_workspaces):
    """Both routes that minted the ghost now refuse its id shape
    (RT-AGENT-CREATE-REFUSES-UNMARKED, owner ruling 2026-10-15: one id shape,
    one rule). The create door refused it already; the store's
    ``add_instance`` (the ``persona instance create`` route) now refuses it too.

    KILLING MUTATION: drop the ``looks_like_deliberate_placement`` floor in
    chats' ``add_instance`` -> the ``pytest.raises`` below fails.
    """

    from agent_runtime.agents import perform_agent_create
    from tests.serve_authority import authorized_verb
    perform_agent_create = authorized_verb(perform_agent_create, "runtime.agent.create")

    outcome = perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [0.0, 0.0],
            "idempotency_key": "unplaced-fixture-premise",
            "placement_id": UNMARKED_PLACEMENT_ID,
        }
    )
    assert outcome.refusal is not None
    assert outcome.refusal.data["reason"] == "placement_id_not_discriminable"
    with pytest.raises(ValueError, match="placement_id_not_discriminable"):
        add_instance(PersonaInstanceStore(),
            persona_id="qa", placement_id=UNMARKED_PLACEMENT_ID, workspace_id=WORKSPACE
        )

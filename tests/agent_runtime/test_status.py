import pytest

from hermes_cli.harness_parts.status.read import build_status

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def test_status_lists_the_placed_agents(isolate_agent_runtime_root):
    # A status build mints no instance (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT), so the
    # roster it shows is the one an agent was placed into.
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    placed = mint_placed_instance("dev", placement="agent_1")
    status = build_status()
    assert placed.id in {instance["persona_instance_id"] for instance in status["persona_instances"]}
    assert status["persona_instance_runtime"]["enabled"] is True

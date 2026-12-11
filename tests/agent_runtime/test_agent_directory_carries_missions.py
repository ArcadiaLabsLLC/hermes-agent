"""Every directory row carries its instance's mission, the same keys the frame's summary row carries.

Row RT-PKG-ETERNIA-LISTS-EVERY-AGENTS-MISSION-WITH-ONE-ACCOUNT-WIDE-CALL: Eternia's home deck lists every
agent's mission from ``runtime.agent.directory`` instead of the snapshot frame, so a row's ``state``,
``goal_id`` and ``current_chat_goal`` must equal that instance's frame entry (``persona_instance_summary``).
"""
from dataclasses import replace

from agent_runtime.install_roots import paths
from agent_runtime.devices.gateway_identity import ensure_install_identity
from agent_runtime.persona_assignments import PersonaInstanceStore, persona_instance_summary
from agent_runtime.vocabulary import WorkerSessionState
from tests.agent_runtime.test_agent_directory_use_facts import directory
from tests.agent_runtime.test_serve_rpc_open_chat import placed_agent, qa_persona

MISSION = ("state", "goal_id", "current_chat_goal")


def test_a_directory_row_carries_its_instances_mission(placed_agent):
    """Mutation (run, red): drop the mission spread from ``instance_catalog._project`` -> KeyError ``state``
    reds this test."""
    ensure_install_identity(paths.store_root())
    store = PersonaInstanceStore()
    instance = next(iter(store.list_all()))
    store.update(replace(instance, goal_id="goal_ship_docs", current_chat_goal="Ship the docs",
                         state=WorkerSessionState.RUNNING))
    stored = store.get(instance.id)
    row = directory()[instance.id]
    frame = persona_instance_summary(stored)
    assert {key: row[key] for key in MISSION} == {
        "state": "running", "goal_id": "goal_ship_docs", "current_chat_goal": "Ship the docs"}
    assert {key: row[key] for key in MISSION} == {key: frame[key] for key in MISSION}

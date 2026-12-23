"""The agents door's consumer effects that no other test pins (close-out, RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: a context frame's SOUL.md is offered and its config.yaml never
(``test_serve_rpc_agent_files.py::test_config_yaml_and_the_memory_files_are_never_offered_or_served``); a
profile's spawning pause is the marker in its home, so it survives a restart, and pauses no other profile
(``test_subagent_spawning_native.py::test_a_paused_profile_leaves_every_other_agent_in_the_serve_spawning``);
``runtime.agent.create`` refuses an unknown persona before anything is written
(``test_serve_rpc_agent_create.py::test_an_unknown_bare_persona_is_refused_and_provably_wrote_nothing``,
``test_agent_create_service.py::test_the_service_itself_refuses_an_unknown_bare_persona``);
``runtime.persona.list`` admits a profile created since the last frame
(``test_profile_persona_discovery.py::test_the_persona_list_call_admits_a_new_profile_before_any_frame``).
Every test runs in the ``tests/agent_runtime`` conftest's isolated store root.
"""

from __future__ import annotations

from agent_runtime import agents


def test_every_name_the_door_offers_resolves_from_its_module():
    """Killing mutation: point ``agent_written_files`` at ``agent_runtime.agent_readiness.profile_context`` in
    the door's name table -> reading the name raises, red."""

    missing = [name for name in agents.__all__ if not hasattr(agents, name)]
    assert missing == []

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

import json

from agent_runtime.chats import ArtifactReader
from agent_runtime import agents, prompt_observability
from agent_runtime.prompt_observability import prompt_observability_dir


def test_every_name_the_door_offers_resolves_from_its_module():
    """Killing mutation: point ``agent_written_files`` at ``agent_runtime.agents.profiles.profile_context`` in
    the door's name table -> reading the name raises, red."""

    missing = [name for name in agents.__all__ if not hasattr(agents, name)]
    assert missing == []


def test_agent_files_offer_only_the_frames_the_caller_passes_down(tmp_path):
    """Killing mutation: ``agent_written_files`` reads ``load_latest_prompt_observability_contexts()`` itself
    when ``context_frames`` is empty -> the stored frame's SOUL.md is offered to a caller that passed none, red."""

    soul = tmp_path / "SOUL.md"
    soul.write_text("# Soul\n", encoding="utf-8")
    store = prompt_observability_dir()
    store.mkdir(parents=True, exist_ok=True)
    (store / "ctx_door.json").write_text(json.dumps({"context_id": "ctx_door", "context_files": [
        {"path": str(soul), "name": soul.name, "included": True}]}), encoding="utf-8")
    frames = prompt_observability.load_latest_prompt_observability_contexts()

    reader = ArtifactReader(None, True)
    roots = agents.agent_tree.context_project_roots
    files = agents.agent_written_files(limit=10, reader=reader, project_roots=roots, context_frames=frames)
    assert str(soul) in [item.reference for item in files]
    assert [row for row in agents.agent_written_files(limit=10, reader=reader, project_roots=roots)
            if row.kind == "context_file"] == []

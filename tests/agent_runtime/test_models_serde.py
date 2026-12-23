from hermes_time import now

from agent_runtime.vocabulary import AgentPersona, Event
from agent_runtime.vocabulary import from_jsonable, to_jsonable


def test_all_stage_one_models_round_trip():
    ts = now()
    models = [
        AgentPersona(
            id="pm",
            display_name="PM",
            role="pm",
        ),
        # S27: ``Proof``/``ProofType`` left this set with the record itself --
        # its own docstring scoped it to "until task records leave in S8".
        # See test_s27_proof_record_removal.
        Event(ts=ts, type="persona_instance.created", task_id="task_abc", run_id=None, persona_id=None),
    ]

    for model in models:
        assert from_jsonable(type(model), to_jsonable(model)) == model


def test_agent_persona_legacy_json_defaults_new_stage9_fields():
    raw = {
        "id": "qa",
        "display_name": "QA Agent",
        "role": "qa",
        "model": None,
        "provider": None,
        "api_mode": "codex_responses",
        "toolsets": ["file"],
        "system_prompt_path": "personas/qa/system.md",
        "soul_overlay_path": "SOUL.md",
        "autonomy": "autonomous",
        "schema_version": 1,
    }

    persona = from_jsonable(AgentPersona, raw)

    assert persona.hermes_profile is None
    # A pre-2026-10-08 row still carrying the deleted persona-level list loads
    # without it (serde keeps declared fields only).
    assert not hasattr(persona, "toolsets")
    assert persona.skills == []
    # A row still carrying the deleted prompt-path keys loads without them.
    assert not hasattr(persona, "system_prompt_path")
    assert not hasattr(persona, "soul_overlay_path")
    assert persona.required_mcp_servers == []
    assert persona.include_core_context_files is False

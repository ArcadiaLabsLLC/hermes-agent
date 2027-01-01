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

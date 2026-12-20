"""Apply a reviewed change to a full named duplicate without moving the source seat."""
from agent_runtime.agents.create.agent_create.perform import place_agent_seat
from agent_runtime.agents.create.agent_duplicate import duplicate_agent
from agent_runtime.agents.identity.edits.contracts import ART, AgentEditRefused, Edit, fingerprint
from agent_runtime.agents.identity.edits.profile import Subject, exact_instance

__layer__ = "lanes"


def copy_target(source, plan, receipt, authority, scope):
    receipt.save("copying", source=source.target)
    made = duplicate_agent(source.persona.id, plan["name"]).persona
    if made.id == source.persona.id or not made.hermes_profile or made.hermes_profile == source.target["profile_id"]:
        raise AgentEditRefused("recovery_required", phase="copy", rolled_back=False)
    subject = Subject.load(made.id)
    receipt.save("copied", target=subject.target)
    if source.instance is not None:
        params = {k: v for k, v in plan.items() if k in {"workspace_id", "realm_id", "position"}}
        params.update(persona_id=made.id, display_name=made.display_name,
                      idempotency_key="edit-" + fingerprint([made.id, receipt.digest]))
        if scope is not None:
            params["client_scope"] = scope
        outcome = place_agent_seat(params, authority=authority)
        if outcome.refusal:
            raise AgentEditRefused(outcome.refusal.reason, outcome.refusal.code, phase="place",
                                   target=subject.target, rolled_back=False)
        seat = exact_instance(outcome.result["persona_instance_id"])
        subject = Subject.load(made.id, seat)
        receipt.save("seated", target=subject.target)
    return subject


def retarget(method, params, subject, request_id):
    body = dict(params)
    if method == Edit.INSTANCE:
        body["persona_instance_id"] = subject.instance.id
    else:
        body["persona_id"] = subject.persona.id
    if method in ART:
        record = subject.instance or subject.persona
        body.update(id=record.id, expected_revision=(record.character_assignment or {}).get("revision", 0),
                    operation_id=fingerprint([request_id, record.id]))
    return body

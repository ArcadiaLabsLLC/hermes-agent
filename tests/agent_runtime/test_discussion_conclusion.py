"""An optional conclusion uses the existing worker, journal and cancellation."""
from dataclasses import replace

import pytest

from agent_runtime.discussions import DefinitionError
from tests.agent_runtime.test_discussion_runtime import command, engine, room_service, settled, wait_until
from tests.agent_runtime.test_native_discussion_room import spec

pytestmark = pytest.mark.timeout(90)


def start(service, *, enabled=True, rounds=1):
    value = spec(2)
    settings = replace(value.settings, rounds=rounds, synthesize=enabled, moderator=value.participants[0])
    return service.begin_room("ws", replace(value, settings=settings), client_scope="a"*64, key="conclude",
                              topic="Review the design", actor_id="operator")


@pytest.mark.parametrize("enabled,expected", [(False, 2), (True, 3)])
@pytest.mark.parametrize("rounds", [1, 3])
def test_conclusion_is_opt_in_and_exactly_once_across_reconstruction(engine, enabled, expected, rounds):
    service, ctx = engine
    ctx.lose_callback = True
    run = start(service, enabled=enabled, rounds=rounds)
    view = wait_until(lambda: settled(service, run))
    assert len(ctx.calls) == expected
    if enabled:
        assert "scheduled final synthesis" in ctx.calls[-1].message
        assert "Review the design" in ctx.calls[-1].message
        assert ctx.calls[-1].session_id == ctx.calls[0].session_id
        assert ctx.calls[-1].client_message_id != ctx.calls[0].client_message_id
        assert view["log"]["events"][-1]["payload"]["reason_code"] == "conclusion_completed"
    service.close()
    restored = room_service(ctx)
    try:
        restored.start()
        restored.prepare(restored.bindings()[0])
        assert len(ctx.calls) == expected
        assert restored.view("ws", run["run_id"])["log"]["events"] == view["log"]["events"]
    finally:
        restored.close()


@pytest.mark.parametrize("outcome", ["failure", "stop"])
def test_conclusion_failure_and_confirmed_stop_keep_public_history(engine, outcome):
    service, ctx = engine
    def invoke(args):
        if "scheduled final synthesis" in args.message:
            ctx.failure = outcome == "failure"
            if outcome == "stop":
                ctx.hold.set()
        return ctx.model(args)
    ctx.invoke = invoke
    run = start(service)
    if outcome == "failure":
        view = wait_until(lambda: settled(service, run))
        assert view["log"]["events"][-1]["payload"]["reason_code"] == "conclusion_failed"
    else:
        wait_until(lambda: len(ctx.calls) == 3)
        view = service.view("ws", run["run_id"])
        task = next(t for t in view["tasks"] if t["status"] == "running")
        assert task["round_index"] == 1
        assert task["source_event_seq"] >= 1
        command(service, run, "stop")
        wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "paused")
        view = service.view("ws", run["run_id"])
    assert len([e for e in view["log"]["events"] if e["kind"] == "message.member"]) == 2
    assert len(ctx.calls) == 3


def test_conclusion_requires_an_explicit_member():
    value = spec(2).to_dict()
    value["settings"]["moderator"] = None
    value["settings"]["synthesize"] = True
    with pytest.raises(DefinitionError, match="moderator_required"):
        type(spec(2)).parse(value)


def test_a_question_survives_a_restart_and_its_answer_goes_to_the_same_turn(engine):
    """MUTATION: drop the snapshot's prompts (``authority_members._follow``) and the restarted room shows no question."""
    service, ctx = engine
    heard = []

    def invoke(turn):
        if "scheduled final synthesis" in turn.message:
            heard.append((turn.session_id, turn.ask("clarify", question="Brief or detailed?", choices=["Brief", "Detailed"])))
        return ctx.model(turn)

    ctx.invoke = invoke
    run = start(service)

    def asked(where):
        return next((task for task in where.view("ws", run["run_id"])["tasks"] if task["question"]), None)

    question = wait_until(lambda: asked(service))
    service.close()
    restored = room_service(ctx)
    try:
        restored.start()
        recovered = wait_until(lambda: asked(restored))
        assert (recovered["native_id"], recovered["question"]) == (question["native_id"], question["question"])
        command(restored, run, "answer", task_id=recovered["task_id"], generation=recovered["generation"],
                native_id=recovered["native_id"], answer="Brief")
        view = wait_until(lambda: settled(restored, run))
        assert heard == [(ctx.calls[0].session_id, "Brief")] and len(ctx.calls) == 3
        assert view["log"]["events"][-1]["payload"]["reason_code"] == "conclusion_completed"
    finally:
        restored.close()


def test_stop_before_conclusion_does_not_schedule_it(engine):
    service, ctx = engine
    ctx.hold.set()
    run = start(service)
    assert ctx.entered.wait(10)
    command(service, run, "stop")
    wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "paused")
    service.prepare(service.bindings()[0])
    assert len(ctx.calls) == 1

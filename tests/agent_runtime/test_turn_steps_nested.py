"""What a real turn leaves in a recording: its model calls and tools under it, a helper's turn under the tool that
asked for it. The turns here run without nemo-relay, which Hermes no longer installs."""

from __future__ import annotations

import json
import sys
import threading
import uuid

import pytest

from agent_runtime.observability import CANCELLED, FAILED, record_work, work_record
from tests._downstream.load_wait import async_wait_for, wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(90)  # a real gateway start and its turns


@pytest.fixture(scope="module", autouse=True)
def without_nemo_relay():
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, "nemo_relay", None)
        yield


class _AsksAHelper(list):
    """One tool that fails, then a helper that uses a tool, then the answer."""

    def __init__(self, model):
        super().__init__([1])
        self.model, self.own, self.helpers = model, 0, 0

    def pop(self, _index=0):
        if any("look around" in json.dumps(m) for m in self.model.requests[-1]["messages"] if m["role"] == "user"):
            self.helpers += 1
            return ({"tool": "read_file", "args": {"path": "nowhere/plum_jam.txt"}} if self.helpers == 1
                    else {"text": "looked"})
        self.own += 1
        return [{"tool": "read_file", "args": {"path": "nowhere/plum_jam.txt"}},
                {"tool": "delegate_task", "args": {"goal": "look around", "context": "x"}},
                {"text": "done"}][min(self.own, 3) - 1]


def _all_ended():
    return not [work for work in work_record._recording.works if work.line[7] is None]


def _stopped_while_its_model_answers(authority, model):
    """A person stops the answer before the model has said a word."""
    held = threading.Event()
    model.script, asked = [{"held": held, "text": "never read"}], len(model.requests)

    async def submit_and_stop():
        rpc, _ = await authority.client()
        chat = await rpc("session.create", request_id=uuid.uuid4().hex, cwd=str(authority.home), source="gui",
                         follow_profile_config=True)
        of = {"session_id": chat["session_id"]}
        sent = await rpc("prompt.submit", **of, text="go", submission_id=uuid.uuid4().hex)
        await async_wait_for(lambda: len(model.requests) > asked, 20, what="the model is asked")
        receipt = await rpc("prompt.receipt", **of, admission_id=sent["admission_id"])
        await rpc("session.interrupt", **of, execution_generation=receipt["execution_generation"])

    try:
        authority.run(submit_and_stop())
        wait_for(_all_ended, 20, what="the stopped turn's end")
    finally:
        held.set()


def test_a_stopped_turn_and_a_refused_one_are_not_recorded_as_finished(persona_turns):  # noqa: F811
    # First in the file: a helper that answers late starts a turn after its own test, which would be recorded here.
    authority, model, _persona = persona_turns
    record_work("start")
    try:
        _stopped_while_its_model_answers(authority, model)
        model.script = [{"status": 402, "text": "insufficient credits"}]
        assert authority.turn("go").outcome == "failed"
        wait_for(_all_ended, 20, what="the refused turn's end")
    finally:
        said = record_work("stop")
    ends = [(said["names"][job[0]], job[7]) for job in said["jobs"] if said["names"][job[0]] in ("turn", "model request")]
    # MUTATION: end a turn by whether its run returned, and both are FINISHED: a stop and a refusal return like an answer.
    assert ends == [("turn", CANCELLED), ("model request", CANCELLED), ("turn", FAILED), ("model request", FAILED)]


def test_a_turn_holds_its_calls_and_a_tool_its_helpers_turn(persona_turns):  # noqa: F811
    authority, model, _persona = persona_turns
    script = model.script = _AsksAHelper(model)
    record_work("start")
    try:
        assert authority.turn("go").outcome == "completed"
        wait_for(lambda: script.helpers == 2, 20, what="the helper's answer")
        wait_for(_all_ended, 20, what="the helper's end")
    finally:
        said = record_work("stop")
    jobs, names = said["jobs"], said["names"]

    def under(job):
        return names[job[0]] if job[5] is None else f"{under(jobs[job[5]])} > {names[job[0]]}"

    told, helper = [(under(job), job[7]) for job in jobs if not names[job[0]].startswith(("unnamed.", "memory.", "loop."))], "turn > conversation > tool > helper turn"
    steps = [each for each in told if each[0].rpartition(" > ")[2] in ("model request", "tool", "helper turn")]
    # MUTATION: count the calls from their hooks as well and each of them is here twice.
    assert sorted(steps) == sorted([
        *[("turn > conversation > model request", 0)] * script.own, ("turn > conversation > tool", 2), ("turn > conversation > tool", 0), (helper, 0),
        *[(f"{helper} > conversation > model request", 0)] * 2, (f"{helper} > conversation > tool", 2)]), told
    # A word no module of ours is named after: the recording names those, ``local_secret_handoff`` too.
    assert "plum_jam" not in json.dumps(said) and "look around" not in json.dumps(said)


def test_a_turn_with_a_tool_runs_without_nemo_relay_and_warns_of_nothing(persona_turns, caplog):  # noqa: F811
    authority, model, _persona = persona_turns
    model.script = [{"tool": "read_file", "args": {"path": "nowhere.txt"}}, {"text": "done"}]
    assert authority.turn("go").outcome == "completed" and len(model.requests) >= 2
    assert sys.modules["nemo_relay"] is None
    assert not [record for record in caplog.records
                if record.levelno > 20 and "relay" in record.getMessage().lower()]


def test_hermes_doctor_has_no_word_against_an_install_without_nemo_relay(capsys):
    from hermes_cli import doctor_config

    # MUTATION: make RelayUnavailable a RuntimeError again and doctor asks for a configuration to be mended.
    found = doctor_config._check_relay_plugins(False)
    assert "not available on this platform" in capsys.readouterr().out and not found.manual_issues

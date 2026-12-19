"""A turn that may have run says so after a restart, and its id never runs again (RPC revision 22).

Doc 05 § turn state. A dead executor settles to the ONE terminal state
``interrupted``; ``provider_submitted`` (written only as the request leaves),
``stopped`` and ``last_tool`` (journaled at tool start) are facts no repair
erases, and ``turn_may_have_run`` reads them in one place. Re-presenting the
id on either lane replays a stored reply or refuses ``chat_turn_may_have_run``
with the facts. ``dismiss`` is the one operator action.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import (
    ChatErrorKind, mark_stale_inflight_turns_interrupted, mission_chat_turn_record,
    resolve_mission_chat_turn, transition_mission_chat_turn,
)
from agent_runtime.chat_turn.engine.operator_execution import execution_status
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_started_payload
from agent_runtime.chats.sessions.persona_chat_history.markers import _terminal_turn_marker_rows
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
from tests.agent_runtime.test_chat_lease_finalization_tail import ROOT, _args, _envelopes, _install_chat_lane
from tests.chat_turn_request import unserved_turn

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


class _Killed(RuntimeError):
    """Stands in for the process dying mid-tool: the journal snapshot taken first is what a kill leaves."""


def _provider(monkeypatch, *, tool: str | None):
    calls: list[str] = []
    seen: list[dict] = []

    class _Provider:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, **kwargs):
            calls.append(message)
            if tool is None:
                return SimpleNamespace(final_response="ran", input_tokens=1, output_tokens=1, total_tokens=2, raw={})
            kwargs["stream_callback"]("Let me check.")  # the provider answered: the request left
            kwargs["trace_callback"](_tool_started_payload("run.tool.started", tool))
            seen.append(mission_chat_turn_record(session_id=ROOT, client_message_id="cm-1", read_only=True))
            raise _Killed("killed mid-tool")

    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _Provider)
    return calls, seen


def _send(handler, capsys):
    code = handler._cmd_mission_chat_message(unserved_turn(_args("cm-1")))
    frames = [f for f in _envelopes(capsys) if f.get("capability_id") == "mission.chat.message"]
    return code, frames[-1]


def _assert_refused(handler, capsys, calls):
    code, refusal = _send(handler, capsys)
    assert (code, refusal["error_kind"]) == (2, str(ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN)), refusal
    assert (refusal["provider_submitted"], refusal["last_tool"]["name"]) == (True, "terminal")
    assert "new client_message_id" in refusal["next_expected"]
    assert len(calls) == 1, "the same id ran a second model call"
    return refusal


def test_a_turn_killed_mid_tool_keeps_its_facts_and_its_id_never_runs_again(monkeypatch, capsys):
    handler = _install_chat_lane(monkeypatch)
    calls, seen = _provider(monkeypatch, tool="terminal")
    _send(handler, capsys)
    # What a kill at that instant leaves: the request left and the tool is on disk.
    assert (seen[0]["state"], seen[0]["provider_submitted"]) == ("executing", True)
    assert [e["name"] for e in seen[0]["elements"] if e.get("kind") == "tool"] == ["terminal"]

    facts = _assert_refused(handler, capsys, calls)
    assert "may not have finished" in facts["next_expected"]  # the tool started and never reported back
    record = mission_chat_turn_record(session_id=ROOT, client_message_id="cm-1")
    assert (record["state"], record["provider_submitted"]) == ("interrupted", True)

    # A restart's sweep, then a dismiss: the facts and the refusal stay the same.
    mark_stale_inflight_turns_interrupted(session_id=ROOT, active_client_message_id=None)
    assert _assert_refused(handler, capsys, calls)["last_tool"] == facts["last_tool"]
    assert resolve_mission_chat_turn(session_id=ROOT, client_message_id="cm-1", turn_id=record["turn_id"]).value == "persisted"
    _assert_refused(handler, capsys, calls)
    after = mission_chat_turn_record(session_id=ROOT, client_message_id="cm-1")
    assert (after["state"], after["provider_submitted"], after["resolution"]) == ("interrupted", True, "dismiss")


def test_a_dead_executing_turn_is_settled_interrupted_by_the_resend_that_finds_it(monkeypatch, capsys):
    handler = _install_chat_lane(monkeypatch)
    calls, _ = _provider(monkeypatch, tool=None)
    for state in ("pending", "executing"):
        transition_mission_chat_turn(session_id=ROOT, client_message_id="cm-1", turn_id="cm-1", state=state,
                                     metadata={"root_chat_session_id": ROOT, "provider_submitted": True}
                                     if state == "executing" else {"root_chat_session_id": ROOT},
                                     elements=[{"kind": "tool", "name": "terminal", "status": "running"}])
    code, refusal = _send(handler, capsys)
    assert (code, refusal["error_kind"], refusal["journal_state"]) == (2, "chat_turn_may_have_run", "interrupted")
    assert calls == []


def test_a_turn_killed_before_its_model_call_says_so_and_may_run_once(monkeypatch, capsys):
    handler = _install_chat_lane(monkeypatch)
    calls, _ = _provider(monkeypatch, tool=None)
    boundary = commit_run._RunPhases._cross_provider_boundary
    left: list[dict] = []

    def _dies_at_the_boundary(turn):
        left.append(mission_chat_turn_record(session_id=ROOT, client_message_id="cm-1", read_only=True))
        raise _Killed("killed before the request left")

    monkeypatch.setattr(commit_run._RunPhases, "_cross_provider_boundary", _dies_at_the_boundary)
    _send(handler, capsys)
    # Absent, never ``False``, means the model was never called; a restart's sweep keeps it absent.
    assert left[0]["state"] == "pending" and "provider_submitted" not in left[0]
    mark_stale_inflight_turns_interrupted(session_id=ROOT, active_client_message_id=None)
    record = mission_chat_turn_record(session_id=ROOT, client_message_id="cm-1")
    assert "provider_submitted" not in record and calls == []
    monkeypatch.setattr(commit_run._RunPhases, "_cross_provider_boundary", boundary)
    code, answer = _send(handler, capsys)
    assert (code, answer.get("reply"), len(calls)) == (0, "ran", 1)


def test_the_status_read_and_the_history_marker_carry_the_facts(monkeypatch, capsys):
    handler = _install_chat_lane(monkeypatch)
    _provider(monkeypatch, tool="terminal")
    _send(handler, capsys)
    status = execution_status(ROOT, "cm-1")
    marker = next(row for row in _terminal_turn_marker_rows(session_id=ROOT, assistant_client_message_ids=set())
                  if row.get("client_message_id") == "cm-1")
    for read in (status, marker):
        assert (read["provider_submitted"], read["stopped"], read["last_tool"]["name"]) == (True, False, "terminal")

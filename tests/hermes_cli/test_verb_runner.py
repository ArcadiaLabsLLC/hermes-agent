"""The CLI verb runner of the ``workspace slots`` verbs."""

from __future__ import annotations

import argparse
import json

import pytest

from agent_runtime.workspaces import SlotEnvRefused
from agent_runtime.workspaces import SlotRefused
from hermes_cli.harness_parts import workspace_slots_commands
from hermes_cli.harness_parts.verb_runner import run_refusing_verb

ARGS = argparse.Namespace(json=True)


def _raise(exc):
    def action():
        raise exc

    return action


def _envelope(capsys) -> dict:
    out = capsys.readouterr()
    text = (out.out or out.err).strip()
    return json.loads(text[text.index("{"):])


def test_a_payload_prints_its_kind_envelope_and_exits_zero(capsys):
    assert run_refusing_verb(ARGS, "workspace_slots", lambda: {"slots": []}, refusals=(SlotRefused,)) == 0
    assert _envelope(capsys)["kind"] == "workspace_slots"


@pytest.mark.parametrize(
    "runner, exc",
    [
        (workspace_slots_commands._emit_workspace_slot_verb, SlotRefused("slot_unknown", "no slot 'x'")),
        (workspace_slots_commands._emit_workspace_slot_verb, SlotEnvRefused("slot_unknown", "no slot 'x'")),
    ],
)
def test_each_listed_refusal_spends_its_reason_and_exits_by_its_wire_code(capsys, runner, exc):
    code = runner(ARGS, "k", _raise(exc))

    assert code == 4
    envelope = _envelope(capsys)
    assert envelope["error"]["code"] == "slot_unknown"
    assert envelope["error"]["message"] == "slot_unknown: no slot 'x'"


def test_a_plain_input_error_keeps_its_own_text_on_the_workspace_verbs(capsys):
    code = workspace_slots_commands._emit_workspace_slot_verb(ARGS, "k", _raise(ValueError("--env expects KEY=VALUE")))

    assert code != 0
    assert _envelope(capsys)["error"]["message"] == "--env expects KEY=VALUE"


def test_an_unlisted_exception_propagates():
    """Killing mutation: catch ``Exception`` in ``run_refusing_verb`` → this
    raise is swallowed into an envelope and the test fails."""

    with pytest.raises(RuntimeError, match="store down"):
        run_refusing_verb(ARGS, "k", _raise(RuntimeError("store down")), refusals=(SlotRefused,))


def test_a_workspace_slot_envelope_states_its_root(capsys):
    """Killing mutation: drop ``stamp=`` from ``_emit_workspace_slot_verb`` -> no
    ``resolution`` on the slot envelope, red (the root-observability scan alone only
    proves a call site is spelled)."""

    assert workspace_slots_commands._emit_workspace_slot_verb(ARGS, "workspace_slots", lambda: {"slots": []}) == 0
    envelope = _envelope(capsys)
    assert envelope["kind"] == "workspace_slots" and "resolution" in envelope
    assert "error_kind" not in envelope["resolution"], envelope["resolution"]

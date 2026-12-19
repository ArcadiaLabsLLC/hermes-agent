"""RT-PKG-ONE-OPERATION-RESULT-PRINTER-SERVES-EVERY-HARNESS-COMMAND: every harness verb prints through one printer.

One verb per former sink (the Stage-42 envelope printer, the ``characters`` printer, the CLI-resident
``emit_operation_result``): each result reaches ``print_operation_result`` once, and its ``--json`` bytes are
the house encoding of the payload it handed over.

Killing mutation, seen red: put ``_characters_print`` back to printing on its own
(``print(emit_json({**data, **draftsman()}))`` instead of ``report_operation_result``) -> the payload-contract
verb never reaches the printer, ``test_each_former_sink_prints_through_the_one_printer[characters]`` red.
"""

from __future__ import annotations

import argparse

import pytest

from agent_runtime.vocabulary import emit_json
from hermes_cli.harness_parts.parser import build_parser
from hermes_cli.harness_parts import operation_result


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["harness", "execution-identity", "--json"], id="stage42-envelope"),
        pytest.param(["harness", "characters", "payload-contract", "--json"], id="characters"),
        pytest.param(["harness", "pets", "gallery", "--local-only", "--json"], id="cli-resident"),
    ],
)
def test_each_former_sink_prints_through_the_one_printer(argv, capsys, monkeypatch):
    printed: list[dict] = []
    real = operation_result.print_operation_result

    def spy(args, payload, human=None, **shape):
        printed.append(payload)
        real(args, payload, human, **shape)

    monkeypatch.setattr(operation_result, "print_operation_result", spy)
    top = argparse.ArgumentParser()
    build_parser(top.add_subparsers(dest="command"))
    args = top.parse_args(argv)

    assert args.func(args) == 0
    assert len(printed) == 1
    assert capsys.readouterr().out == emit_json(printed[0]) + "\n"

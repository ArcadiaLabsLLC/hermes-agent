"""The harness CLI's one printer: every ``hermes harness`` verb's result is written by ``print_operation_result``.

A verb reports one payload and, when it has one, the line a person reads instead. The printer writes it in
one of two shapes, which the verb names:

- a verb with its own human line: ``--json`` prints the payload (one indented block, or one compact line per
  result when the verb streams receipts), else the line (no line: the payload's ``error``, else the payload);
- a Stage-42 envelope (``envelope=True``): ``--json`` or ``--output json|yaml|table|wide``, ``--fields`` and
  ``--quiet``.

Verbs that live behind a feature door never print: they report through
``agent_runtime.vocabulary.report_operation_result``, and the parser binds them with ``printing`` (or
``printing_lines``), which sets the printer as their sink. Verbs still in the CLI call
``emit_operation_result`` (``emit_envelope`` for a Stage-42 envelope): the serve runs some of them in process with a sink of its own
(``harness_support.stage42_operation_result``), otherwise it prints.
"""

from __future__ import annotations

import functools
import json
import sys
from collections.abc import Callable
from typing import Any

__layer__ = "policy"
__all__ = [
    "apply_fields",
    "emit_envelope",
    "emit_operation_result",
    "print_operation_result",
    "printing",
    "printing_lines",
    "quiet_output",
    "table_output",
]


def print_operation_result(
    args: Any,
    payload: dict,
    human: str | None = None,
    *,
    envelope: bool = False,
    default_output: str | None = None,
    stream: bool = False,
) -> None:
    """Write one verb result to stdout, in the shape the verb names (see the module docstring)."""
    from agent_runtime.vocabulary import emit_json, emit_json_line

    if envelope:
        text = _envelope_text(args, payload, default_output)
    elif getattr(args, "json", False):
        text = emit_json_line(payload) if stream else emit_json(payload)
    else:
        text = human if human is not None else (payload.get("error") or str(payload))
    sys.stdout.write(text + "\n")
    if stream:  # a streamed receipt is flushed the moment it lands: its reader tails a pipe Python would block-buffer
        sys.stdout.flush()


def emit_operation_result(
    args: Any,
    payload: dict,
    human: str | None = None,
    *,
    envelope: bool = False,
    default_output: str | None = None,
) -> None:
    """A CLI-resident verb's result: to the caller's sink when one is set, else printed."""
    if getattr(args, "operation_result_sink", None) is not None:
        from agent_runtime.vocabulary import report_operation_result

        report_operation_result(args, payload, human)
        return
    print_operation_result(args, payload, human or None, envelope=envelope, default_output=default_output)


def emit_envelope(data: dict, *, args: Any, default_output: str | None = None) -> None:
    """A CLI-resident verb's Stage-42 envelope: ``emit_operation_result`` in the envelope shape."""
    emit_operation_result(args, data, envelope=True, default_output=default_output)


def printing(verb: Callable[[Any], int], *, stream: bool = False) -> Callable[[Any], int]:
    """``verb`` bound for the command line: every result it reports goes to the one printer."""

    @functools.wraps(verb)
    def run(args: Any) -> int:
        def sink(payload: dict, human: str | None = None) -> None:
            print_operation_result(args, payload, human, stream=stream)

        args.operation_result_sink = sink
        return verb(args)

    return run


def printing_lines(verb: Callable[[Any], int]) -> Callable[[Any], int]:
    """``printing`` for a verb that streams one receipt per stage (``--json`` writes one line each)."""
    return printing(verb, stream=True)


def _envelope_text(args: Any, data: dict, default_output: str | None) -> str:
    from agent_runtime.vocabulary import emit_json

    output = "json" if getattr(args, "json", False) else (
        getattr(args, "output", None) or default_output or ("table" if sys.stdout.isatty() else "json")
    )
    data = apply_fields(data, getattr(args, "fields", None))
    if getattr(args, "quiet", False):
        return quiet_output(data)
    if output == "json":
        return emit_json(data)
    if output == "yaml":
        from agent_runtime.vocabulary import yaml_io

        return yaml_io.dump(json.loads(emit_json(data)), sort_keys=False, allow_unicode=True)
    return table_output(data, wide=output == "wide")


def apply_fields(data: dict, fields_text: str | None) -> dict:
    """``--fields``: keep only the named keys (each item's, for a list envelope)."""
    if not fields_text:
        return data
    fields = [field.strip() for field in fields_text.split(",") if field.strip()]
    if data.get("kind") == "list":
        kept = []
        for item in data.get("items") or []:
            kept.append({key: item.get(key) for key in fields if key in item})
        return {**data, "items": kept}
    return {key: data.get(key) for key in ["schema_version", "kind", *fields] if key in data}


def quiet_output(data: dict) -> str:
    """``--quiet``: the id (one per line for a list envelope)."""
    if data.get("kind") == "list":
        return "\n".join(str(item.get("id") or item.get("task_id") or "") for item in data.get("items") or [] if item)
    return str(data.get("id") or data.get("task_id") or "")


def table_output(data: dict, *, wide: bool = False) -> str:
    """``--output table|wide``: the error line, one row per item, or the object's headline keys."""
    from agent_runtime.vocabulary import emit_json

    if data.get("kind") == "error":
        err = data.get("error") or {}
        return f"{err.get('code')}: {err.get('message')}"
    if data.get("kind") == "list":
        items = list(data.get("items") or [])
        if not items:
            return f"no {data.get('item_kind', 'items')}"
        keys = list(items[0].keys()) if wide else [key for key in ("id", "title", "name", "state", "workspace_id", "realm_id", "updated_at") if key in items[0]]
        return "\n".join("  ".join(str(item.get(key, "")) for key in keys) for item in items)
    keys = [key for key in ("id", "title", "name", "state", "workspace_id", "realm_id", "updated_at") if key in data]
    return "  ".join(str(data.get(key, "")) for key in keys) if keys else emit_json(data)

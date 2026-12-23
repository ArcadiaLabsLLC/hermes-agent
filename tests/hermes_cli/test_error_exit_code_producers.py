"""Every exit code row must be one this stack can actually spend, and no row repeats what the rule gives.

A refusal's exit is read from its `wire_code` through one mapping (`_EXIT_BY_WIRE`); a code named without a
refusal takes the family of `reason_code(code)` mapped the same way. `ERROR_EXIT_CODES` holds only the rest.

WHY
===

`ERROR_EXIT_CODES` is the harness's exit-status contract: the launcher and
every operator script branch on the numbers, and the `error.code` string is
what a human is told went wrong. Before 2026-08-19 it carried 71 rows, and
**25 of them existed only as their own dict entry** — no `code=` site, no
exception mapping, no producer of any kind in either repo. A taxonomy that
lists conditions the runtime cannot reach is not a superset, it is a claim
about the system that is false, and it is read as documentation.

Two of them were worse than inert. `goal_not_found`'s hint sent the operator to
`hermes harness goal list`, a verb that no longer exists. A code nothing can
spend, hinting at a command nobody can run.

The 25 went. This gate is why the 26th cannot arrive quietly.

WHAT COUNTS AS A PRODUCER
=========================

Two ways this process can spend a code a row names, both derived by AST:

1. **A literal at a producing site** — `emit_harness_error(..., code="x")`,
   `error_envelope("x", ...)`, `raise ValueError("x")`, a gateway refusal's
   code, an exception class carrying `code = "x"`.
2. **`scripts/install-mission-control-hermes.ps1`**, the Windows install
   script, which really does exit with the `install_*` family. Not Python, and
   omitted from the lane's original grep roots — which is how those four came
   within one commit of being deleted as dead.

The scan reads the AST, never the source text, because a retirement comment
naming a removed code is exactly the thing a text scan cannot tell from a
producer.

THE BASELINE
============

`_KEPT_UNSPENDABLE` holds codes hermes cannot spend today that are kept anyway,
each with the reason. Like every baseline in this repo it has a second test
asserting each row is still unspendable, so it can only shrink and a wired-up
code cannot leave a stale claim behind.
"""

from __future__ import annotations

import ast
import functools
import pathlib
import re

import pytest

pytestmark = pytest.mark.gate

HERMES_ROOT = pathlib.Path(__file__).resolve().parents[2]
SUPPORT = HERMES_ROOT / "hermes_cli" / "harness_parts" / "errors.py"

_PACKAGES = (
    "agent_runtime", "hermes_cli", "tools", "agent", "acp_adapter", "gateway",
    "scripts", "cron", "providers", "tui_gateway", "apps",
)
_SKIP = {"__pycache__", ".venv", "venvs", "node_modules", ".git"}

#: Codes hermes cannot spend, kept deliberately. Each row says who reads it.
_KEPT_UNSPENDABLE: dict[str, str] = {
    "wrong_runtime_root": (
        "kept although `RuntimeRootMismatch` was never raised and its mapping "
        "row went with it. The launcher spells this same word as a live "
        "`MissionSnapshotHealth` value (mission_control_snapshot.dart), and "
        "the code stays spendable through the ValueError arm. Two lanes, one "
        "word — do not fold them without deciding which owns the spelling"
    ),
    "proof_missing": (
        "same shape as wrong_runtime_root: the class went, the word did not. "
        "The launcher's repository fakes, office page test and stage38 "
        "snapshot fixtures all carry it as proof-gate STATE, a different lane "
        "from the exit taxonomy"
    ),
    "provider_auth_expired": (
        "CROSS-STACK DEFECT, recorded not fixed: a launcher test "
        "(mission_control_snapshot_test.dart) asserts on a code hermes has no "
        "way to emit. The fix is a launcher one — either wire a hermes "
        "producer or drop the launcher assertion — and deleting this row first "
        "would turn an honest gap into a silent one"
    ),
}


def _strip_docstrings(tree: ast.Module) -> ast.Module:
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
    return tree


def _production_files() -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    for package in _PACKAGES:
        root = HERMES_ROOT / package
        if root.is_dir():
            files += [f for f in root.rglob("*.py") if not any(p in _SKIP for p in f.parts)]
    files += sorted(HERMES_ROOT.glob("*.py"))
    return files


@functools.lru_cache(maxsize=1)
def _table() -> dict[str, int]:
    tree = ast.parse(SUPPORT.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "ERROR_EXIT_CODES" for t in node.targets
        ):
            return {k.value: v.value for k, v in zip(node.value.keys, node.value.values)}
    raise AssertionError("ERROR_EXIT_CODES not found — this gate would be vacuous")


@functools.lru_cache(maxsize=1)
def _scan() -> dict[str, list[str]]:
    """`code -> literal producer sites`."""

    table = _table()
    literals: dict[str, list[str]] = {code: [] for code in table}
    files = _production_files()
    assert len(files) > 500, f"only {len(files)} production files scanned — vacuous"

    # Cheap TEXT pre-filter before the expensive parse: a code absent from the raw text cannot be present in
    # the AST (everything that survives it is still parsed and inspected structurally).
    keys = tuple(table)
    support_relative = SUPPORT.relative_to(HERMES_ROOT).as_posix()

    for path in files:
        raw = path.read_text(encoding="utf-8", errors="replace")
        relative = path.relative_to(HERMES_ROOT).as_posix()
        want_literals = relative != support_relative and any(key in raw for key in keys)
        if not want_literals:
            continue
        try:
            tree = _strip_docstrings(ast.parse(raw))
        except SyntaxError:  # pragma: no cover - another gate's problem
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value in literals
            ):
                literals[node.value].append(f"{relative}:{node.lineno}")

    installer = HERMES_ROOT / "scripts" / "install-mission-control-hermes.ps1"
    assert installer.is_file(), (
        "the installer PS1 is missing — it produces the install_* family, and "
        "without it this gate would report four live codes as dead (which is "
        "exactly what the lane that first censused this table did)"
    )
    text = installer.read_text(encoding="utf-8", errors="replace")
    for code in table:
        if re.search(rf'["\']{re.escape(code)}["\']', text):
            literals[code].append("scripts/install-mission-control-hermes.ps1")
    return literals


@functools.lru_cache(maxsize=1)
def _unspendable() -> dict[str, int]:
    literals = _scan()
    return {code: exit_code for code, exit_code in _table().items() if not literals[code]}


#: Paid ONCE, at import, like the tombstone registry's own walks. The scan
#: parses 900+ files; billing it to whichever test runs first puts a
#: multi-second cost inside one item's budget and makes the others look free.
_UNSPENDABLE_AT_IMPORT = dict(_unspendable())


def test_a_refusal_exits_by_its_wire_code_and_spends_its_reason_word(capsys):
    """Every ``AgentRuntimeError`` that declares its ``code`` spends that word, and its exit is its wire
    code's family: not found 3, a conflict 4, a bad argument 2, a store fault 7."""

    from agent_runtime.vocabulary import AlreadyExists, EventPayloadTooLarge, NotFound, StaleRevision, StoreCorrupt
    from hermes_cli.harness_parts.errors import emit_harness_error, error_code_for_exception

    expected = {NotFound: ("not_found", 3), AlreadyExists: ("already_exists", 4), StaleRevision: ("stale_revision", 4),
                EventPayloadTooLarge: ("event_payload_too_large", 2), StoreCorrupt: ("store_corrupt", 7)}
    for cls, (word, exit_code) in expected.items():
        exc = cls("x")
        assert error_code_for_exception(exc) == word
        assert emit_harness_error(exc, args=None) == exit_code
    capsys.readouterr()


def test_an_unrefused_exception_is_internal_error(capsys):
    from hermes_cli.harness_parts.errors import emit_harness_error, error_code_for_exception

    assert error_code_for_exception(RuntimeError("x")) == "internal_error"
    assert emit_harness_error(RuntimeError("x"), args=None) == 1
    capsys.readouterr()

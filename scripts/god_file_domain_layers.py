"""W0-G6's domain-layer arm: the runtime's packages only import DOWNWARD, late imports counted.

Plan: ``docs/agent-runtime-harness/planned/hermes-knots-and-layered-packages-2026-12-03.md``
§5.1 (the layer table) and §7 row 3; queue row
``RT-PKG-THE-RUNTIMES-PACKAGES-ONLY-IMPORT-DOWNWARD-COUNTING-LATE-IMPORTS``.

W0-G6's role arm (``models`` -> ``wiring``) orders the modules INSIDE a package. This arm orders
the packages: vocabulary (L0) < state (L1) < domains (L2) < read models (L3) < transport (L4) <
entry and wiring (L5), with the seam doors beside L2. Hermes's knot is in imports written inside
functions (plan §1: one 2,342-module cycle once they count), so the walk reads EVERY import
statement, module-level or function-body, except the ``if TYPE_CHECKING:`` branch (never run).

Who is checked: every fork production module (``god_file_probe.fork_production_files``: tracked,
not in the upstream manifest) under ``agent_runtime/``. A module the table names takes its row's
layer; every other runtime module is a domain (L2) until its domain package exists (plan §7 row 6).
L5 imports everything, so ``hermes_cli/harness_parts/`` is never an importer here; upstream files
are U0 and never importers (their fork lines are the seam arm's, plan §7 row 4).

What counts as upward: an import whose TARGET the table names at a higher rank (an unnamed runtime
module is no target: its layer is not ruled yet), plus the §4 rule that transport never imports
``agent_runtime.snapshot`` (a per-RPC read is a domain function, not a frame section).

The baseline is a count per ``importer path|target package`` in
``tests/fixtures/import_layers_grandfathered.json`` under ``domain_upward``. It only shrinks, and it
is EXACT: a new pair is NEW, a higher count GREW, and a lower count or a gone pair is STALE until the
same commit lowers its row (``python scripts/god_file_probe.py --write-fixtures`` does that).
"""

from __future__ import annotations

import ast
from typing import Iterable, Iterator

RUNTIME = "agent_runtime."
RUNTIME_ROOT = "agent_runtime/"
#: The fixture key this arm's baseline lives under.
FIXTURE_KEY = "domain_upward"

#: Plan §5.1, lowest first: ``(layer, rank, the runtime's first path segments it names)``. Only
#: the names the ruled table writes: a flat sibling such as ``serve_starter``, ``snapshot_worker`` or
#: ``stream_gap_receipt`` is a domain (L2) until plan §7 row 6 gives it a home, never guessed by prefix.
RUNTIME_LAYERS: tuple[tuple[str, int, tuple[str, ...]], ...] = (
    ("L0 vocabulary", 0, ("paths", "serde", "events")),
    ("L1 state", 1, (
        "store", "config", "work_store", "board_store", "office_store", "dispatch_store", "persona_assignments",
    )),
    ("L-seam seam doors", 2, ("seams",)),
    ("L3 read models", 3, ("snapshot", "core_cache", "state_patches", "stream")),
    ("L4 transport", 4, ("serve_rpc", "serve_socket", "serve_registry", "gateway_peers", "pair_call", "reverse_lane")),
)
DOMAIN = ("L2 domains", 2)
#: L5 outside the runtime: the serve process, the harness CLI verbs and the harness plugin.
ENTRY = ("L5 entry and wiring", 5)
ENTRY_PACKAGES = ("hermes_cli.harness_parts", "hermes_cli.harness", "plugins.eternia-harness")
#: Plan §4: "The RPC handler never imports ``agent_runtime.snapshot``" — upward in spirit though
#: the read model ranks below transport.
TRANSPORT_NEVER_IMPORTS = "agent_runtime.snapshot"


def _segment(dotted: str) -> str | None:
    """The runtime's first path segment of a dotted module, or None outside the runtime."""
    if not dotted.startswith(RUNTIME):
        return None
    return dotted[len(RUNTIME):].split(".", 1)[0] or None


def entry_package(dotted: str) -> str | None:
    """The L5 package a dotted module sits in, or None."""
    return next((p for p in ENTRY_PACKAGES if dotted == p or dotted.startswith(p + ".")), None)


def named_layer(dotted: str) -> tuple[str, int, str] | None:
    """``(layer, rank, package)`` for a module the table NAMES, or None (unnamed, or not ours)."""
    package = entry_package(dotted)
    if package:
        return (*ENTRY, package)
    segment = _segment(dotted)
    if segment is None:
        return None
    for layer, rank, patterns in RUNTIME_LAYERS:
        if segment in patterns:
            return layer, rank, RUNTIME + segment
    return None


def importer_layer(dotted: str) -> tuple[str, int, str] | None:
    """The layer a runtime module is checked AT: its named row, else a domain (L2)."""
    segment = _segment(dotted)
    if segment is None:
        return None
    return named_layer(dotted) or (*DOMAIN, RUNTIME + segment)


def _is_type_checking(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _held_statements(node: ast.AST) -> Iterator[ast.AST]:
    """The statement-holding children of ``node``, the ``if TYPE_CHECKING:`` body left out."""
    if isinstance(node, ast.If) and _is_type_checking(node.test):
        yield from node.orelse
        return
    yield from (c for c in ast.iter_child_nodes(node) if isinstance(c, (ast.stmt, ast.excepthandler, ast.match_case)))


def run_imports(path: str, tree: ast.Module, resolve) -> Iterator[tuple[str, int]]:
    """``(dotted target, line)`` for every import that can RUN: module-level and function-body
    alike, ``TYPE_CHECKING`` excluded. ``resolve(path, node)`` resolves a relative ``from``."""
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Import):
            yield from ((alias.name, node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve(path, node)
            yield from ((f"{base}.{alias.name}", node.lineno) for alias in node.names)
        stack.extend(_held_statements(node))


def upward(source: tuple[str, int, str], target: str) -> str | None:
    """The target package when ``source``'s import of ``target`` reaches up, else None."""
    hit = named_layer(target)
    if hit is None or hit[2] == source[2]:
        return None
    if hit[1] > source[1]:
        return hit[2]
    if source[1] == 4 and hit[2] == TRANSPORT_NEVER_IMPORTS:
        return hit[2]
    return None


def census(files: Iterable[str], tree_of, module_name, resolve) -> dict[str, list[int]]:
    """``{"importer path|target package": [lines]}`` for every upward site in ``files``."""
    found: dict[str, list[int]] = {}
    for path in files:
        if not path.startswith(RUNTIME_ROOT):
            continue
        source = importer_layer(module_name(path))
        tree = tree_of(path)
        if source is None or tree is None:
            continue
        for target, line in run_imports(path, tree, resolve):
            package = upward(source, target)
            if package:
                found.setdefault(f"{path}|{package}", []).append(line)
    return {key: sorted(lines) for key, lines in sorted(found.items())}


def compare(live: dict[str, int], fixture: dict[str, int]) -> tuple[list[str], list[str], list[str]]:
    """``(new, grew, stale)``; EXACT, so a fallen count is stale until its row is lowered."""
    new = sorted(k for k in live if k not in fixture)
    grew = sorted(f"{k}: {fixture[k]} -> {live[k]}" for k in live if k in fixture and live[k] > fixture[k])
    stale = sorted(
        f"{k}: {fixture[k]} -> {live.get(k, 0)}" for k in fixture if live.get(k, 0) < fixture[k]
    )
    return new, grew, stale


def counts(sites: dict[str, list[int]]) -> dict[str, int]:
    return {key: len(lines) for key, lines in sites.items()}


def kinds(sites: dict[str, int], module_name) -> dict[str, int]:
    """The baseline summed per ``importer layer -> target package`` (what a hand-back reports)."""
    out: dict[str, int] = {}
    for key, count in sites.items():
        path, package = key.split("|", 1)
        source = importer_layer(module_name(path))
        label = f"{source[0] if source else '?'} -> {package}"
        out[label] = out.get(label, 0) + count
    return dict(sorted(out.items()))


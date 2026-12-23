"""W0-G6's domain-layer arm: the fork's features only import DOWNWARD, late imports counted.

Rows ``RT-PKG-THE-RUNTIMES-PACKAGES-ONLY-IMPORT-DOWNWARD-COUNTING-LATE-IMPORTS`` (the arm) and
``RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM`` (one source
of layers). A module's layer is its feature's layer in the fork feature map's hand-written source,
``docs/agent-runtime-harness/reference/fork-features.yaml`` (a part has its feature's): L0 vocabulary < L1
state < L2 domains < L3 read models < L4 transport < L5 entry and wiring. The map draws the same edges
(``scripts/fork_feature_map.py``, "Feature dependencies"), so the drawing and the gate cannot disagree.

Hermes's knot is in imports written inside functions (plan
``planned/hermes-knots-and-layered-packages-2026-12-03.md`` §1), so the walk reads EVERY import statement,
module-level or function-body, except the ``if TYPE_CHECKING:`` branch (never run).

What counts as upward: an import from a file of feature A that resolves to a file of another feature B
whose layer ranks higher, plus the plan's §4 rule that transport (L4) never imports the ``snapshot``
feature (a per-RPC read is a domain function, not a frame section). An edge between two features of one
layer is not upward; the map lists the cycles such edges close.

The baseline is a count per ``importer feature|target feature`` in
``tests/fixtures/import_layers_grandfathered.json`` under ``domain_upward``. It only shrinks, and it is
EXACT: a new pair is NEW, a higher count GREW, and a lower count or a gone pair is STALE until the same
commit lowers its row (``python scripts/god_file_probe.py --write-fixtures`` does that).

The re-baseline of 2026-12-11. Until then the arm read the plan's §5.1 package table, checked only
``agent_runtime/`` importers and skipped any target the table did not name: 198 sites in 68
``importer path|target package`` pairs. Keyed to feature layers it sees every fork file and every target,
so the count rose once (the hand-back of lane w1127m-hmdeps1 gives the numbers). Owner 2026-12-11, asked
whether the larger total may become the baseline: "Yes, switch it". It is a one-time re-baseline because
the gate starts counting edges it never saw, not a raised ceiling; from here the count only falls.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Callable, Iterable, Iterator, Mapping

#: The fixture key this arm's baseline lives under.
FIXTURE_KEY = "domain_upward"
#: The feature map's layers, lowest first.
LAYERS = ("L0", "L1", "L2", "L3", "L4", "L5")
#: Plan §4: "The RPC handler never imports ``agent_runtime.snapshot``": ``(importer layer, target feature)``,
#: upward in spirit though the read model ranks below transport.
NEVER = (("L4", "snapshot"),)

#: One import site: the importing file and the line.
Site = tuple[str, int]


@dataclass(frozen=True)
class Home:
    """Where a mapped file belongs: its feature and that feature's layer."""

    feature: str
    layer: str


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


def _file_of_deepest_module(dotted: str, index: Mapping[str, str]) -> str | None:
    """The file of the deepest module ``dotted`` names (``from pkg import name`` names ``pkg``)."""
    parts = dotted.split(".")
    for n in range(len(parts), 0, -1):
        hit = index.get(".".join(parts[:n]))
        if hit:
            return hit
    return None


def feature_edges(
    homes: Mapping[str, Home], tree_of: Callable[[str], ast.Module | None], module_name, resolve
) -> dict[tuple[str, str], list[Site]]:
    """:func:`edges_from` over the files' parses."""
    return edges_from(homes, imports_in(tree_of, resolve), module_name)


def imports_in(tree_of: Callable[[str], ast.Module | None], resolve) -> Callable[[str], Iterable[tuple[str, int]]]:
    """``path -> its imports that can run``, from the files' parses."""
    def imports_of(path: str) -> Iterable[tuple[str, int]]:
        tree = tree_of(path)
        return () if tree is None else run_imports(path, tree, resolve)

    return imports_of


def edges_from(
    homes: Mapping[str, Home], imports_of: Callable[[str], Iterable[tuple[str, int]]], module_name
) -> dict[tuple[str, str], list[Site]]:
    """``{(importer feature, target feature): [sites]}`` for every import between two features' files."""
    index = {module_name(p): p for p in homes if p.endswith(".py")}
    out: dict[tuple[str, str], list[Site]] = {}
    for path in sorted(index.values()):
        source = homes[path].feature
        for dotted, line in imports_of(path):
            target = _file_of_deepest_module(dotted, index)
            if target is None or homes[target].feature == source:
                continue
            out.setdefault((source, homes[target].feature), []).append((path, line))
    return {pair: sorted(sites) for pair, sites in sorted(out.items())}


def is_upward(source: str, target: str, layers: Mapping[str, str]) -> bool:
    """Whether feature ``source`` importing feature ``target`` reaches up (or breaks the §4 rule)."""
    if source == target:
        return False
    # MUTATION: compare with >= and test_fork_import_layers's
    # test_the_domain_arm_flags_an_upward_feature_edge_and_a_new_one_fails reddens (a same-layer edge is flagged).
    if LAYERS.index(layers[target]) > LAYERS.index(layers[source]):
        return True
    return (layers[source], target) in NEVER


def census(edges: Mapping[tuple[str, str], list[Site]], layers: Mapping[str, str]) -> dict[str, list[Site]]:
    """``{"importer feature|target feature": [sites]}`` for every upward edge."""
    return {f"{a}|{b}": sites for (a, b), sites in edges.items() if is_upward(a, b, layers)}


def compare(live: dict[str, int], fixture: dict[str, int]) -> tuple[list[str], list[str], list[str]]:
    """``(new, grew, stale)``; EXACT, so a fallen count is stale until its row is lowered."""
    new = sorted(k for k in live if k not in fixture)
    grew = sorted(f"{k}: {fixture[k]} -> {live[k]}" for k in live if k in fixture and live[k] > fixture[k])
    stale = sorted(
        f"{k}: {fixture[k]} -> {live.get(k, 0)}" for k in fixture if live.get(k, 0) < fixture[k]
    )
    return new, grew, stale


def counts(sites: Mapping[str, Iterable[Site]]) -> dict[str, int]:
    return {key: len(list(found)) for key, found in sites.items()}

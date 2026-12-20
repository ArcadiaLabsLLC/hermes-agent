"""W0-G6's inner-cycle arm: no new import cycle between one feature's own modules, at any package depth.

Row ``RT-PKG-A-NEW-IMPORT-CYCLE-BETWEEN-A-FEATURES-OWN-MODULES-IS-CAUGHT`` (task
``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``; owner 2026-12-20: "make sure the tangle can't grow back; even within the
modules there should be no tangle"). The feature arms count edges BETWEEN features; this one looks inside them.

Every package with an ``__init__.py`` that holds a mapped fork file is a scope, at every depth. A scope's modules are
its direct ``.py`` children (its own ``__init__.py`` among them: the door) and its direct sub-folders, each one module
behind its own door. An edge is an import from one module's file to another module's file of the SAME feature (an edge
between two features is the order and sideways arms'); the walk is the domain arm's
(``god_file_domain_layers.run_imports``: module-level and function-body imports, ``TYPE_CHECKING`` left out; the
2026-12-20 scan found only 7 of 37 inner cycles survive without the late imports). An import of the scope's OWN door
from inside it is resolved to the module that owns the name, through the door's re-exports (a ``from .x import name``
in the door, or its ``_LAZY_EXPORTS`` table, read at runtime as ``god_file_door_only.published_names`` reads
``__all__``); only an unresolved name stays an edge into ``__init__.py``. A lazy table entry is an edge from the door to
the module it names (it runs on first access). Each import site of an edge whose two modules sit in one strongly
connected group (``fork_feature_deps.strong_components``, per scope and feature) is counted under
``"<package path>|<module a>|<module b>"``.

The baseline is that count in ``tests/fixtures/import_layers_grandfathered.json`` under ``inner_cycles``, EXACT and
shrink-only as the domain arm's is (``god_file_domain_layers.compare``): an edge that closes or joins a cycle is NEW,
a higher count GREW, a lower count or a broken cycle STALE until the same commit lowers its row
(``python scripts/god_file_probe.py --write-fixtures``). Baselined 2026-12-20 at the day's numbers when the arm was
added: a new check, not a raised one. A feature that keeps growing inner cycles is split into modules with clean doors.
"""

from __future__ import annotations

import ast
from typing import Callable, Iterable, Mapping

try:  # imported as ``scripts.god_file_inner_cycles`` (the gates)
    from scripts.fork_feature_deps import strong_components
    from scripts.god_file_domain_layers import Home, Site, _file_of_deepest_module, run_imports
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    from fork_feature_deps import strong_components
    from god_file_domain_layers import Home, Site, _file_of_deepest_module, run_imports

#: The fixture key this arm's baseline lives under.
FIXTURE_KEY = "inner_cycles"
DOOR = "__init__.py"


def packages(files: Iterable[str], is_file: Callable[[str], bool]) -> frozenset[str]:
    """Every folder above a mapped file that holds an ``__init__.py`` (``is_file`` asks the tree)."""
    out: set[str] = set()
    for path in files:
        parts = path.split("/")[:-1]
        for n in range(1, len(parts) + 1):
            folder = "/".join(parts[:n])
            if folder not in out and is_file(f"{folder}/{DOOR}"):
                out.add(folder)
    return frozenset(out)


def module_of(scope: str, path: str) -> str | None:
    """The module of ``scope`` that holds ``path``: a direct child file, or ``<folder>/`` for anything deeper."""
    if not path.startswith(scope + "/"):
        return None
    rel = path[len(scope) + 1:]
    return rel.split("/", 1)[0] + "/" if "/" in rel else rel


def door_owners(
    door: str, tree: ast.Module | None, lazy: Mapping[str, str], module_name, resolve, index: Mapping[str, str]
) -> dict[str, tuple[str, int]]:
    """``{name: (file owning it, line)}`` for the names door file ``door`` re-exports: its ``from`` imports and its
    ``lazy`` table (``name -> "module[:attr]"``, line from the literal where the door spells one)."""
    out: dict[str, tuple[str, int]] = {}
    lines: dict[str, int] = {}
    for node in ast.walk(tree) if tree is not None else ():
        if isinstance(node, ast.ImportFrom):
            base = resolve(door, node)
            for alias in node.names:
                owner = _file_of_deepest_module(f"{base}.{alias.name}", index)
                if owner and owner != door:
                    out[alias.asname or alias.name] = (owner, node.lineno)
        elif isinstance(node, ast.Dict):
            lines.update((k.value, k.lineno) for k in node.keys
                         if isinstance(k, ast.Constant) and isinstance(k.value, str))
    package = module_name(door)
    for name, target in lazy.items():
        dotted = target.split(":", 1)[0]
        owner = _file_of_deepest_module(package + dotted if dotted.startswith(".") else dotted, index)
        if owner and owner != door:
            out[name] = (owner, lines.get(name, 1))
    return out


def _edges(
    homes: Mapping[str, Home], scopes: frozenset[str], tree_of, module_name, resolve, owners, lazy_runs
) -> dict[tuple[str, str], dict[tuple[str, str], list[Site]]]:
    """``{(scope, feature): {(module a, module b): [sites]}}`` for every same-feature import between two modules."""
    index = {module_name(p): p for p in homes if p.endswith(".py")}
    out: dict[tuple[str, str], dict[tuple[str, str], list[Site]]] = {}

    def add(scope: str, source: str, target: str, site: Site) -> None:
        a, b = module_of(scope, source), module_of(scope, target)
        if a and b and a != b and homes[source].feature == homes[target].feature:
            out.setdefault((scope, homes[source].feature), {}).setdefault((a, b), []).append(site)

    for path in sorted(index.values()):
        tree = tree_of(path)
        if tree is None:
            continue
        mine = [s for s in scopes if path.startswith(s + "/")]
        for dotted, line in run_imports(path, tree, resolve):
            target = _file_of_deepest_module(dotted, index)
            if target is None:
                continue
            for scope in mine:
                hit = target
                door = f"{scope}/{DOOR}"
                if target == door and path != door:
                    name = dotted[len(module_name(door)) + 1:].split(".", 1)[0]
                    # MUTATION: skip this resolution and test_the_inner_arm_counts_a_cycle_through_its_own_door reddens
                    # (the door import stays an edge into __init__.py and closes no cycle with the module it names).
                    hit = owners.get(door, {}).get(name, (target, 0))[0]
                add(scope, path, hit, (path, line))
    for door, runs in lazy_runs.items():
        for target, line in runs:
            add(door.rsplit("/", 1)[0], door, target, (door, line))
    return out


def census(
    homes: Mapping[str, Home], scopes: frozenset[str], tree_of: Callable[[str], ast.Module | None], module_name,
    resolve, lazy: Mapping[str, Mapping[str, str]],
) -> dict[str, list[Site]]:
    """``{"package|module a|module b": [sites]}`` for every edge inside an import cycle of one feature's modules
    (``lazy``: door module -> its ``_LAZY_EXPORTS`` table)."""
    index = {module_name(p): p for p in homes if p.endswith(".py")}
    owners: dict[str, dict[str, tuple[str, int]]] = {}
    lazy_runs: dict[str, list[tuple[str, int]]] = {}
    for scope in scopes:
        door = f"{scope}/{DOOR}"
        if door in homes:
            table = lazy.get(module_name(door), {})
            owners[door] = door_owners(door, tree_of(door), table, module_name, resolve, index)
            lazy_runs[door] = [owners[door][name] for name in sorted(table) if name in owners[door]]
    out: dict[str, list[Site]] = {}
    walked = _edges(homes, scopes, tree_of, module_name, resolve, owners, lazy_runs)
    for (scope, _feature), edges in sorted(walked.items()):
        nodes = sorted({m for pair in edges for m in pair})
        for group in strong_components(nodes, edges):
            for (a, b), sites in edges.items():
                # MUTATION: count every edge of a module in a group (``a in group or b in group``) and
                # test_the_inner_arm_counts_a_cycle_through_its_own_door reddens (the one-way edge is counted).
                if a in group and b in group:
                    out.setdefault(f"{scope}|{a}|{b}", []).extend(sites)
    return {key: sorted(sites) for key, sites in sorted(out.items())}

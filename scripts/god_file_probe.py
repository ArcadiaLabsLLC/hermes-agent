#!/usr/bin/env python3
"""The god-file program's one instrument, and the census every Wave 0 gate reads.

Plan: ``docs/agent-runtime-harness/archive/god-file-program-2026-09-24.md``
(§0.1, §2.4, Appendix A) and ``downstream-god-file-refactor.md`` §2 Wave 0.

The POPULATION is enumerated from the tree, never typed: a file is FORK
PRODUCTION iff git tracks it, it is not in the committed upstream manifest
(``tests/fixtures/upstream_manifest.txt``, the same fence ``[up-fp]`` reads, so
CI needs no ``upstream`` remote), it ends in ``.py``, and it is not a test —
``tests/`` is excluded except ``tests/_downstream/`` (fork code by the
program's scope rule) — nor under ``docs/``.

Every arm below is a pure function of that population, and each gate under
``tests/tooling/`` holds one arm to its grandfathered fixture:

  size       W0-G1  files over 800 CODE lines (non-blank, not ``#``-led;
                    docstrings count — ruling Q1)
  ladders    W0-G5  routing ladders on a string / an ``isinstance`` subject,
                    and compares against the members of a declared vocabulary
                    IN REACH (the declaring module and its importers)
  floor      W0-G7  functions over 150 lines or nested deeper than 4
  duplicates W0-G3  byte-identical bodies (alpha-renamed) and private helper
                    NAME collisions across modules
  layers     W0-G6  undeclared ``__layer__`` modules, parts importing the harness entry,
                    ``_private`` upstream imports, upward runtime imports (``god_file_domain_layers``),
                    reaches past a door (``god_file_door_only``), same-layer cycle edges
                    (``god_file_sideways_cycles``)

Grandfathered fixtures only SHRINK: a site not in its fixture is NEW (red), a
listed site whose number rose GREW (red), a listed site that no longer violates
is STALE (red until its row is deleted); a number that fell but still violates
is legal and ``--write-fixtures`` lowers it.

  python scripts/god_file_probe.py                    # the §0.2 table (over 800 raw)
  python scripts/god_file_probe.py --min-lines 0 --counter code
  python scripts/god_file_probe.py --detail agent_runtime/store.py
  python scripts/god_file_probe.py --check            # every arm vs its fixture; exit 1 on drift
  python scripts/god_file_probe.py --write-fixtures   # lower fixtures; refuses NEW/GREW
  python scripts/god_file_probe.py --write-fixtures --bootstrap   # Wave 0 only
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache, cache
from pathlib import Path
from typing import Callable, Iterable, Iterator

try:  # imported as ``scripts.god_file_probe`` (the gates)
    from scripts import census_pool as _pool
    from scripts import god_file_chunks as _chunks
    from scripts import god_file_domain_layers as _domain
    from scripts import god_file_door_only as _door_only
    from scripts import god_file_scope as _scope
    from scripts import god_file_sideways_cycles as _sideways
    from scripts import god_file_door_operations as _operations
    from scripts import god_file_update_door as _update_door
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    import census_pool as _pool
    import god_file_chunks as _chunks
    import god_file_domain_layers as _domain
    import god_file_door_only as _door_only
    import god_file_scope as _scope
    import god_file_sideways_cycles as _sideways
    import god_file_door_operations as _operations
    import god_file_update_door as _update_door

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tests" / "fixtures" / "upstream_manifest.txt"
FIXTURES = ROOT / "tests" / "fixtures"

CEILING_CODE_LINES = 800
MAX_FUNCTION_LINES = 150
MAX_NESTING = 4
#: Rule 16's layers, lowest first. A module may import its own layer or lower.
LAYERS = ("models", "policy", "stores", "lanes", "wiring")
#: The trees W0-G6 walks (every module must declare its layer, or be grandfathered);
#: :func:`layered_roots` adds every fork-only tree it DISCOVERS under
#: ``FORK_ONLY_PARENTS`` (``agent_runtime/agents/characters/charsheet/``, ``agent_runtime/running_work/dispatch/agent_chat_dispatch/`` …).
LAYERED_ROOTS = ("agent_runtime/", "hermes_cli/harness_parts/", "plugins/eternia-harness/")
FORK_ONLY_PARENTS = ("agent/", "tools/")
#: Q31 (ruled 2026-09-24, landed by lane B5): under these parents only PACKAGES are
#: walked — a package the program creates is born declared, while the flat scripts
#: and conftests stay outside until their own lane opens them.
PACKAGE_PARENTS = ("scripts/", "tests/_downstream/")
HARNESS_PARTS = "hermes_cli/harness_parts/"
#: The `hermes harness` entry: the one part no other part imports (the plugin setup reaches it).
HARNESS_ENTRY = "hermes_cli.harness_parts.entry"
HARNESS_ENTRY_PATH = HARNESS_PARTS + "entry.py"

SIZE_FIXTURE = FIXTURES / "size_ceiling_grandfathered.json"
LADDER_FIXTURE = FIXTURES / "ladder_routing_grandfathered.json"
FLOOR_FIXTURE = FIXTURES / "legibility_grandfathered.json"
DUPLICATE_FIXTURE = FIXTURES / "duplicate_bodies_grandfathered.json"
LAYER_FIXTURE = FIXTURES / "import_layers_grandfathered.json"

_CONTROL = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)
_CONTROL = (*_CONTROL, ast.TryStar)
_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


# ── population ──────────────────────────────────────────────────────────────


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


@cache
def upstream_paths(manifest: Path = MANIFEST) -> frozenset[str]:
    """Every path upstream owns (the manifest, minus its ``# base`` header)."""
    lines = manifest.read_text(encoding="utf-8-sig").splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#"))


def is_fork_production(path: str) -> bool:
    if not path.endswith(".py") or path.startswith("docs/"):
        return False
    return not path.startswith("tests/") or path.startswith("tests/_downstream/")


@cache
def fork_production_files(root: Path = ROOT, manifest: Path = MANIFEST) -> tuple[str, ...]:
    """The population, from ``git ls-files`` minus the upstream manifest."""
    upstream = upstream_paths(manifest)
    tracked = _git(root, "ls-files", "-z", "--", "*.py").split("\0")
    return tuple(
        sorted(p for p in tracked if p and p not in upstream and is_fork_production(p) and (root / p).is_file())
    )


_source = _scope.source
_tree = _scope.tree


def raw_lines(source: str) -> int:
    return len(source.splitlines())


def code_lines(source: str) -> int:
    """The §0.1 counter: non-blank, not ``#``-led (docstrings count)."""
    return sum(1 for line in source.splitlines() if line.strip() and not line.strip().startswith("#"))


# ── function units ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Unit:
    path: str
    qualname: str
    node: ast.FunctionDef | ast.AsyncFunctionDef
    module_level: bool

    @property
    def lines(self) -> int:
        return (self.node.end_lineno or self.node.lineno) - self.node.lineno + 1


def iter_units(path: str, tree: ast.Module) -> Iterator[Unit]:
    """Every function, method and nested function, with a dotted qualname."""

    def walk(body: list[ast.stmt], prefix: str, module_level: bool) -> Iterator[Unit]:
        for node in body:
            if isinstance(node, _FUNCS):
                name = f"{prefix}{node.name}"
                yield Unit(path, name, node, module_level)
                yield from walk(node.body, f"{name}.", False)
            elif isinstance(node, ast.ClassDef):
                yield from walk(node.body, f"{prefix}{node.name}.", False)
            else:
                for child in _child_bodies(node):
                    yield from walk(child, prefix, module_level)

    yield from walk(tree.body, "", True)


def _child_bodies(node: ast.AST) -> Iterator[list[ast.stmt]]:
    for field in ("body", "orelse", "finalbody"):
        value = getattr(node, field, None)
        if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
            yield value
    for handler in getattr(node, "handlers", []) or []:
        yield handler.body
    for case in getattr(node, "cases", []) or []:
        yield case.body


def nesting_depth(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Deepest control-block nesting inside one function (nested defs are their own unit).

    ``elif`` is not nesting: an ``If`` that is its parent's sole ``orelse`` sits
    at the parent's depth.
    """

    def depth(body: list[ast.stmt], level: int) -> int:
        deepest = level
        for stmt in body:
            if isinstance(stmt, (*_FUNCS, ast.ClassDef)) or not isinstance(stmt, _CONTROL):
                continue
            inner = level + 1
            deepest = max(deepest, inner)
            if isinstance(stmt, ast.If):
                deepest = max(deepest, depth(stmt.body, inner))
                if len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], ast.If):
                    deepest = max(deepest, depth(stmt.orelse, level))
                else:
                    deepest = max(deepest, depth(stmt.orelse, inner))
            else:
                for child in _child_bodies(stmt):
                    deepest = max(deepest, depth(child, inner))
        return deepest

    return depth(node.body, 0)


# ── Appendix A: the §0.2 table ──────────────────────────────────────────────


_is_str = _scope.is_str
_is_str_collection = _scope.is_str_collection


def routed(test: ast.AST) -> bool:
    for node in ast.walk(test):
        if isinstance(node, ast.Compare) and any(_is_str(c) or _is_str_collection(c) for c in node.comparators):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "isinstance":
            return True
    return False


def chains(tree: ast.AST) -> list[tuple[int, int, bool]]:
    """If-chains of >= 3 arms: ``(line, arms, routed)`` (Appendix A, verbatim semantics)."""
    orelse = {id(o) for n in ast.walk(tree) if isinstance(n, ast.If) for o in n.orelse if isinstance(o, ast.If)}
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and id(node) not in orelse:
            arms, is_routed, cur = 1, routed(node.test), node
            while len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
                cur = cur.orelse[0]
                arms += 1
                is_routed = is_routed or routed(cur.test)
            arms += bool(cur.orelse)
            if arms >= 3:
                out.append((node.lineno, arms, is_routed))
    return out


def file_row(root: Path, path: str) -> dict:
    source = _source(root, path)
    tree = _tree(root, path)
    row = {"path": path, "raw": raw_lines(source), "code": code_lines(source)}
    if tree is None:
        return row | {"defs": 0, "longest": ("<syntax error>", 0), "chains": 0, "routed": 0, "str_eq": 0, "isinstance": 0}
    top = [n for n in tree.body if isinstance(n, (*_FUNCS, ast.ClassDef))]
    units = list(iter_units(path, tree))
    longest = max(((u.qualname, u.lines) for u in units), key=lambda t: t[1], default=("-", 0))
    found = chains(tree)
    str_eq = sum(
        1
        for n in ast.walk(tree)
        if isinstance(n, ast.Compare) and any(_is_str(c) for c in n.comparators)
    )
    isinst = sum(
        1 for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "isinstance"
    )
    return row | {
        "defs": len(top),
        "longest": longest,
        "chains": len(found),
        "routed": sum(1 for _, _, r in found if r),
        "str_eq": str_eq,
        "isinstance": isinst,
    }


# ── W0-G1: the size ceiling ─────────────────────────────────────────────────


def size_census(root: Path = ROOT) -> dict[str, int]:
    """``{path: code lines}`` for every fork production file over the ceiling."""
    out = {}
    for path in fork_production_files(root):
        count = code_lines(_source(root, path))
        if count > CEILING_CODE_LINES:
            out[path] = count
    return out


def size_ledger_line(root: Path = ROOT) -> str:
    census = size_census(root)
    raw_over = sum(1 for p in fork_production_files(root) if raw_lines(_source(root, p)) > CEILING_CODE_LINES)
    return (
        f"[ds-size] units={len(census)} total={sum(census.values())} ceiling={CEILING_CODE_LINES} "
        f"counter=code (raw-over={raw_over}, not bound — ruling Q1)"
    )


# ── W0-G5: ladder routing ───────────────────────────────────────────────────
#
# What a file BINDS — the names it holds to strings and Enums, own and imported,
# re-exports followed — is ``scripts/god_file_scope.py`` (split out for the size
# ceiling). Which vocabularies are in its reach is :func:`visible_vocabularies`.


def _subject(node: ast.AST) -> str | None:
    if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)):
        return ast.unparse(node)
    return None


def _literal(node: ast.AST) -> bool:
    """The Wave 0 comparator: a string constant, or a collection holding one."""
    return _is_str(node) or _is_str_collection(node)


def _is_membership_compare(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.In, ast.NotIn))
    )


def _string_subjects(test: ast.AST, strlike: Callable[[ast.AST], bool] = _literal) -> set[str]:
    """Names a test compares against a string (either side, ==/!=/in/not in).

    ``strlike`` is what counts as "a string": a literal by default; in the census
    :meth:`god_file_scope.FileScope.strlike` — a literal, a NAME bound to one, or
    an Enum member — so a ladder spelled over named constants is still a ladder.
    """
    subjects = set()
    for node in ast.walk(test):
        if not _is_membership_compare(node):
            continue
        left, right = node.left, node.comparators[0]
        if strlike(right) and not strlike(left):
            name = _subject(left)
        elif strlike(left) and not strlike(right) and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
            name = _subject(right)
        else:
            name = None
        if name:
            subjects.add(name)
    return subjects


def _isinstance_subjects(test: ast.AST) -> set[str]:
    subjects = set()
    for node in ast.walk(test):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "isinstance"
            and node.args
        ):
            name = _subject(node.args[0])
            if name:
                subjects.add(name)
    return subjects


def _chain(node: ast.If) -> tuple[list[ast.expr], list[list[ast.stmt]]]:
    """An if-chain's tests and every arm body (the trailing ``else`` included)."""
    tests, bodies, cur = [node.test], [node.body], node
    while len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
        cur = cur.orelse[0]
        tests.append(cur.test)
        bodies.append(cur.body)
    if cur.orelse:
        bodies.append(cur.orelse)
    return tests, bodies


def _ladders_in(
    body: list[ast.stmt], strlike: Callable[[ast.AST], bool] = _literal
) -> Iterator[tuple[str, str, int]]:
    """``(kind, subject, arms)`` for every ladder whose arms are siblings in ``body``.

    Arms are counted across sibling ``If`` statements (return-terminated guards)
    AND down each one's ``elif`` chain, so a ladder is found whichever way it is
    spelled. Recurses into every nested body except nested function/class defs
    (those are their own units).
    """
    counts: dict[tuple[str, str], int] = defaultdict(int)
    nested: list[list[ast.stmt]] = []
    for stmt in body:
        if not isinstance(stmt, _CONTROL):  # a nested def is its own unit; a simple statement has no arms
            continue
        if not isinstance(stmt, ast.If):
            nested.extend(_child_bodies(stmt))
            continue
        tests, bodies = _chain(stmt)
        for test in tests:
            for name in _string_subjects(test, strlike):
                counts[("ladder", name)] += 1
            for name in _isinstance_subjects(test):
                counts[("isinstance", name)] += 1
        nested.extend(bodies)
    for (kind, name), arms in counts.items():
        if arms >= 3:
            yield kind, name, arms
    for child in nested:
        yield from _ladders_in(child, strlike)


_vocabulary_strings = _scope.vocabulary_strings
_final_strings = _scope.final_strings
_enum_strings = _scope.enum_strings


def vocabulary(root: Path = ROOT) -> frozenset[str]:
    """The union of every fork vocabulary, enumerated from its declarations."""
    words: set[str] = set()
    for part in _pool.map_chunks(_chunks.vocabulary_chunk, fork_production_files(root), root):
        words |= part
    return frozenset(w for w in words if w)




def visible_vocabularies(root: Path = ROOT) -> dict[str, frozenset[str]]:
    """``{path: words}`` in reach of each fork production module — :func:`god_file_scope.visible_vocabularies`."""
    return _scope.visible_vocabularies(root, fork_production_files(root))


def _compared_elements(node: ast.AST) -> Iterator[ast.AST]:
    """Every operand of an ==/!=/in compare under ``node``, collections unpacked."""
    for child in ast.walk(node):
        if _is_membership_compare(child):
            for side in (child.left, *child.comparators):
                yield from side.elts if isinstance(side, (ast.Tuple, ast.Set, ast.List)) else (side,)


def _respelled_word(elt: ast.AST, words: frozenset[str], scope: _scope.FileScope | None) -> str | None:
    """The in-reach vocabulary word ``elt`` re-spells, or None.

    A literal counts when its word is in ``words``. So does a NAME the file binds
    to that word ITSELF (``_RUNNING = "running"`` beside an import of the
    declaring module) — the name-compare dodge is the same re-spelling — unless
    the file declares the word (a table reading its own vocabulary by name).
    """
    if _is_str(elt):
        return elt.value if elt.value in words else None
    alias = scope.local_alias(elt) if scope is not None else None
    if alias is None or alias[0] not in words or alias[0] in scope.declares:
        return None
    return alias[0]


def _vocab_compares(node: ast.AST, words: frozenset[str], scope: _scope.FileScope | None = None) -> Iterator[str]:
    for elt in _compared_elements(node):
        word = _respelled_word(elt, words, scope)
        if word is not None:
            yield word


def _own_statements(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[ast.AST]:
    """A function's statements, excluding nested defs (they are their own unit)."""
    stack: list[ast.AST] = list(node.body)
    while stack:
        current = stack.pop()
        if isinstance(current, (*_FUNCS, ast.ClassDef)):
            continue
        yield current
        stack.extend(
            c for c in ast.iter_child_nodes(current) if isinstance(c, ast.stmt)
        )


def ladder_census(root: Path = ROOT) -> dict[tuple[str, str, str, str], int]:
    """``{(path, function, kind, subject): arms}`` — kinds ``ladder`` / ``isinstance`` / ``vocab``.

    A ``vocab`` row counts only the vocabularies the module can see
    (:func:`visible_vocabularies`), never the fork-wide union. Ladders and the
    alias arm read the file's :func:`god_file_scope.file_scope`.
    """
    files = fork_production_files(root)
    declared: dict[str, frozenset[str]] = {}
    skeletons: _chunks.Skeletons = {}
    reach: set[str] = set()
    for part, skeleton, reached in _pool.map_chunks(_chunks.declared_chunk, files, root):
        declared.update(part)
        skeletons.update(skeleton)
        reach |= reached
    while pending := sorted(reach - skeletons.keys()):  # what the census reaches outside itself
        reach = set()
        for skeleton, reached in _pool.map_chunks(_chunks.skeleton_chunk, pending, root):
            skeletons.update(skeleton)
            reach |= reached
    out: dict[tuple[str, str, str, str], int] = {}
    for part in _pool.map_chunks(_chunks.ladder_chunk, files, root, declared, _chunks.pack_skeletons(skeletons)):
        out.update(part)
    return out




def _unit_vocab(unit: Unit, words: frozenset[str], scope: _scope.FileScope | None = None) -> dict[str, int]:
    """How often one function compares against each vocabulary member (nested defs excluded)."""
    hits: dict[str, int] = defaultdict(int)
    exprs = (e for stmt in _own_statements(unit.node) for e in ast.iter_child_nodes(stmt) if isinstance(e, ast.expr))
    for expr in exprs:
        for word in _vocab_compares(expr, words, scope):
            hits[word] += 1
    return hits


# ── W0-G7: the legibility floor ─────────────────────────────────────────────


def floor_census(root: Path = ROOT) -> dict[tuple[str, str], tuple[int, int]]:
    """``{(path, qualname): (lines, depth)}`` for every function over either limit."""
    out = {}
    for path in fork_production_files(root):
        tree = _tree(root, path)
        if tree is None:
            continue
        for unit in iter_units(path, tree):
            lines, depth = unit.lines, nesting_depth(unit.node)
            if lines > MAX_FUNCTION_LINES or depth > MAX_NESTING:
                out[(path, unit.qualname)] = (lines, depth)
    return out


# ── W0-G3: duplicate bodies and helper names ────────────────────────────────


def duplicate_census(root: Path = ROOT) -> tuple[set[tuple[str, ...]], dict[str, tuple[str, ...]]]:
    """``(body groups, name groups)``.

    A body group is the sorted ``path::qualname`` members of one normalized hash
    (>= 2 members). A name group is a private module-level helper (``_x``, not
    dunder) with a >= 4-line body defined in >= 2 modules: ``{name: paths}``.
    """
    bodies: dict[str, list[str]] = defaultdict(list)
    names: dict[str, set[str]] = defaultdict(set)
    for part in _pool.map_chunks(_chunks.duplicate_chunk, fork_production_files(root), root):
        for digest, path, qualname, helper in part:
            bodies[digest].append(f"{path}::{qualname}")
            if helper:
                names[helper].add(path)
    body_groups = {tuple(sorted(m)) for m in bodies.values() if len(m) > 1}
    name_groups = {n: tuple(sorted(p)) for n, p in names.items() if len(p) > 1}
    return body_groups, name_groups




# ── W0-G6: import layers ────────────────────────────────────────────────────

#: the W0-G6 populations a census holds and the fixture grandfathers
LAYER_ARMS = ("undeclared", "harness_imports", "private_upstream_imports", "private_upstream_attributes")


module_name = _scope.module_name
_resolve_from = _scope.resolve_from


imports_of = _scope.imports_of


def _top_assignment(tree: ast.Module, name: str) -> ast.expr | None:
    """The value a module binds to ``name`` at top level, or None when it binds nothing."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return value
    return None


def map_members(tree: ast.Module) -> set[str]:
    """Submodule stems a package ``__init__`` lists in a literal ``__layers__`` dict."""
    value = _top_assignment(tree, "__layers__")
    if not isinstance(value, ast.Dict):
        return set()
    return {k.value for k in value.keys if _is_str(k)}


def declares_layer(root: Path, path: str) -> bool:
    """ENUMERATION only: does the module bind ``__layer__``, or does its package map list it?

    The VALUE is never read from the source — the gate reads it at runtime
    (:func:`runtime_layer`), so a layer that is spelled but not bound does not count.
    """
    tree = _tree(root, path)
    if tree is not None and _top_assignment(tree, "__layer__") is not None:
        return True
    package_init = str(Path(path).parent.as_posix()) + "/__init__.py"
    if package_init == path or not (root / package_init).is_file():
        return False
    init_tree = _tree(root, package_init)
    return init_tree is not None and Path(path).stem in map_members(init_tree)


def load_module(root: Path, path: str):
    """Import a repo module at runtime (by file for a non-identifier path such as the plugin)."""
    import importlib
    import importlib.util

    dotted = module_name(path)
    if all(part.isidentifier() for part in dotted.split(".")):
        return importlib.import_module(dotted)
    spec = importlib.util.spec_from_file_location(dotted.replace("-", "_"), root / path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runtime_layer(root: Path, path: str) -> str | None:
    """The layer a module is BOUND to at runtime: its ``__layer__``, else its package map's entry."""
    module = load_module(root, path)
    layer = getattr(module, "__layer__", None)
    if layer is not None:
        return layer
    package_init = str(Path(path).parent.as_posix()) + "/__init__.py"
    if (root / package_init).is_file() and package_init != path:
        table = getattr(load_module(root, package_init), "__layers__", None) or {}
        return table.get(Path(path).stem)
    return None


_upstream_module_path = _scope.upstream_module_path
is_private_upstream_import = _scope.is_private_upstream_import


def private_upstream_attributes(root: Path, upstream: frozenset[str], path: str, tree: ast.Module) -> set[str]:
    """``path|target|_name`` for ``alias._private`` into an upstream module (``god_file_scope``)."""
    return _scope.private_upstream_attributes(
        root, lambda module: _upstream_module_path(module, upstream) is not None, path, tree
    )


def fork_only_tree(path: str, upstream: frozenset[str]) -> str | None:
    """The top-most directory above ``path`` (below its top-level parent) holding no upstream file."""
    parts = path.split("/")
    for depth in range(2, len(parts)):
        prefix = "/".join(parts[:depth]) + "/"
        if not any(u.startswith(prefix) for u in upstream):
            return prefix
    return None


def package_roots(root: Path = ROOT, manifest: Path = MANIFEST) -> tuple[str, ...]:
    """Every package directory under ``PACKAGE_PARENTS`` — a directory whose ``__init__.py``
    is in the fork population — enumerated from the tree (Q31)."""
    found = {
        path.rsplit("/", 1)[0] + "/"
        for path in fork_production_files(root, manifest)
        if path.startswith(PACKAGE_PARENTS) and path.endswith("/__init__.py")
    }
    # A package strictly BELOW its parent: ``tests/_downstream/`` is itself a package
    # (``tests/_downstream/__init__.py``), and walking it whole would pull in every flat
    # conftest and helper there — exactly what the ruling leaves outside.
    return tuple(sorted(found - set(PACKAGE_PARENTS)))


@cache
def layered_roots(root: Path = ROOT, manifest: Path = MANIFEST) -> tuple[str, ...]:
    """``LAYERED_ROOTS``, every fork-only tree under ``FORK_ONLY_PARENTS`` and every package
    under ``PACKAGE_PARENTS``, enumerated from the tree."""
    upstream = upstream_paths(manifest)
    trees = {
        fork_only_tree(path, upstream)
        for path in fork_production_files(root, manifest)
        if path.startswith(FORK_ONLY_PARENTS)
    }
    return LAYERED_ROOTS + tuple(sorted(t for t in trees if t)) + package_roots(root, manifest)


def layer_census(root: Path = ROOT, manifest: Path = MANIFEST) -> dict[str, list]:
    """The three W0-G6 populations, as sorted lists of rows.

    ``undeclared``: layered-root modules with no ``__layer__``.
    ``harness_imports``: ``path -> hermes_cli.harness_parts.entry`` imports from another part.
    ``private_upstream_imports``: ``path|module|name`` for a ``_private`` name
    imported from an upstream module.
    ``private_upstream_attributes``: ``path|target|name`` for ``alias._private`` into one.
    """
    upstream = upstream_paths(manifest)
    undeclared, harness_imports, private, attributes = set(), set(), set(), set()
    # Only the source updater resolves main through _m(). Startup has its own
    # direct, call-local contract and must never import the updater.
    contracted = {site for site in _update_door.declared_reaches() if site[1] != _update_door.MAIN}
    for path in fork_production_files(root, manifest):
        tree = _tree(root, path)
        if tree is None:
            continue
        if path.startswith(layered_roots(root, manifest)) and not declares_layer(root, path):
            undeclared.add(path)
        tree, _ = _operations.partition(path, tree)
        for module, name, _line in imports_of(path, tree):
            full = f"{module}.{name}" if name else module
            if path.startswith(HARNESS_PARTS) and path != HARNESS_ENTRY_PATH and HARNESS_ENTRY in (module, full):
                harness_imports.add(f"{path}|{full}")
            if path.startswith(HARNESS_PARTS + "update/") and _update_door.RECOVERY in (module, full):
                private.add(f"{path}|{module}|{name}")
            if is_private_upstream_import(root, upstream, module, name) and (path, module, name) not in contracted:
                private.add(f"{path}|{module}|{name}")
        attributes |= private_upstream_attributes(root, upstream, path, tree)
    return {
        "undeclared": sorted(undeclared),
        "harness_imports": sorted(harness_imports),
        "private_upstream_imports": sorted(private),
        "private_upstream_attributes": sorted(attributes),
    }


def _feature_edges(root: Path) -> tuple[dict[tuple[str, str], list[tuple[str, int]]], dict[str, str]]:
    """``(edges, layers)``: every import between two features' files and each feature's layer on the fork feature
    map, the one walk the domain and sideways-cycle arms read (``god_file_domain_layers.feature_edges``)."""
    try:  # the map imports this probe's domain module, so it is read here, not at import
        from scripts import fork_feature_map as _map
    except ImportError:
        import fork_feature_map as _map
    homes = _map.feature_homes(root)
    edges = _domain.feature_edges(homes, lambda f: _tree(root, f), module_name, _resolve_from)
    return edges, {home.feature: home.layer for home in homes.values()}


def domain_census(root: Path = ROOT) -> dict[str, list[tuple[str, int]]]:
    """W0-G6's domain-layer arm: ``{"importer feature|target feature": [(path, line)]}``, each file's layer
    its feature's on the fork feature map (``god_file_domain_layers``)."""
    return _domain.census(*_feature_edges(root))


def sideways_census(root: Path = ROOT) -> dict[str, list[tuple[str, int]]]:
    """W0-G6's sideways-cycle arm: ``{"importer feature|target feature": [(path, line)]}`` for every same-layer edge
    inside a feature cycle (``god_file_sideways_cycles``)."""
    return _sideways.census(*_feature_edges(root))


def sideways_fixture(path: Path = LAYER_FIXTURE) -> dict[str, int]:
    return dict(_read(path).get(_sideways.FIXTURE_KEY, {}))


def sideways_drift(live: dict[str, int], fixture: dict[str, int]) -> Drift:
    return Drift("W0-G6 sideways_cycles", *_domain.compare(live, fixture))


def door_only_census(root: Path = ROOT) -> dict[str, list[tuple[str, int]]]:
    """W0-G6's door-only arm: ``{"importer feature|target feature": [(path, line)]}`` for every reach past another
    feature's door (``god_file_door_only``)."""
    try:  # the map imports this probe's domain module, so it is read here, not at import
        from scripts import fork_feature_map as _map
    except ImportError:
        import fork_feature_map as _map
    _data, features, _problems = _map.load_source((root / _map.SOURCE).read_text(encoding="utf-8"))
    doors = _door_only.door_files({f.id: f.door for f in features}, [d for f in features for d in f.doors])
    published = _door_only.published_names(module_name(door) for door in doors if (root / door).is_file())
    return _door_only.inner_reaches(_map.feature_homes(root), doors, lambda f: _tree(root, f), module_name,
                                    _resolve_from, published)


def door_only_fixture(path: Path = LAYER_FIXTURE) -> dict[str, int]:
    return dict(_read(path).get(_door_only.FIXTURE_KEY, {}))


def door_only_drift(live: dict[str, int], fixture: dict[str, int]) -> Drift:
    return Drift("W0-G6 door_only", *_domain.compare(live, fixture))


def domain_fixture(path: Path = LAYER_FIXTURE) -> dict[str, int]:
    return dict(_read(path).get(_domain.FIXTURE_KEY, {}))


def domain_drift(live: dict[str, int], fixture: dict[str, int]) -> Drift:
    return Drift("W0-G6 domain_upward", *_domain.compare(live, fixture))


def layer_violations(layers: dict[str, str], imports: dict[str, Iterable[str]]) -> list[str]:
    """Upward imports among DECLARED modules: ``importer (layer) -> imported (layer)``.

    ``layers`` maps a dotted module to its bound layer (read at RUNTIME by the
    gate, so a value that only looks bound in the source does not count);
    ``imports`` maps a dotted module to the dotted modules it imports. An
    unknown layer value is itself a violation.
    """
    problems = []
    rank = {name: index for index, name in enumerate(LAYERS)}
    for module, layer in sorted(layers.items()):
        if layer not in rank:
            problems.append(f"{module}: __layer__ = {layer!r} is not one of {LAYERS}")
            continue
        for target in sorted(set(imports.get(module, ()))):
            candidates = [t for t in (target, target.rsplit(".", 1)[0]) if t in layers and t != module]
            for hit in candidates[:1]:
                if layers[hit] in rank and rank[layers[hit]] > rank[layer]:
                    problems.append(f"{module} ({layer}) imports {hit} ({layers[hit]}) — an upward import")
    return problems


def declared_modules(root: Path = ROOT) -> dict[str, str]:
    """``{path: dotted module}`` for every layered-root module that declares a layer."""
    return {
        path: module_name(path)
        for path in fork_production_files(root)
        if path.startswith(layered_roots(root)) and declares_layer(root, path)
    }


def module_imports(root: Path, path: str) -> list[str]:
    """Dotted targets, a package door's name keyed to the submodule that defines it.

    ``from pkg import name`` with ``name`` re-exported by ``pkg/__init__`` from ``pkg.sub``
    reads as ``pkg.sub.name``, so a door declared at the package's top layer does not
    manufacture an upward edge for a lower consumer (layers sheet 2026-09-25, class A).
    """
    tree = _tree(root, path)
    if tree is None:
        return []
    out = []
    for m, n, _ in imports_of(path, tree):
        origin = _scope.door_origin(root, m, n) if n and not _scope.module_path(root, f"{m}.{n}") else None
        out.append(f"{origin or m}.{n}" if n else m)
    return out


# ── fixtures: read, compare, write ──────────────────────────────────────────


@dataclass(frozen=True)
class Drift:
    gate: str
    new: list[str]
    grew: list[str]
    stale: list[str]

    @property
    def red(self) -> bool:
        return bool(self.new or self.grew or self.stale)

    def render(self) -> str:
        parts = [f"{self.gate}: {len(self.new)} NEW, {len(self.grew)} GREW, {len(self.stale)} STALE"]
        parts += [f"  NEW    {x}" for x in self.new]
        parts += [f"  GREW   {x}" for x in self.grew]
        parts += [f"  STALE  {x} (no longer violates — delete its row)" for x in self.stale]
        return "\n".join(parts)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def compare_numbers(gate: str, live: dict[str, tuple[int, ...]], fixture: dict[str, tuple[int, ...]]) -> Drift:
    """The shrink-only comparison every numeric arm shares."""
    new = sorted(k for k in live if k not in fixture)
    grew = sorted(
        f"{k}: {list(fixture[k])} -> {list(live[k])}"
        for k in live
        if k in fixture and any(a > b for a, b in zip(live[k], fixture[k]))
    )
    stale = sorted(k for k in fixture if k not in live)
    return Drift(gate, new, grew, stale)


def compare_sets(gate: str, live: set[str], fixture: set[str]) -> Drift:
    return Drift(gate, sorted(live - fixture), [], sorted(fixture - live))


def compare_name_groups(gate: str, live: set[str], fixture: set[str]) -> Drift:
    """:func:`compare_sets` for ``"name: owner, ..."`` rows, where a group that LOST an owner
    is a shrink (its old row STALE, the new one not NEW) so ``--write-fixtures`` records it."""
    def split(row: str) -> tuple[str, frozenset[str]]:
        name, _, owners = row.partition(": ")
        return name, frozenset(owners.split(", "))
    recorded = [split(row) for row in fixture]
    new = [row for row in live - fixture if not any(
        name == split(row)[0] and split(row)[1] <= owners for name, owners in recorded)]
    return Drift(gate, sorted(new), [], sorted(fixture - live))


def size_live(root: Path = ROOT) -> dict[str, tuple[int, ...]]:
    return {p: (n,) for p, n in size_census(root).items()}


def size_fixture(path: Path = SIZE_FIXTURE) -> dict[str, tuple[int, ...]]:
    return {p: (n,) for p, n in _read(path)["files"].items()}


def ladder_live(root: Path = ROOT) -> dict[str, tuple[int, ...]]:
    return {"|".join(k): (v,) for k, v in ladder_census(root).items()}


def ladder_fixture(path: Path = LADDER_FIXTURE) -> dict[str, tuple[int, ...]]:
    return {r["site"]: (r["arms"],) for r in _read(path)["sites"]}


def floor_live(root: Path = ROOT) -> dict[str, tuple[int, ...]]:
    return {f"{p}|{q}": v for (p, q), v in floor_census(root).items()}


def floor_fixture(path: Path = FLOOR_FIXTURE) -> dict[str, tuple[int, ...]]:
    return {r["unit"]: (r["lines"], r["depth"]) for r in _read(path)["functions"]}


def duplicate_live(root: Path = ROOT) -> tuple[set[str], set[str]]:
    bodies, names = duplicate_census(root)
    return {" == ".join(g) for g in bodies}, {f"{n}: {', '.join(p)}" for n, p in names.items()}


def duplicate_fixture(path: Path = DUPLICATE_FIXTURE) -> tuple[set[str], set[str]]:
    data = _read(path)
    return set(data["body_groups"]), set(data["name_groups"])


def layer_fixture(path: Path = LAYER_FIXTURE) -> dict[str, set[str]]:
    return {k: set(v) for k, v in _read(path).items() if isinstance(v, list)}


def door_operation_drift(root: Path = ROOT) -> Drift:
    """The exact operation must exist in its area and read its declared dependency."""
    verified = set()
    for path in _operations.PATHS:
        tree = _tree(root, path) if (root / path).is_file() else None
        if tree is not None:
            _, names = _operations.partition(path, tree)
            verified.update(names)
    return compare_sets("W0-G6 door operations", verified, set(_operations.OPERATIONS))


def update_door_drift(root: Path = ROOT) -> Drift:
    """Judge the update door independently so --write-fixtures cannot absorb its dependencies."""
    tree = _tree(root, _update_door.DOOR) if (root / _update_door.DOOR).is_file() else None
    seen = _update_door.observed_reaches(tree) if tree is not None else set()
    return compare_sets("W0-G6 update door", {"|".join(site) for site in seen},
                        {"|".join(site) for site in _update_door.declared_reaches()})


def all_drift(root: Path = ROOT) -> list[Drift]:
    out = [
        compare_numbers("W0-G1 size ceiling", size_live(root), size_fixture()),
        compare_numbers("W0-G5 ladder routing", ladder_live(root), ladder_fixture()),
        compare_numbers("W0-G7 legibility floor", floor_live(root), floor_fixture()),
    ]
    bodies, names = duplicate_live(root)
    fixture_bodies, fixture_names = duplicate_fixture()
    out.append(compare_sets("W0-G3 duplicate bodies", bodies, fixture_bodies))
    out.append(compare_name_groups("W0-G3 helper names", names, fixture_names))
    out.append(update_door_drift(root))
    out.append(door_operation_drift(root))
    layers = layer_census(root)
    fixture_layers = layer_fixture()
    for key in LAYER_ARMS:
        out.append(compare_sets(f"W0-G6 {key}", set(layers[key]), fixture_layers.get(key, set())))
    out.append(domain_drift(_domain.counts(domain_census(root)), domain_fixture()))
    out.append(door_only_drift(_domain.counts(door_only_census(root)), door_only_fixture()))
    out.append(sideways_drift(_domain.counts(sideways_census(root)), sideways_fixture()))
    return out


def write_fixtures(root: Path = ROOT, *, bootstrap: bool = False) -> int:
    """Rewrite every fixture from the live census. Refuses NEW / GREW unless bootstrapping."""
    if not bootstrap:
        growth = [d for d in all_drift(root) if d.new or d.grew]
        if growth:
            for drift in growth:
                print(drift.render(), file=sys.stderr)
            print("refused: a fixture only shrinks — fix the NEW/GREW sites, do not baseline them", file=sys.stderr)
            return 1
    _write(SIZE_FIXTURE, {
        "ceiling": CEILING_CODE_LINES,
        "counter": "code lines: non-blank, not '#'-led, docstrings count (ruling Q1)",
        "files": dict(sorted(size_census(root).items())),
    })
    _write(LADDER_FIXTURE, {
        "kinds": "ladder = >=3 arms comparing one subject to strings (literals, names bound to one, Enum "
                 "members); isinstance = >=3 isinstance arms on one subject; vocab = compares re-spelling a "
                 "Final/Enum vocabulary member in the module's REACH (arms = count)",
        "sites": [{"site": k, "arms": v[0]} for k, v in sorted(ladder_live(root).items())],
    })
    _write(FLOOR_FIXTURE, {
        "max_depth": MAX_NESTING,
        "max_lines": MAX_FUNCTION_LINES,
        "functions": [{"unit": k, "lines": v[0], "depth": v[1]} for k, v in sorted(floor_live(root).items())],
    })
    bodies, names = duplicate_live(root)
    _write(DUPLICATE_FIXTURE, {"body_groups": sorted(bodies), "name_groups": sorted(names)})
    _write(LAYER_FIXTURE, {
        "layers": list(LAYERS), **layer_census(root), _domain.FIXTURE_KEY: _domain.counts(domain_census(root)),
        _door_only.FIXTURE_KEY: _domain.counts(door_only_census(root)),
        _sideways.FIXTURE_KEY: _domain.counts(sideways_census(root)),
    })
    print("fixtures written")
    return 0


# ── CLI ─────────────────────────────────────────────────────────────────────


def _print_table(root: Path, files: list[str]) -> None:
    print("| file | raw | code | defs | longest fn | chains/routed | str== | isinst |")
    print("|---|--:|--:|--:|---|---|--:|--:|")
    for path in files:
        r = file_row(root, path)
        name, length = r["longest"]
        print(
            f"| `{path}` | {r['raw']} | {r['code']} | {r['defs']} | `{name}` {length} | "
            f"{r['chains']}/{r['routed']} | {r['str_eq']} | {r['isinstance']} |"
        )


def _print_detail(root: Path, path: str) -> None:
    tree = _tree(root, path)
    if tree is None:
        print(f"{path}: syntax error")
        return
    for unit in iter_units(path, tree):
        print(f"{path}:{unit.node.lineno}  {unit.qualname}  lines={unit.lines} depth={nesting_depth(unit.node)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--min-lines", type=int, default=CEILING_CODE_LINES)
    parser.add_argument("--counter", choices=("raw", "code"), default="raw")
    parser.add_argument("--detail", nargs="+", metavar="FILE")
    parser.add_argument("--check", action="store_true", help="every gate arm vs its fixture; exit 1 on drift")
    parser.add_argument("--write-fixtures", action="store_true")
    parser.add_argument("--bootstrap", action="store_true", help="with --write-fixtures: allow NEW/GREW (Wave 0 only)")
    args = parser.parse_args(argv)
    root = ROOT
    if args.write_fixtures:
        return write_fixtures(root, bootstrap=args.bootstrap)
    if args.check:
        drifts = all_drift(root)
        print(size_ledger_line(root))
        for drift in drifts:
            print(drift.render())
        return 1 if any(d.red for d in drifts) else 0
    if args.detail:
        for path in args.detail:
            _print_detail(root, path)
        return 0
    counter: Callable[[str], int] = raw_lines if args.counter == "raw" else code_lines
    files = [p for p in fork_production_files(root) if counter(_source(root, p)) > args.min_lines]
    files.sort(key=lambda p: -raw_lines(_source(root, p)))
    _print_table(root, files)
    print(size_ledger_line(root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

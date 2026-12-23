"""What one fork file can SEE — the scope W0-G5 judges a string compare in.

Split from ``scripts/god_file_probe.py`` (which imports it) so the probe stays
under the 800-code-line ceiling it enforces; this module imports nothing of the
probe's. It reads files through ``scripts/source_cache.py`` (one parse per file
per process, shared with every whole-tree walker) and owns the three questions G5
asks of a file:

* what the file DECLARES as a vocabulary (``Final`` string collections and
  string ``Enum`` members — :func:`vocabulary_strings`);
* which names it binds to a string constant or an ``Enum`` class, its own and
  imported ones, re-exports followed to the module that declares them
  (:func:`module_bindings`) — so a ladder spelled over ``DELIVERY_*`` constants
  or ``PullAction.*`` members is still a ladder;
* which words it declares itself (:class:`FileScope` ``declares``), so a table
  reading its own vocabulary by name is not a re-spelling.

Which vocabularies are in a file's REACH is the probe's
``visible_vocabularies`` (lane Q-RUNTIME), which follows a re-export through
:func:`module_bindings`.
"""

from __future__ import annotations

import ast
import os
from collections import deque
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Callable, Iterable, Iterator, Mapping
from weakref import WeakKeyDictionary

try:  # imported as ``scripts.god_file_scope`` (the gates)
    from scripts import source_cache as _source_cache
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    import source_cache as _source_cache

_COLLECTIONS = (ast.Tuple, ast.Set, ast.List)
_ENUM_BASES = frozenset({"Enum", "StrEnum", "IntEnum", "Flag", "IntFlag"})
_STR_ENUM_BASES = frozenset({"Enum", "StrEnum"})

#: A name a module binds at top level: ``(kind, value, origin)`` — ``("str",
#: value, origin)`` for a string constant, ``("enum", "", origin)`` for an Enum
#: class, ``("module", "", dotted)`` for a module. ``origin`` is the dotted module
#: that DECLARES it; a re-export is followed to it.
Binding = tuple[str, str, str]


# ── parsing ─────────────────────────────────────────────────────────────────


def source(root: Path, path: str) -> str:
    return _source_cache.source(root / path)


def tree(root: Path, path: str) -> ast.Module | None:
    """The file's shared parse (``scripts/source_cache.py``): read it, never mutate it."""
    return _source_cache.tree(root / path)


def is_str(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def is_str_collection(node: ast.AST) -> bool:
    return isinstance(node, _COLLECTIONS) and any(is_str(e) for e in node.elts)


def module_name(path: str) -> str:
    stem = path[:-3]
    stem = stem.removesuffix("/__init__")
    return stem.replace("/", ".")


def resolve_from(path: str, node: ast.ImportFrom) -> str:
    if not node.level:
        return node.module or ""
    package = module_name(path).split(".")
    if not path.endswith("__init__.py"):
        package = package[:-1]
    package = package[: len(package) - (node.level - 1)] if node.level > 1 else package
    return ".".join([*package, *([node.module] if node.module else [])])


@cache
def _module_entries(directory: Path) -> frozenset[str]:
    """Use the spelling on disk even when the host accepts a different case."""
    return frozenset(os.listdir(directory))


def _exact_module_file(root: Path, candidate: str) -> bool:
    # A facade constant such as MODEL_ROUTE is distinct from model_route.py.
    if not (root / candidate).is_file():
        return False
    directory = root
    for part in candidate.split("/"):
        if part not in _module_entries(directory):
            return False
        directory /= part
    return True


@cache
def module_path(root: Path, dotted: str) -> str | None:
    """The repo file a dotted module resolves to, or None (stdlib, third party, a name)."""
    stem = dotted.replace(".", "/")
    for candidate in (f"{stem}.py", f"{stem}/__init__.py"):
        if dotted and _exact_module_file(root, candidate):
            return candidate
    return None


# ── what a module declares ──────────────────────────────────────────────────


def _base_names(node: ast.ClassDef) -> set[str]:
    return {ast.unparse(b).rsplit(".", 1)[-1] for b in node.bases}


def final_strings(node: ast.stmt) -> set[str]:
    """``NAME: Final[...] = ("a", "b")`` (or ``frozenset({...})``) -> its strings."""
    if not (isinstance(node, ast.AnnAssign) and node.value is not None and "Final" in ast.unparse(node.annotation)):
        return set()
    value = node.value
    if isinstance(value, ast.Call) and value.args:  # frozenset((...)) / tuple([...])
        value = value.args[0]
    if not isinstance(value, _COLLECTIONS):
        return set()
    return {e.value for e in value.elts if is_str(e)}


def enum_strings(node: ast.stmt) -> set[str]:
    """A ``class X(str, Enum)`` / ``StrEnum`` -> its string member values."""
    if not (isinstance(node, ast.ClassDef) and _base_names(node) & _STR_ENUM_BASES):
        return set()
    return {stmt.value.value for stmt in node.body if isinstance(stmt, ast.Assign) and is_str(stmt.value)}


def vocabulary_strings(module: ast.Module) -> set[str]:
    """Strings a module declares as a vocabulary: ``Final`` str collections and str Enum members."""
    found: set[str] = set()
    for node in module.body:
        found |= final_strings(node) | enum_strings(node)
    return found


# ── what a module binds ─────────────────────────────────────────────────────

# Each binder gets ``reading``: the modules whose bindings THIS walk is reading right now (the
# chain from the top-level :func:`module_bindings` ask down to ``path``), so an import cycle stops
# there. It belongs to the walk, handed down, never shared between two asks.


def _assign(root: Path, path: str, node: ast.Assign, reading: frozenset[str]) -> dict[str, Binding]:
    if not is_str(node.value):
        return {}
    return {t.id: ("str", node.value.value, module_name(path)) for t in node.targets if isinstance(t, ast.Name)}


def _ann_assign(root: Path, path: str, node: ast.AnnAssign, reading: frozenset[str]) -> dict[str, Binding]:
    if not (isinstance(node.target, ast.Name) and is_str(node.value)):
        return {}
    return {node.target.id: ("str", node.value.value, module_name(path))}


def _class(root: Path, path: str, node: ast.ClassDef, reading: frozenset[str]) -> dict[str, Binding]:
    return {node.name: ("enum", "", module_name(path))} if _base_names(node) & _ENUM_BASES else {}


def _import(root: Path, path: str, node: ast.Import, reading: frozenset[str]) -> dict[str, Binding]:
    """``import a.b as m`` binds ``m`` to a module (an un-aliased dotted import binds no short name)."""
    return {
        alias.asname: ("module", "", alias.name)
        for alias in node.names
        if alias.asname and module_path(root, alias.name)
    }


def _import_from(root: Path, path: str, node: ast.ImportFrom, reading: frozenset[str]) -> dict[str, Binding]:
    base = resolve_from(path, node)
    origin = module_path(root, base) if base else None
    out: dict[str, Binding] = {}
    for alias in node.names:
        found = _imported(root, base, origin, alias.name, reading)
        if found is not None:
            out[alias.asname or alias.name] = found
    return out


def _imported(root: Path, base: str, origin: str | None, name: str, reading: frozenset[str]) -> Binding | None:
    if module_path(root, f"{base}.{name}"):
        return ("module", "", f"{base}.{name}")
    if origin is None:
        return None
    if origin in reading:
        _CUTS[0] += 1
        return None
    return _bindings(root, origin, reading).get(name)


#: Statement type -> the bindings it introduces (routing is data, rule 12).
_BINDERS: Mapping[type, Callable[[Path, str, ast.AST, frozenset[str]], dict[str, Binding]]] = {
    ast.Assign: _assign,
    ast.AnnAssign: _ann_assign,
    ast.ClassDef: _class,
    ast.Import: _import,
    ast.ImportFrom: _import_from,
}


def statement_bindings(root: Path, path: str, node: ast.AST, reading: frozenset[str]) -> dict[str, Binding]:
    binder = _BINDERS.get(type(node))
    return binder(root, path, node, reading) if binder else {}


#: ``module_bindings`` answers that read no cut: the same from every caller, so shared.
_CLEAN: dict[tuple[Path, str], Mapping[str, Binding]] = {}
#: Answers to a top-level ask (nothing being read) that crossed a cut: the walk from THIS
#: module, the same whichever file asked first.
_TOP: dict[tuple[Path, str], Mapping[str, Binding]] = {}
#: How many times an import cycle was cut (``_imported`` met a module being read).
_CUTS = [0]


#: ``(root, path) -> the top-level statements :func:`module_bindings` reads`` (None: no parse),
#: handed to a census worker by :func:`preload_skeletons` so it reads a REACHED module's bindings
#: without parsing it (FH-PREPUSH-CENSUS-OVER-BUDGET): eight workers each re-parsed every module
#: their chunks import, ~14,000 parses for a 1,414-file census. Absent -> the file is parsed.
_SKELETONS: dict[tuple[Path, str], tuple[ast.stmt, ...] | None] = {}


def _enum_stub(node: ast.ClassDef) -> ast.ClassDef | None:
    if not _base_names(node) & _ENUM_BASES:
        return None
    return ast.ClassDef(name=node.name, bases=node.bases, keywords=[], body=[], decorator_list=[])


#: Statement type -> the part of it a binder reads (None: it binds nothing). Routing is data, rule 12.
_SKELETON_PARTS: Mapping[type, Callable[[ast.AST], ast.stmt | None]] = {
    ast.Import: lambda node: node,
    ast.ImportFrom: lambda node: node,
    ast.Assign: lambda node: node if is_str(node.value) else None,
    ast.AnnAssign: lambda node: node if is_str(node.value) else None,
    ast.ClassDef: _enum_stub,
}


def binding_skeleton(parsed: ast.Module | None) -> tuple[ast.stmt, ...] | None:
    """The top-level statements a binder answers for, in order: a string assignment, an Enum
    class (its name and bases only — :func:`_class` reads no more), and every import. The rest
    bind nothing :func:`module_bindings` keeps, so leaving them out changes no answer."""
    if parsed is None:
        return None
    parts = (_SKELETON_PARTS.get(type(node), lambda _: None)(node) for node in parsed.body)
    return tuple(part for part in parts if part is not None)


def reach_targets(root: Path, path: str, nodes: Iterable[ast.stmt]) -> set[str]:
    """Repo files the binders may read for ``nodes`` (a module's imports): each ``from`` base and
    each ``base.name``, each aliased ``import``. A superset is harmless: it only pre-reads more."""
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.ImportFrom):
            base = resolve_from(path, node)
            names = [base, *(f"{base}.{a.name}" for a in node.names)] if base else []
        elif isinstance(node, ast.Import):
            names = [a.name for a in node.names if a.asname]
        else:
            continue
        found.update(t for t in map(lambda d: module_path(root, d), names) if t)
    return found


def preload_skeletons(root: Path, table: Mapping[str, tuple[ast.stmt, ...] | None]) -> None:
    """Serve ``table``'s skeletons to :func:`module_bindings` in this process."""
    _SKELETONS.update(((root, path), body) for path, body in table.items())


def module_bindings(root: Path, path: str) -> Mapping[str, Binding]:
    """What ``path`` binds at top level that G5 can reason about, re-exports followed.

    Order-independent (FH-PREPUSH-CAP-TIGHT): an answer that crossed an import-cycle cut
    depends on which module the walk entered by, so it is cached only for a top-level ask,
    never served to a nested one. A chunked census (``scripts/census_pool.py``) therefore
    reads exactly what the serial walk reads, whichever file each worker reaches first.
    """
    return _bindings(root, path, frozenset())


def _bindings(root: Path, path: str, reading: frozenset[str]) -> Mapping[str, Binding]:
    """:func:`module_bindings` inside one walk; ``reading`` is the chain of modules above ``path``."""
    key = (root, path)
    clean = _CLEAN.get(key)
    if clean is not None:
        return clean
    top = not reading
    if top and key in _TOP:
        return _TOP[key]
    cuts = _CUTS[0]
    if key in _SKELETONS:
        body = _SKELETONS[key] or ()
    else:
        parsed = tree(root, path)
        body = parsed.body if parsed is not None else ()
    out: dict[str, Binding] = {}
    inside = reading | {path}
    for node in body:
        out.update(statement_bindings(root, path, node, inside))
    if _CUTS[0] == cuts:
        _CLEAN[key] = out
    elif top:
        _TOP[key] = out
    return out


# ── what a file sees ────────────────────────────────────────────────────────


def _spelled_dotted_name(node: ast.AST) -> str | None:
    return ast.unparse(node) if isinstance(node, (ast.Name, ast.Attribute)) else None


def _unwrap_value(node: ast.AST) -> ast.AST:
    """``E.M.value`` is ``E.M``."""
    return node.value if isinstance(node, ast.Attribute) and node.attr == "value" else node


@dataclass(frozen=True)
class FileScope:
    """The names one file binds to strings and Enums, and the vocabulary words it declares itself."""

    path: str
    str_names: Mapping[str, tuple[str, str]]  # spelling -> (value, origin module)
    enum_names: frozenset[str]
    declares: frozenset[str]

    def strlike(self, node: ast.AST) -> bool:
        """A literal, a collection holding one, a NAME bound to a string, or an Enum member."""
        if isinstance(node, _COLLECTIONS):
            return any(self.strlike(e) for e in node.elts)
        spelled = _spelled_dotted_name(_unwrap_value(node))
        return is_str(node) or spelled in self.str_names or (spelled or "").rpartition(".")[0] in self.enum_names

    def local_alias(self, node: ast.AST) -> tuple[str, str] | None:
        """``(value, origin)`` when ``node`` is a NAME this file binds to a string literal itself."""
        found = self.str_names.get(node.id) if isinstance(node, ast.Name) else None
        return found if found and found[1] == module_name(self.path) else None


@dataclass
class _ScopeBuilder:
    root: Path
    path: str
    str_names: dict[str, tuple[str, str]] = field(default_factory=dict)
    enum_names: set[str] = field(default_factory=set)

    def bind(self, spelling: str, binding: Binding) -> None:
        kind, value, origin = binding
        self._KINDS[kind](self, spelling, value, origin)

    def _bind_str(self, spelling: str, value: str, origin: str) -> None:
        self.str_names[spelling] = (value, origin)

    def _bind_enum(self, spelling: str, value: str, origin: str) -> None:
        self.enum_names.add(spelling)

    def _bind_module(self, spelling: str, value: str, origin: str) -> None:
        target = module_path(self.root, origin)
        inner = module_bindings(self.root, target) if target else {}
        for name, binding in inner.items():
            if binding[0] != "module":
                self.bind(f"{spelling}.{name}", binding)

    _KINDS = {"str": _bind_str, "enum": _bind_enum, "module": _bind_module}

    def bind_all(self, bindings: Mapping[str, Binding]) -> None:
        for spelling, binding in bindings.items():
            self.bind(spelling, binding)

    def scope(self, declares: frozenset[str]) -> FileScope:
        return FileScope(self.path, dict(self.str_names), frozenset(self.enum_names), declares)


@cache
def file_scope(root: Path, path: str) -> FileScope:
    """One file's :class:`FileScope`: its top-level bindings plus every import, deferred ones too."""
    builder = _ScopeBuilder(root, path)
    builder.bind_all(module_bindings(root, path))
    parsed = tree(root, path)
    top = {id(node) for node in parsed.body} if parsed is not None else set()
    imports = import_nodes(parsed) if parsed else []
    for node in imports:
        if id(node) not in top:  # a deferred import binds too
            builder.bind_all(statement_bindings(root, path, node, frozenset()))
    return builder.scope(frozenset(vocabulary_strings(parsed)) if parsed is not None else frozenset())


# ── what a file reaches ─────────────────────────────────────────────────────


#: Nodes that can hold a statement: statements, and the two clause nodes whose ``body`` is statements.
_STATEMENT_HOLDERS = (ast.stmt, ast.excepthandler, ast.match_case)
#: ``tree -> its import nodes``; weak, so a tree ``source_cache`` evicts is not kept alive here.
_IMPORTS: WeakKeyDictionary[ast.Module, list[ast.Import | ast.ImportFrom]] = WeakKeyDictionary()


def import_nodes(tree: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Every ``import`` / ``from … import`` in ``tree``, in ``ast.walk`` order, found once per tree.

    An import is a statement and no expression holds a statement, so the walk descends through
    statements and their clauses only; breadth-first like ``ast.walk``, so the order is its order.
    The census asked every file's imports three times by a full ``ast.walk`` (~1,400 files, ~15 s
    of a 92 s serial ladder census on Windows, FH-PREPUSH-CENSUS-OVER-BUDGET).
    """
    held = _IMPORTS.get(tree)
    if held is not None:
        return held
    found: list[ast.Import | ast.ImportFrom] = []
    queue = deque([tree])
    while queue:
        node = queue.popleft()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.append(node)
        queue.extend(child for child in ast.iter_child_nodes(node) if isinstance(child, _STATEMENT_HOLDERS))
    _IMPORTS[tree] = found
    return found


def imports_of(path: str, tree: ast.Module) -> Iterator[tuple[str, str | None, int]]:
    """``(module, imported name or None, line)`` for every import, module-level or deferred."""
    for node in import_nodes(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, None, node.lineno
        elif isinstance(node, ast.ImportFrom):
            base = resolve_from(path, node)
            for alias in node.names:
                yield base, alias.name, node.lineno


def upstream_module_path(module: str, upstream: frozenset[str]) -> str | None:
    stem = module.replace(".", "/")
    for candidate in (f"{stem}.py", f"{stem}/__init__.py"):
        if candidate in upstream:
            return candidate
    return None


def is_private_upstream_import(root: Path, upstream: frozenset[str], module: str, name: str | None) -> bool:
    """``from <module> import <name>`` reaches a ``_private`` NAME of an upstream module.

    Not when ``<module>.<name>`` is itself a module — upstream's or the fork's
    (``from hermes_cli import _bytecode_sweep`` imports the fork file
    ``hermes_cli/_bytecode_sweep.py``; the underscore is its filename, not a private
    upstream name).
    """
    if not (name and name.startswith("_") and not name.startswith("__")):
        return False
    if not upstream_module_path(module, upstream):
        return False
    submodule = root / module.replace(".", "/") / name
    if submodule.with_suffix(".py").is_file() or (submodule / "__init__.py").is_file():
        return False
    return not upstream_module_path(f"{module}.{name}", upstream)


def _import_aliases(path: str, tree: ast.Module) -> dict[str, str]:
    """Local name -> the dotted module or ``module.Name`` an import binds it to (any scope)."""
    out: dict[str, str] = {}
    for node in import_nodes(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    out[alias.asname] = alias.name
                else:
                    head = alias.name.split(".")[0]
                    out[head] = head
        elif isinstance(node, ast.ImportFrom):
            base = resolve_from(path, node)
            for alias in node.names:
                if alias.name != "*":
                    out[alias.asname or alias.name] = f"{base}.{alias.name}" if base else alias.name
    return out


def _spelled_dotted_name(node: ast.expr) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([node.id, *reversed(parts)])


def private_upstream_attributes(
    root: Path, is_upstream: Callable[[str], bool], path: str, tree: ast.Module
) -> set[str]:
    """``path|target|_name`` for every ``<alias>._private`` reaching into an upstream module.

    The W0-G6 second-door arm for ATTRIBUTE spellings (fork-hygiene row M1.05/M1.07):
    ``import agent.skill_utils as su; su._RAW_CONFIG_CACHE = …`` or
    ``from hermes_state import SessionDB; SessionDB._read_all`` never appear as a
    ``from … import _name``. ``target`` is the upstream module, or ``module.Name``
    for a name it defines. A NEGATIVE guarantee (no new site), so a source walk is
    the instrument; an instance (``db._read_all``) is not spellable and not counted.
    """
    return into_upstream(root, is_upstream, path, private_reaches(path, tree))


def into_upstream(
    root: Path, is_upstream: Callable[[str], bool], path: str, reaches: Iterable[Iterable[str]]
) -> set[str]:
    """The :func:`private_reaches` that end in an upstream module, as ``path|target|_name``."""
    found: set[str] = set()
    for target, name in reaches:
        parts = target.split(".")
        owner = next((".".join(parts[:n]) for n in range(len(parts), 0, -1)
                      if module_path(root, ".".join(parts[:n]))), None)
        if owner is None or not is_upstream(owner):
            continue  # the longest prefix that is a repo module must be an upstream one
        if module_path(root, f"{target}.{name}"):
            continue  # a submodule, not a private name
        found.add(f"{path}|{target}|{name}")
    return found


def private_reaches(path: str, tree: ast.Module) -> list[tuple[str, str]]:
    """``(target, _name)`` for every ``<alias>._name`` in the file, whatever module the alias binds."""
    bindings = _import_aliases(path, tree)
    found: dict[tuple[str, str], None] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__")):
            continue
        dotted = _spelled_dotted_name(node.value)
        if dotted is None:
            continue
        head, _, rest = dotted.partition(".")
        bound = bindings.get(head)
        if bound is None:
            continue
        found[f"{bound}.{rest}" if rest else bound, node.attr] = None
    return list(found)


def visible_vocabularies(root: Path, files: Iterable[str]) -> dict[str, frozenset[str]]:
    """``{path: words}`` — the vocabulary each module can SEE: its own declarations
    plus those of every fork module it imports (resolved, module-level or deferred),
    and of the module an imported NAME was declared in (a re-export followed, lane
    Q-GATES: ``from pkg import Family`` reaches ``pkg.families``).

    Scoped, not fork-wide (lane Q-RUNTIME 2026-09-25, the R3 finding): a union of
    every ``Final``/``Enum`` string read ``"none"`` in ``DiffScope`` or ``"absent"``
    in ``DemoteReason`` as a routed word in every module that happened to compare
    against the same common English word, so typed reasons (rule 14) could not be
    adopted for any vocabulary containing one. A compare is a routing on a
    vocabulary only where that vocabulary is in reach — the declaring module and
    its importers.
    """
    files = list(files)
    declared = declared_vocabularies(root, files)
    out: dict[str, frozenset[str]] = {}
    for path in files:
        words = visible_words(root, path, declared)
        if words is not None:
            out[path] = words
    return out


def declared_vocabularies(root: Path, files: Iterable[str]) -> dict[str, frozenset[str]]:
    """``{module: words}`` — the non-empty vocabulary each of ``files`` declares itself."""
    declared: dict[str, frozenset[str]] = {}
    for path in files:
        parsed = tree(root, path)
        words = frozenset(w for w in vocabulary_strings(parsed) if w) if parsed is not None else frozenset()
        if words:
            declared[module_name(path)] = words
    return declared


def visible_words(root: Path, path: str, declared: Mapping[str, frozenset[str]]) -> frozenset[str] | None:
    """One module's share of :func:`visible_vocabularies`; ``None`` when it does not parse."""
    parsed = tree(root, path)
    if parsed is None:
        return None
    seen: set[str] = set(declared.get(module_name(path), ()))
    for module, name, _ in imports_of(path, parsed):
        origin = _declaring_module(root, module, name, declared)
        seen |= declared.get(origin, frozenset()) if origin else frozenset()
    return frozenset(seen)


def _declaring_module(root: Path, module: str, name: str | None, declared: Mapping[str, frozenset[str]]) -> str | None:
    """The declaring module an import reaches: the module itself, ``module.name``, or a re-export's origin."""
    for candidate in (f"{module}.{name}" if name else module, module):
        if candidate in declared:
            return candidate
    source = module_path(root, module) if name else None
    binding = module_bindings(root, source).get(name) if source else None
    return binding[2] if binding else None


def door_origin(root: Path, package: str, name: str, _seen: frozenset[str] = frozenset()) -> str | None:
    """The submodule a package door re-exports ``name`` from, followed through nested doors.

    ``from pkg import name`` names ``pkg/__init__``; when that ``__init__`` binds ``name`` last
    by a top-level ``from .sub import name``, the definition lives in ``pkg.sub``. None when
    ``package`` is not a package, the ``__init__`` defines ``name`` itself, or the binding is
    conditional/dynamic — the caller then keeps the door, the conservative key.
    """
    source = module_path(root, package)
    parsed = tree(root, source) if source and source.endswith("__init__.py") and package not in _seen else None
    origin: str | None = None
    for node in parsed.body if parsed is not None else ():
        if isinstance(node, ast.ImportFrom):
            base = resolve_from(source, node)
            for alias in node.names:
                if (alias.asname or alias.name) == name:
                    sub = f"{base}.{alias.name}"
                    origin = sub if module_path(root, sub) else (
                        door_origin(root, base, alias.name, _seen | {package})
                        or (base if module_path(root, base) else None))
        elif (lazy := _lazy_export_target(node, name)) is not None:
            origin = lazy if module_path(root, lazy) else None
        elif name in _top_level_names(node):
            origin = None
    return origin


def _lazy_export_target(node: ast.AST, name: str) -> str | None:
    """The module a PEP 562 door's ``_LAZY_EXPORTS`` literal maps ``name`` to (``"module"`` or
    ``"module:attr"``, upstream ``AGENTS.md`` "Packages and Python shape"); None otherwise."""
    target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else (
        node.target if isinstance(node, ast.AnnAssign) else None)
    if not (isinstance(target, ast.Name) and target.id == "_LAZY_EXPORTS" and isinstance(node.value, ast.Dict)):
        return None
    for key, value in zip(node.value.keys, node.value.values):
        if isinstance(key, ast.Constant) and key.value == name and isinstance(value, ast.Constant):
            return str(value.value).partition(":")[0]
    return None


def _top_level_names(node: ast.AST) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
        node, (ast.AnnAssign, ast.AugAssign)) else []
    return {t.id for t in targets if isinstance(t, ast.Name)}

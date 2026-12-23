"""W0-G6's door rows: every name a lazy door serves is a name the module its row points at really has.

A lazy door (``agent_runtime.vocabulary.lazy_door``) is a table ``name -> "<module>[:<attr>]"`` read only when somebody
asks for the name, so a row left behind by a move imports cleanly and fails at the reader: one such row in
``plugin_doors/harness.py`` kept the eternia-harness plugin from loading at all. The rows are judged from the text, by
``lazy_door``'s own rule; what one file says is kept by content (``scripts/kept_facts.py``). There is no baseline: a
dead row is NEW every time.
"""

from __future__ import annotations

import ast
import warnings
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _door_rows_of(tree: ast.Module) -> Iterator[tuple[str, str]]:
    """``(name, spec)`` of every row of a table this module hands to ``lazy_door``."""

    calls = (n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "lazy_door")
    tables = {n.args[1].id for n in calls if len(n.args) == 2 and isinstance(n.args[1], ast.Name)}
    for node in tree.body:
        targets = [node.target] if isinstance(node, ast.AnnAssign) else getattr(node, "targets", [])
        if any(getattr(t, "id", None) in tables for t in targets) and isinstance(node.value, ast.Dict):
            for key, value in zip(node.value.keys, node.value.values):
                if isinstance(key, ast.Constant) and isinstance(value, ast.Constant):
                    yield key.value, value.value


def _names_bound(body: Iterable[ast.stmt]) -> Iterator[str]:
    """Every name a module binds at import, plus the words its own ``__getattr__`` or name table spells."""

    for node in body:
        if isinstance(node, _SCOPES):
            yield node.name
            if node.name == "__getattr__":
                yield from (n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield from ((a.asname or a.name).split(".")[0] for a in node.names)
            continue
        if isinstance(getattr(node, "value", None), ast.Dict):
            yield from (k.value for k in node.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str))
        yield from (n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
        for part in ("body", "orelse", "handlers", "finalbody"):
            for inner in getattr(node, part, []):
                yield from _names_bound(inner.body if isinstance(inner, ast.ExceptHandler) else [inner])


def door_facts(path: str, source: str) -> dict:
    """The rows one file serves and the names it binds."""

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError):
        return {"rows": [], "names": []}
    return {"rows": list(_door_rows_of(tree)) if "lazy_door(" in source else [], "names": sorted(set(_names_bound(tree.body)))}


def dead_rows(root: Path, doors: Iterable[str], facts_of: Callable[[str], dict]) -> set[str]:
    """``door file|name|spec`` of every row that would fail when its name is read."""

    names: dict[str, frozenset[str]] = {}

    def has(module: str, name: str) -> bool:
        stem = module.replace(".", "/")
        if module not in names:
            path = next((p for p in (f"{stem}/__init__.py", f"{stem}.py") if (root / p).is_file()), None)
            names[module] = frozenset(facts_of(path)["names"] if path else ())
        found = names[module]
        return name in found or "*" in found or (root / stem / name).is_dir() or (root / stem / f"{name}.py").is_file()

    dead = set()
    for path in doors:
        package = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        for name, spec in facts_of(path)["rows"]:
            source, _, attr = spec.partition(":")
            if not attr and source.startswith(f"{package}.") and source.rpartition(".")[2] == name:
                source, _, attr = source.rpartition(".")  # the row hands out the submodule itself
            if not has(source, attr or name):
                dead.add(f"{path}|{name}|{spec}")
    return dead
